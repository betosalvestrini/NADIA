"""COLD lazy-loaded tools for zero-bloat local SQLite FTS5 Document RAG."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from nadia.rag.store import LocalDocIndex, format_doc_context_block
from nadia.tools.personal_tools import ToolExecutionResult


def search_local_docs(
    query: str,
    limit: int = 4,
    collection: str = "",
) -> ToolExecutionResult:
    """Search indexed local PDFs, Markdown, CSV, DOCX, and text files via SQLite FTS5 BM25."""
    cleaned = (query or "").strip()
    if not cleaned:
        return ToolExecutionResult(
            tool="search_local_docs",
            summary="Provide a non-empty search query for local documents.",
            ok=False,
        )
    idx = LocalDocIndex()
    hits = idx.search(cleaned, limit=limit, collection=collection.strip() or None)
    if not hits:
        return ToolExecutionResult(
            tool="search_local_docs",
            summary=f"No matching passages found in local documents for '{cleaned}'.",
            data={"hits": [], "query": cleaned},
        )
    return ToolExecutionResult(
        tool="search_local_docs",
        summary=format_doc_context_block(hits),
        data={"hits": [h.model_dump(mode="json") for h in hits], "query": cleaned},
    )


def list_local_docs() -> ToolExecutionResult:
    """List documents currently indexed in the local FTS5 store with storage stats."""
    idx = LocalDocIndex()
    docs = idx.list_documents()
    stats = idx.stats()
    if not docs:
        return ToolExecutionResult(
            tool="list_local_docs",
            summary=(
                "No local documents are indexed yet. Upload a file in UI or run "
                "'nadia docs add <path>'."
            ),
            data={"documents": [], "stats": stats},
        )
    lines = [
        f"- {d.filename} [{d.doc_id}] ({d.chunk_count} chunks, {d.collection})"
        for d in docs[:30]
    ]
    return ToolExecutionResult(
        tool="list_local_docs",
        summary=(
            f"{stats['total_docs']} document(s), {stats['total_chunks']} chunks "
            f"({stats['db_size_kb']} KB on disk, 0 MB idle RAM):\n" + "\n".join(lines)
        ),
        data={"documents": [d.model_dump(mode="json") for d in docs], "stats": stats},
    )


def index_local_doc(
    path: str,
    collection: str = "default",
    allow_ocr: bool = True,
    policy: Any = None,
) -> ToolExecutionResult:
    """Index a sandboxed local file (Desktop/Documents/Downloads or policy allowed_roots)."""
    from nadia.tools.guardrails import ToolPolicy
    from nadia.tools.sandbox_tools import validate_safe_path

    raw_path = (path or "").strip()
    if not raw_path:
        return ToolExecutionResult(
            tool="index_local_doc",
            summary="Provide a local file path to index.",
            ok=False,
        )
    pol = policy if isinstance(policy, ToolPolicy) else ToolPolicy()
    candidate = Path(raw_path).expanduser().resolve()
    try:
        safe_path = validate_safe_path(str(candidate), pol)
    except Exception as exc:
        return ToolExecutionResult(
            tool="index_local_doc",
            summary=f"Blocked indexing '{raw_path}': {exc}",
            ok=False,
        )
    if not safe_path.is_file():
        return ToolExecutionResult(
            tool="index_local_doc",
            summary=f"File not found: {safe_path}",
            ok=False,
        )
    try:
        doc = LocalDocIndex().index_file(safe_path, collection=collection, allow_ocr=allow_ocr)
    except Exception as exc:
        return ToolExecutionResult(
            tool="index_local_doc",
            summary=f"Failed to index '{safe_path.name}': {exc}",
            ok=False,
        )
    return ToolExecutionResult(
        tool="index_local_doc",
        summary=f"Indexed '{doc.filename}' ({doc.chunk_count} chunks, id={doc.doc_id}).",
        data={"document": doc.model_dump(mode="json")},
    )
