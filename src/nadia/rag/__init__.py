"""Phase 8 zero-bloat local document RAG package (SQLite FTS5 + BM25 + transient OCR)."""

from nadia.rag.extractors import (
    SUPPORTED_DOC_EXTENSIONS,
    ExtractedChunk,
    extract_document_chunks,
    extract_image_ocr_text,
)
from nadia.rag.store import (
    DocChunkHit,
    IndexedDocument,
    LocalDocIndex,
    default_rag_db_path,
    format_doc_context_block,
)

__all__ = [
    "DocChunkHit",
    "ExtractedChunk",
    "IndexedDocument",
    "LocalDocIndex",
    "SUPPORTED_DOC_EXTENSIONS",
    "default_rag_db_path",
    "extract_document_chunks",
    "extract_image_ocr_text",
    "format_doc_context_block",
]
