"""Gateway routes for Phase 8 zero-bloat SQLite FTS5 Local Document RAG."""

from __future__ import annotations

import base64
import binascii
from typing import Any

import anyio
from fastapi import FastAPI, HTTPException, Request

from nadia.rag.store import MAX_DOC_BYTES, LocalDocIndex


def register_docs_routes(app: FastAPI) -> None:
    """Register /nadia/ui/docs endpoints backed by zero-RAM SQLite FTS5."""

    @app.get("/nadia/ui/docs")
    async def ui_docs_list() -> dict[str, Any]:
        idx = LocalDocIndex()
        docs = [d.model_dump(mode="json") for d in idx.list_documents()]
        return {"count": len(docs), "documents": docs, "stats": idx.stats()}

    @app.post("/nadia/ui/docs/upload")
    async def ui_docs_upload(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        filename = str(body.get("filename") or "").strip()
        content_b64 = str(body.get("content_b64") or "").strip()
        collection = str(body.get("collection") or "default").strip() or "default"
        allow_ocr = bool(body.get("ocr", True))
        if not filename or not content_b64:
            raise HTTPException(
                status_code=400, detail="Provide 'filename' and 'content_b64'."
            )
        if "," in content_b64 and content_b64.startswith("data:"):
            content_b64 = content_b64.split(",", 1)[1]
        try:
            raw = base64.b64decode(content_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Invalid base64 payload.") from exc
        if len(raw) > MAX_DOC_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Document exceeds {MAX_DOC_BYTES // (1024 * 1024)} MiB limit.",
            )
        try:
            doc = await anyio.to_thread.run_sync(
                lambda: LocalDocIndex().index_bytes(
                    filename, raw, collection=collection, allow_ocr=allow_ocr
                )
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "status": "indexed",
            "document": doc.model_dump(mode="json"),
            "stats": LocalDocIndex().stats(),
        }

    @app.post("/nadia/ui/docs/search")
    async def ui_docs_search(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        query = str(body.get("query") or "").strip()
        limit = int(body.get("limit") or 5)
        collection = str(body.get("collection") or "").strip() or None
        raw_doc_ids = body.get("doc_ids")
        doc_ids = [str(d) for d in raw_doc_ids] if isinstance(raw_doc_ids, list) else None
        if not query:
            raise HTTPException(status_code=400, detail="Provide non-empty 'query'.")
        hits = await anyio.to_thread.run_sync(
            lambda: LocalDocIndex().search(
                query, limit=limit, collection=collection, doc_ids=doc_ids
            )
        )
        return {
            "query": query,
            "count": len(hits),
            "hits": [h.model_dump(mode="json") for h in hits],
        }

    @app.delete("/nadia/ui/docs/{doc_id}")
    async def ui_docs_delete(doc_id: str) -> dict[str, Any]:
        idx = LocalDocIndex()
        if not idx.delete_document(doc_id):
            raise HTTPException(status_code=404, detail=f"Document not found: {doc_id}")
        return {"status": "deleted", "doc_id": doc_id, "stats": idx.stats()}
