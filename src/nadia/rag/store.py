"""Zero-bloat SQLite FTS5 + BM25 local document index (0 MB permanent embedding RAM)."""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from nadia.rag.extractors import (
    SUPPORTED_DOC_EXTENSIONS,
    extract_document_chunks,
)

MAX_DOC_BYTES = 15 * 1024 * 1024  # 15 MiB safety cap
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_STOP_WORDS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
        "have", "has", "had", "not", "but", "what", "when", "where", "which", "who",
        "how", "can", "could", "would", "should", "about", "into", "your", "our",
        "their", "does", "did", "show", "find", "tell", "give", "list",
    }
)


class IndexedDocument(BaseModel):
    """Metadata row for a document stored in the local FTS5 index."""

    doc_id: str
    filename: str
    source_path: str = ""
    collection: str = "default"
    sha256: str
    size_bytes: int
    chunk_count: int
    indexed_at: str


class DocChunkHit(BaseModel):
    """Ranked BM25 retrieval hit with exact file + page/line citation."""

    doc_id: str
    filename: str
    collection: str
    locator: str
    content: str
    score: float
    citation: str = Field(default="")


def default_rag_db_path() -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir:
        return Path(state_dir) / "docs_fts5.sqlite3"
    base = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    return base / "docs_fts5.sqlite3"


def _build_fts_queries(raw_query: str) -> list[str]:
    """Sanitize arbitrary user text into safe FTS5 MATCH expressions (AND then OR)."""
    raw_tokens = [t.lower() for t in _TOKEN_RE.findall(raw_query or "")]
    if not raw_tokens:
        return []
    filtered = [t for t in raw_tokens if len(t) > 1 and t not in _STOP_WORDS]
    terms = (filtered or raw_tokens)[:10]
    deduped = list(dict.fromkeys(terms))
    quoted = [f'"{t}"' for t in deduped]
    if len(quoted) == 1:
        return [quoted[0]]
    return [" AND ".join(quoted), " OR ".join(quoted)]


