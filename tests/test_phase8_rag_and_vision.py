"""Comprehensive unit & gateway tests for Phase 8 SQLite FTS5 RAG & Vision (--mmproj / OCR)."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import zipfile
import zlib
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from nadia_profiler import StorageClass, simulate_profile
from starlette.requests import Request

from nadia.catalog.recommender import find_model
from nadia.deploy.downloader import resolve_mmproj_path
from nadia.deploy.planner import create_deployment_plan
from nadia.rag import LocalDocIndex, extract_document_chunks, format_doc_context_block
from nadia.server.app import create_app
from nadia.server.chat_proxy import (
    extract_data_url_images,
    inject_before_last_user,
    last_user_text,
    strip_image_url_parts,
)
from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER as TM
from nadia.tools.guardrails import ToolPolicy
from nadia.tools.rag_tools import index_local_doc, list_local_docs, search_local_docs


def _make_synthetic_docx(text: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>"
        )
        zf.writestr("word/document.xml", xml)
    return buf.getvalue()


def _make_synthetic_pdf(page_text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({page_text}) Tj ET".encode("latin-1")
    comp = zlib.compress(stream)
    return (
        b"%PDF-1.4\n1 0 obj << /Length "
        + str(len(comp)).encode()
        + b" /Filter /FlateDecode >>\nstream\n"
        + comp
        + b"\nendstream\nendobj\n%%EOF\n"
    )


def _make_req(body: dict) -> Request:
    raw = json.dumps(body).encode("utf-8")

    async def _receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/v1/chat/completions",
            "headers": [(b"content-type", b"application/json")],
        },
        receive=_receive,
    )


def test_extractors_md_csv_docx_pdf_and_ocr() -> None:
    md_chunks = extract_document_chunks("guide.md", b"line 1\nline 2\nline 3")
    assert md_chunks and md_chunks[0].locator == "L1-3"

    csv_data = b"item,price\nMilk,3.50\nBread,2.20\n"
    csv_chunks = extract_document_chunks("groceries.csv", csv_data)
    assert csv_chunks and "item | price" in csv_chunks[0].content
    assert "Milk | 3.50" in csv_chunks[0].content

    docx_chunks = extract_document_chunks("notes.docx", _make_synthetic_docx("Alpha warranty 2029"))
    assert docx_chunks and "Alpha warranty 2029" in docx_chunks[0].content

    pdf_chunks = extract_document_chunks("manual.pdf", _make_synthetic_pdf("Router PIN is 7492"))
    assert pdf_chunks and pdf_chunks[0].locator == "page 1"
    assert "Router PIN is 7492" in pdf_chunks[0].content

    with patch("nadia.rag.extractors.extract_image_ocr_text", return_value="RECEIPT TOTAL 48.50"):
        img_chunks = extract_document_chunks("receipt.png", b"\x89PNG\r\n\x1a\n", allow_ocr=True)
    assert img_chunks and "RECEIPT TOTAL 48.50" in img_chunks[0].content


def test_local_doc_index_fts5_search_dedup_and_delete(tmp_path: Path) -> None:
    idx = LocalDocIndex(tmp_path / "docs_fts5.sqlite3")
    d1 = idx.index_bytes("manual.pdf", _make_synthetic_pdf("Serial number is NX-9910-ALPHA"))
    d1_dup = idx.index_bytes("manual.pdf", _make_synthetic_pdf("Serial number is NX-9910-ALPHA"))
    assert d1.doc_id == d1_dup.doc_id

    folder = tmp_path / "docs_in"
    folder.mkdir()
    (folder / "notes.md").write_text(
        "# Home Lab\nBackup NAS IP address is 192.168.1.200.\n", encoding="utf-8"
    )
    (folder / "skip.exe").write_bytes(b"binary")
    folder_docs = idx.index_folder(folder, collection="lab")
    assert len(folder_docs) == 1
    assert folder_docs[0].filename == "notes.md"

    # Punctuation / FTS operator safety + exact citations
    hits = idx.search("serial number (NX-9910-ALPHA)???", limit=3)
    assert hits and "NX-9910-ALPHA" in hits[0].content
    assert "manual.pdf (page 1)" in hits[0].citation

    hits_lab = idx.search("backup NAS IP", collection="lab")
    assert hits_lab and "192.168.1.200" in hits_lab[0].content
    ctx = format_doc_context_block(hits_lab)
    assert ctx.startswith("[LOCAL DOCS]")

    stats = idx.stats()
    assert stats["total_docs"] == 2
    assert stats["resident_ram_mb"] == 0.0

    assert idx.delete_document(d1.doc_id) is True
    assert idx.search("NX-9910-ALPHA") == []
    assert idx.delete_document("missing") is False


def test_rag_cold_tools_and_sandbox(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path / "state"))
    # Confirm RAG tools stay COLD and add zero idle prompt bloat on unrelated queries.
    specs, promoted = TM.select_prompt_specs("What is the weather in Madrid?")
    names = {s.name for s in specs}
    assert "search_local_docs" not in names
    assert "list_local_docs" not in names
    assert "index_local_doc" not in names
    assert promoted == []

    # Keyword promotion activates search_local_docs on demand.
    specs_doc, _ = TM.select_prompt_specs("Search my PDF manual for warranty")
    assert "search_local_docs" in {s.name for s in specs_doc}

    # Sandbox blocks outside allowed_roots.
    allowed = tmp_path / "allowed"
    allowed.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret outside text", encoding="utf-8")
    pol = ToolPolicy(allowed_roots=[allowed])
    blocked = index_local_doc(str(outside), policy=pol)
    assert blocked.ok is False

    inside = allowed / "handbook.md"
    inside.write_text("Emergency shutoff valve is under the kitchen sink.", encoding="utf-8")
    ok_res = index_local_doc(str(inside), policy=pol)
    assert ok_res.ok is True
    assert "handbook.md" in list_local_docs().summary
    found = search_local_docs("shutoff valve")
    assert found.ok is True and "kitchen sink" in found.summary


def test_multimodal_message_helpers_and_mmproj_planner(tmp_path: Path) -> None:
    msgs = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Read this receipt"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,iVBORw0KGgo="}},
            ],
        }
    ]
    assert last_user_text(msgs) == "Read this receipt"
    injected = inject_before_last_user(msgs, "[LOCAL DOCS]\n[1] a.md (L1): hello")
    assert isinstance(injected[0]["content"], list)
    assert "[LOCAL DOCS]" in injected[0]["content"][0]["text"]
    assert injected[0]["content"][1]["type"] == "image_url"

    imgs = extract_data_url_images(msgs)
    assert imgs == [("png", "iVBORw0KGgo=")]

    stripped = strip_image_url_parts(msgs)
    assert stripped[0]["content"] == "Read this receipt"

    spec = find_model("gemma-4-e2b")
    assert spec is not None and spec.supports_vision is True
    proj = tmp_path / "mmproj-gemma-4-e2b-f16.gguf"
    proj.write_bytes(b"fake")
    assert resolve_mmproj_path(spec, override=proj) == proj
    plan = create_deployment_plan(
        spec, simulate_profile(16.0, StorageClass.NVME), mmproj_path=proj, mode="serve"
    )
    assert plan.mmproj_path == proj
    assert "--mmproj" in plan.command


def test_gateway_doc_rag_and_ocr_fallback_plus_docs_routes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path / "state"))
    idx = LocalDocIndex()
    doc = idx.index_bytes("policy.md", b"Vacation carryover limit is 10 days per year.")

    prof = simulate_profile(16.0, StorageClass.NVME)
    spec = find_model("gemma-4-e2b")
    assert spec is not None
    plan = create_deployment_plan(spec, prof, mode="serve")
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    gw = create_app(
        plan=plan,
        profile=prof,
        upstream_url="http://127.0.0.1:18081",
    )
    routes = {r.path: r.endpoint for r in gw.routes if hasattr(r, "endpoint")}

    # 1. Verify /nadia/ui/docs upload, list, search, delete
    b64_txt = base64.b64encode(b"Door passcode is 5588.").decode()
    up_res = asyncio.run(
        routes["/nadia/ui/docs/upload"](_make_req({"filename": "home.txt", "content_b64": b64_txt}))
    )
    assert up_res["status"] == "indexed"
    new_id = up_res["document"]["doc_id"]
    assert asyncio.run(routes["/nadia/ui/docs"]())["count"] == 2
    srch = asyncio.run(routes["/nadia/ui/docs/search"](_make_req({"query": "door passcode"})))
    assert srch["count"] == 1 and "5588" in srch["hits"][0]["content"]
    assert asyncio.run(routes["/nadia/ui/docs/{doc_id}"](new_id))["status"] == "deleted"

    # 2. Verify doc_rag + OCR fallback when mmproj is not loaded
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [{"message": {"role": "assistant", "content": "Carryover is 10 days."}}],
        "usage": {"completion_tokens": 5},
    }
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)

    fake_img_b64 = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()
    req = _make_req(
        {
            "model": "gemma-4-e2b",
            "doc_rag": True,
            "doc_ids": [doc.doc_id],
            "web_search": "off",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "What is the vacation carryover limit?"},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{fake_img_b64}"},
                        },
                    ],
                }
            ],
        }
    )
    with (
        patch("nadia.rag.extractors.extract_image_ocr_text", return_value="INVOICE #9001"),
        patch("nadia.server.chat_proxy.httpx.AsyncClient", return_value=mock_client),
    ):
        resp = asyncio.run(routes["/v1/chat/completions"](req))

    assert resp.status_code == 200
    sent_msgs = mock_client.post.call_args.kwargs["json"]["messages"]
    last_content = sent_msgs[-1]["content"]
    # image_url must be stripped so non-VLM llama-server never returns HTTP 400.
    assert isinstance(last_content, str)
    assert "[LOCAL DOCS]" in last_content
    assert "10 days per year" in last_content
    assert "[ATTACHED IMAGE OCR]" in last_content
    assert "INVOICE #9001" in last_content

    # 3. Verify native --mmproj passthrough keeps image_url intact.
    plan_vis = plan.model_copy(update={"mmproj_path": tmp_path / "mmproj.gguf"})
    gw_vis = create_app(
        plan=plan_vis,
        profile=prof,
        upstream_url="http://127.0.0.1:18081",
    )
    routes_vis = {r.path: r.endpoint for r in gw_vis.routes if hasattr(r, "endpoint")}
    assert asyncio.run(routes_vis["/health"]())["vision_ready"] is True
    req_vis = _make_req(
        {
            "model": "gemma-4-e2b",
            "web_search": "off",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Describe this photo"},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{fake_img_b64}"},
                        },
                    ],
                }
            ],
        }
    )
    with patch("nadia.server.chat_proxy.httpx.AsyncClient", return_value=mock_client):
        resp_vis = asyncio.run(routes_vis["/v1/chat/completions"](req_vis))
    assert resp_vis.status_code == 200
    sent_vis_content = mock_client.post.call_args.kwargs["json"]["messages"][-1]["content"]
    assert isinstance(sent_vis_content, list)
    assert any(it.get("type") == "image_url" for it in sent_vis_content)
