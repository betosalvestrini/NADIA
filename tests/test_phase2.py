"""Unit tests for Phase 2: speculative planning, memory guard, and KV session endpoints."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from nadia_profiler import StorageClass, compute_memory_budget, simulate_profile
from starlette.requests import Request

from nadia.catalog.recommender import find_model
from nadia.deploy.planner import create_deployment_plan
from nadia.server.app import create_app


def _make_json_request(payload: dict) -> Request:
    import json

    body = json.dumps(payload).encode("utf-8")

    async def _receive() -> dict:
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/v1/chat/completions",
        "headers": [(b"content-type", b"application/json")],
    }
    return Request(scope, _receive)


def _get_endpoint(fastapi_app, path: str, method: str = "GET"):
    for route in fastapi_app.routes:
        if getattr(route, "path", None) == path and method in getattr(route, "methods", set()):
            return route.endpoint
    raise AssertionError(f"Route {method} {path} not found")


def test_planner_speculation_and_tight_ram_fallback(tmp_path: Path) -> None:
    target = find_model("llama-3.2-3b-q4")
    draft = find_model("llama-3.2-1b-q4")
    assert target is not None and draft is not None

    # Roomy host -> draft-simple accepted + explicit kv_quant q4_0 override
    roomy = simulate_profile(16.0, StorageClass.NVME, channels=2).model_copy(
        update={"available_ram_gb": 8.0}
    )
    p_draft = create_deployment_plan(
        target,
        roomy,
        spec_type="draft-simple",
        draft_model=draft,
        draft_model_path=tmp_path / "draft.gguf",
        draft_max=6,
        slot_save_path=tmp_path / "slots",
        kv_quant="q4_0",
    )
    assert p_draft.spec_type == "draft-simple"
    assert p_draft.kv_quant == "q4_0"
    assert "-ctk" in p_draft.command and "q4_0" in p_draft.command
    assert "--spec-draft-model" in p_draft.command
    assert "--slot-save-path" in p_draft.command

    # Tight 4 GB host -> auto-fallback to zero-RAM ngram-cache
    tight = simulate_profile(4.0, StorageClass.NVME, channels=1).model_copy(
        update={"available_ram_gb": 2.4}
    )
    p_fb = create_deployment_plan(
        target,
        tight,
        budget=compute_memory_budget(tight),
        spec_type="draft-simple",
        draft_model=draft,
        draft_model_path=tmp_path / "draft.gguf",
    )
    assert p_fb.spec_type == "ngram-cache"
    assert "ngram-cache" in p_fb.command
    assert any("falling back to zero-RAM ngram-cache" in w for w in p_fb.warnings)


def test_gateway_kv_session_save_list_restore(tmp_path: Path) -> None:
    slot_dir = tmp_path / "slots"
    kv_dir = tmp_path / "sessions"
    slot_dir.mkdir()
    profile = simulate_profile(16.0, StorageClass.NVME, channels=2)

    fastapi_app = create_app(
        profile=profile,
        upstream_url="http://127.0.0.1:18081",
        slot_save_dir=slot_dir,
        kv_store_dir=kv_dir,
    )
    save_ep = _get_endpoint(fastapi_app, "/nadia/sessions/{session_id}/save", "POST")
    list_ep = _get_endpoint(fastapi_app, "/nadia/sessions", "GET")
    restore_ep = _get_endpoint(fastapi_app, "/nadia/sessions/{session_id}/restore", "POST")
    delete_ep = _get_endpoint(fastapi_app, "/nadia/sessions/{session_id}", "DELETE")
    chat_ep = _get_endpoint(fastapi_app, "/v1/chat/completions", "POST")
    tel_ep = _get_endpoint(fastapi_app, "/nadia/telemetry", "GET")

    raw_bytes = b"\x01\x3c\x02\x3c\x03\x3c\x04\x3c" * 1024

    async def _fake_post(url: str, json=None):
        resp = MagicMock()
        resp.status_code = 200
        resp.text = "{}"
        if "action=save" in url:
            (slot_dir / json["filename"]).write_bytes(raw_bytes)
        elif "action=restore" in url:
            assert (slot_dir / json["filename"]).read_bytes() == raw_bytes
        elif url.endswith("/v1/chat/completions"):
            resp.json = lambda: {
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"completion_tokens": 8},
                "timings": {"predicted_per_second": 48.25},
            }
        return resp

    fake_client = MagicMock()
    fake_client.__aenter__ = MagicMock(return_value=fake_client)
    fake_client.__aexit__ = MagicMock(return_value=False)
    fake_client.post = _fake_post

    async def _fake_aenter(*args):
        return fake_client

    async def _fake_aexit(*args):
        return False

    fake_client.__aenter__ = _fake_aenter
    fake_client.__aexit__ = _fake_aexit

    async def _run() -> None:
        with patch("nadia.server.routes_sessions.httpx.AsyncClient", return_value=fake_client):
            saved = await save_ep("demo")
            assert saved["status"] == "saved"
            assert "L1" in saved["stats"]["method"]
            assert saved["stats"]["compression_ratio"] > 5.0
            assert not (slot_dir / "demo.bin").exists()

            listed = await list_ep()
            assert listed["count"] == 1

            restored = await restore_ep("demo")
            assert restored["status"] == "restored"
            assert not (slot_dir / "demo.bin").exists()

            await chat_ep(
                _make_json_request({"messages": [{"role": "user", "content": "hi"}]})
            )
            tel = await tel_ep()
            assert tel["last_tok_s"] == 48.25

            deleted = await delete_ep("demo")
            assert deleted["status"] == "deleted"
            assert (await list_ep())["count"] == 0
            with pytest.raises(HTTPException) as exc:
                await delete_ep("demo")
            assert exc.value.status_code == 404

    asyncio.run(_run())


def test_mtp_catalog_entry_and_planner_flags() -> None:
    spec = find_model("qwen3.5-2b-mtp-q4")
    assert spec is not None
    assert spec.hf_repo == "unsloth/Qwen3.5-2B-MTP-GGUF"

    roomy = simulate_profile(16.0, StorageClass.NVME, channels=2).model_copy(
        update={"available_ram_gb": 8.0}
    )
    plan = create_deployment_plan(spec, roomy, spec_type="draft-mtp", draft_max=4)
    assert plan.spec_type == "draft-mtp"
    assert "--spec-type" in plan.command and "draft-mtp" in plan.command
    assert "--spec-draft-n-max" in plan.command and "4" in plan.command


def test_gateway_kvtc_slot_save_and_restore(tmp_path: Path) -> None:
    import struct

    import numpy as np

    slot_dir = tmp_path / "slots"
    kv_dir = tmp_path / "sessions"
    slot_dir.mkdir()
    profile = simulate_profile(16.0, StorageClass.NVME, channels=2)
    fastapi_app = create_app(
        profile=profile,
        upstream_url="http://127.0.0.1:18082",
        slot_save_dir=slot_dir,
        kv_store_dir=kv_dir,
    )
    save_ep = _get_endpoint(fastapi_app, "/nadia/sessions/{session_id}/save", "POST")
    restore_ep = _get_endpoint(fastapi_app, "/nadia/sessions/{session_id}/restore", "POST")

    rng = np.random.default_rng(11)
    n_cells, dim = 64, 128
    size_row = dim * 2
    parts = [b"qsgg" + b"\x00" * 60]
    for _ in range(2):
        mat = (
            rng.normal(0, 1, size=(n_cells, 4)).astype(np.float32)
            @ rng.normal(0, 1, size=(4, dim)).astype(np.float32)
        ).astype(np.float16)
        parts.append(struct.pack("<IQ", 1, size_row))
        parts.append(mat.tobytes())
    raw_blob = b"".join(parts)

    async def _fake_post(url: str, json=None):
        resp = MagicMock()
        resp.status_code = 200
        resp.text = "{}"
        if "action=save" in url:
            (slot_dir / json["filename"]).write_bytes(raw_blob)
        elif "action=restore" in url:
            assert len((slot_dir / json["filename"]).read_bytes()) == len(raw_blob)
        return resp

    fake_client = MagicMock()

    async def _fake_aenter(*args):
        return fake_client

    async def _fake_aexit(*args):
        return False

    fake_client.__aenter__ = _fake_aenter
    fake_client.__aexit__ = _fake_aexit
    fake_client.post = _fake_post

    async def _run() -> None:
        with patch("nadia.server.routes_sessions.httpx.AsyncClient", return_value=fake_client):
            saved = await save_ep("kvtc-sess", level=1, codec="kvtc", rank_ratio=0.125, bits=4)
            assert saved["status"] == "saved"
            assert saved["stats"]["method"].startswith("kvtc-slot(")
            assert saved["stats"]["compression_ratio"] >= 5.0
            restored = await restore_ep("kvtc-sess")
            assert restored["status"] == "restored"

    asyncio.run(_run())


def test_gateway_async_kv_save_progress_and_cancel(tmp_path: Path) -> None:
    import struct

    import numpy as np

    slot_dir = tmp_path / "slots"
    kv_dir = tmp_path / "sessions"
    slot_dir.mkdir()
    profile = simulate_profile(16.0, StorageClass.NVME, channels=2)
    fastapi_app = create_app(
        profile=profile,
        upstream_url="http://127.0.0.1:18083",
        slot_save_dir=slot_dir,
        kv_store_dir=kv_dir,
    )
    save_ep = _get_endpoint(fastapi_app, "/nadia/sessions/{session_id}/save", "POST")
    job_ep = _get_endpoint(fastapi_app, "/nadia/sessions/jobs/{job_id}", "GET")
    cancel_ep = _get_endpoint(fastapi_app, "/nadia/sessions/jobs/{job_id}", "DELETE")

    rng = np.random.default_rng(23)
    n_cells, dim = 64, 128
    size_row = dim * 2
    parts = [b"qsgg" + b"\x00" * 60]
    for _ in range(4):
        mat = (
            rng.normal(0, 1, size=(n_cells, 4)).astype(np.float32)
            @ rng.normal(0, 1, size=(4, dim)).astype(np.float32)
        ).astype(np.float16)
        parts.append(struct.pack("<IQ", 1, size_row))
        parts.append(mat.tobytes())
    raw_blob = b"".join(parts)

    async def _fake_post(url: str, json=None):
        resp = MagicMock()
        resp.status_code = 200
        resp.text = "{}"
        if "action=save" in url:
            (slot_dir / json["filename"]).write_bytes(raw_blob)
        return resp

    fake_client = MagicMock()

    async def _fake_aenter(*args):
        return fake_client

    async def _fake_aexit(*args):
        return False

    fake_client.__aenter__ = _fake_aenter
    fake_client.__aexit__ = _fake_aexit
    fake_client.post = _fake_post

    async def _run() -> None:
        with patch("nadia.server.routes_sessions.httpx.AsyncClient", return_value=fake_client):
            queued = await save_ep(
                "async-ok",
                level=1,
                codec="kvtc",
                async_save=True,
                k_rank_ratio=0.5,
                v_rank_ratio=0.25,
                k_bits=4,
                v_bits=4,
                sink_tokens=8,
                recent_tokens=32,
            )
            assert queued["status"] == "queued"
            job_id = queued["job_id"]
            for _ in range(100):
                st = await job_ep(job_id)
                if st["status"] in {"completed", "failed", "cancelled"}:
                    break
                await asyncio.sleep(0.05)
            assert st["status"] == "completed"
            assert st["progress"] == 1.0
            assert st["stats"] is not None

            queued_c = await save_ep(
                "async-cancel",
                level=1,
                codec="kvtc",
                async_save=True,
                k_rank_ratio=0.5,
                v_rank_ratio=0.25,
                k_bits=4,
                v_bits=4,
                sink_tokens=8,
                recent_tokens=32,
            )
            cj = queued_c["job_id"]
            res_c = await cancel_ep(cj)
            assert res_c["status"] == "cancelling"
            for _ in range(100):
                stc = await job_ep(cj)
                if stc["status"] in {"completed", "failed", "cancelled"}:
                    break
                await asyncio.sleep(0.05)
            assert stc["status"] in {"cancelled", "completed"}
            with pytest.raises(HTTPException) as exc:
                await job_ep("missing-job")
            assert exc.value.status_code == 404

    asyncio.run(_run())