class LocalDocIndex:
    """Persistent SQLite FTS5 BM25 index requiring zero resident model weights."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else default_rag_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path), timeout=10.0)
        con.row_factory = sqlite3.Row
        return con

    def _init_schema(self) -> None:
        with self._connect() as con:
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    doc_id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    source_path TEXT NOT NULL DEFAULT '',
                    collection TEXT NOT NULL DEFAULT 'default',
                    sha256 TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    indexed_at TEXT NOT NULL
                )
                """
            )
            con.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS doc_chunks USING fts5(
                    doc_id UNINDEXED,
                    filename,
                    collection UNINDEXED,
                    locator UNINDEXED,
                    content,
                    tokenize = 'porter unicode61'
                )
                """
            )
            con.commit()

    def index_bytes(
        self,
        filename: str,
        data: bytes,
        *,
        source_path: str = "",
        collection: str = "default",
        allow_ocr: bool = True,
    ) -> IndexedDocument:
        """Extract and index document bytes with deduplication on (source_path, sha256)."""
        clean_name = Path(filename).name.strip() or "document.txt"
        if len(data) > MAX_DOC_BYTES:
            raise ValueError(
                f"File '{clean_name}' exceeds {MAX_DOC_BYTES // (1024 * 1024)} MiB limit."
            )
        digest = hashlib.sha256(data).hexdigest()
        doc_id = hashlib.sha256(f"{source_path}|{clean_name}|{digest}".encode()).hexdigest()[:12]

        with self._connect() as con:
            existing = con.execute(
                "SELECT * FROM documents WHERE doc_id = ?", (doc_id,)
            ).fetchone()
            if existing is not None:
                return IndexedDocument(**dict(existing))

        chunks = extract_document_chunks(clean_name, data, allow_ocr=allow_ocr)
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        doc = IndexedDocument(
            doc_id=doc_id,
            filename=clean_name,
            source_path=source_path,
            collection=collection.strip() or "default",
            sha256=digest,
            size_bytes=len(data),
            chunk_count=len(chunks),
            indexed_at=now_iso,
        )
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO documents
                    (doc_id, filename, source_path, collection, sha256, size_bytes,
                     chunk_count, indexed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc.doc_id,
                    doc.filename,
                    doc.source_path,
                    doc.collection,
                    doc.sha256,
                    doc.size_bytes,
                    doc.chunk_count,
                    doc.indexed_at,
                ),
            )
            if chunks:
                con.executemany(
                    """
                    INSERT INTO doc_chunks (doc_id, filename, collection, locator, content)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    [
                        (doc.doc_id, doc.filename, doc.collection, c.locator, c.content)
                        for c in chunks
                    ],
                )
            con.commit()
        return doc

    def index_file(
        self,
        path: Path | str,
        *,
        collection: str = "default",
        allow_ocr: bool = True,
    ) -> IndexedDocument:
        """Read and index a local file."""
        p = Path(path).expanduser().resolve()
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {p}")
        data = p.read_bytes()
        return self.index_bytes(
            p.name,
            data,
            source_path=str(p),
            collection=collection,
            allow_ocr=allow_ocr,
        )

    def index_folder(
        self,
        folder: Path | str,
        *,
        collection: str = "default",
        recursive: bool = False,
        allow_ocr: bool = True,
    ) -> list[IndexedDocument]:
        """Index supported files inside a local folder."""
        root = Path(folder).expanduser().resolve()
        if not root.is_dir():
            raise NotADirectoryError(f"Directory not found: {root}")
        it = root.rglob("*") if recursive else root.iterdir()
        indexed: list[IndexedDocument] = []
        for entry in sorted(it):
            if not entry.is_file():
                continue
            if entry.suffix.lower() not in SUPPORTED_DOC_EXTENSIONS:
                continue
            try:
                if entry.stat().st_size > MAX_DOC_BYTES:
                    continue
                indexed.append(
                    self.index_file(entry, collection=collection, allow_ocr=allow_ocr)
                )
            except Exception:
                continue
        return indexed

    def search(
        self,
        query: str,
        *,
        limit: int = 4,
        collection: str | None = None,
        doc_ids: list[str] | None = None,
    ) -> list[DocChunkHit]:
        """Search indexed chunks via SQLite FTS5 BM25 ranking."""
        exprs = _build_fts_queries(query)
        if not exprs:
            return []
        cap = max(1, min(int(limit), 20))
        with self._connect() as con:
            for expr in exprs:
                clauses = ["doc_chunks MATCH ?"]
                params: list[Any] = [expr]
                if collection:
                    clauses.append("collection = ?")
                    params.append(collection)
                if doc_ids:
                    placeholders = ",".join("?" for _ in doc_ids)
                    clauses.append(f"doc_id IN ({placeholders})")
                    params.extend(doc_ids)
                params.append(cap)
                sql = (
                    "SELECT doc_id, filename, collection, locator, content, "
                    "bm25(doc_chunks) AS rank "
                    "FROM doc_chunks "
                    f"WHERE {' AND '.join(clauses)} "
                    "ORDER BY rank LIMIT ?"
                )
                try:
                    rows = con.execute(sql, params).fetchall()
                except sqlite3.OperationalError:
                    continue
                if rows:
                    hits: list[DocChunkHit] = []
                    for r in rows:
                        # SQLite bm25() returns negative values where lower is better.
                        score = round(abs(float(r["rank"])), 4)
                        fname = str(r["filename"])
                        loc = str(r["locator"])
                        hits.append(
                            DocChunkHit(
                                doc_id=str(r["doc_id"]),
                                filename=fname,
                                collection=str(r["collection"]),
                                locator=loc,
                                content=str(r["content"]),
                                score=score,
                                citation=f"{fname} ({loc})",
                            )
                        )
                    return hits
        return []

    def list_documents(self) -> list[IndexedDocument]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM documents ORDER BY indexed_at DESC"
            ).fetchall()
        return [IndexedDocument(**dict(r)) for r in rows]

    def delete_document(self, doc_id: str) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
            con.execute("DELETE FROM doc_chunks WHERE doc_id = ?", (doc_id,))
            con.commit()
            return cur.rowcount > 0

    def stats(self) -> dict[str, Any]:
        with self._connect() as con:
            row = con.execute(
                "SELECT COUNT(*) AS docs, COALESCE(SUM(chunk_count), 0) AS chunks FROM documents"
            ).fetchone()
        size_kb = round(self.db_path.stat().st_size / 1024.0, 1) if self.db_path.is_file() else 0.0
        return {
            "total_docs": int(row["docs"]) if row else 0,
            "total_chunks": int(row["chunks"]) if row else 0,
            "db_size_kb": size_kb,
            "db_path": str(self.db_path),
            "resident_ram_mb": 0.0,
        }


def format_doc_context_block(hits: list[DocChunkHit], *, max_chars: int = 2400) -> str:
    """Format BM25 retrieval hits with inline citations for LLM prompt injection."""
    if not hits:
        return ""
    lines = ["[LOCAL DOCS]"]
    used = len(lines[0])
    for i, h in enumerate(hits, start=1):
        snippet = h.content.strip()
        block = f"[{i}] {h.citation}: {snippet}"
        if used + len(block) > max_chars and i > 1:
            break
        lines.append(block)
        used += len(block) + 1
    return "\n".join(lines)
