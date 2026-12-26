"""Phase 4 Layer 5: Dynamic Optical Context Recall (zero-residency OCR skill)."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field

OPTICAL_RECALL_TOOL_SCHEMA: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "recall_archived_context",
        "description": (
            "Search image-archived past conversation pages and invoke a transient on-disk "
            "OCR worker (Indra/Myna/franken_ocr) to extract relevant snippets into context."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Keywords or topic to locate in archived context pages.",
                },
                "session_id": {
                    "type": "string",
                    "description": "Optional session identifier to narrow recall scope.",
                },
                "limit": {
                    "type": "integer",
                    "default": 3,
                    "description": "Maximum number of archived pages to inspect.",
                },
            },
            "required": ["query"],
        },
    },
}


class OpticalRecallConfig(BaseModel):
    """Configuration for skill-invoked on-disk OCR recall."""

    engine_id: str = "indra-ocr"
    max_transient_ram_mb: float = 200.0
    reclaim_on_exit: bool = True
    archive_dir: Path = Field(
        default_factory=lambda: (
            Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "optical_archive"
        )
    )


class ArchivedContextPage(BaseModel):
    """Metadata record pointing to an image-archived slice of conversation history."""

    page_id: str
    session_id: str
    turn_range: str
    image_path: str
    tags: list[str] = Field(default_factory=list)
    summary: str = ""
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class RecallResult(BaseModel):
    """Text extracted by a transient OCR worker, plus RAM reclamation telemetry."""

    page_id: str
    extracted_text: str
    transient_ram_mb: float = Field(ge=0)
    reclaimed: bool = True


class OcrSkillWorker(Protocol):
    """Contract for zero-residency OCR workers spawned per recall request."""

    def extract_text(self, image_path: Path, page_id: str) -> RecallResult:
        """Load OCR engine, read image_path, release all worker RAM, and return text."""
        ...


class OpticalMemoryIndex:
    """Zero-RAM-residency JSON disk index for image-archived conversation pages."""

    def __init__(self, archive_dir: Path | None = None) -> None:
        base = archive_dir or (
            Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "optical_archive"
        )
        self.archive_dir = Path(base)
        self.index_path = self.archive_dir / "index.json"

    def _load(self) -> list[ArchivedContextPage]:
        if not self.index_path.exists():
            return []
        raw = json.loads(self.index_path.read_text(encoding="utf-8"))
        return [ArchivedContextPage.model_validate(item) for item in raw]

    def _save(self, pages: list[ArchivedContextPage]) -> None:
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        payload = [p.model_dump(mode="json") for p in pages]
        self.index_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def archive_page(
        self,
        page_id: str,
        session_id: str,
        turn_range: str,
        image_path: str | Path,
        tags: list[str] | None = None,
        summary: str = "",
    ) -> ArchivedContextPage:
        """Record or update an image-archived conversation page on disk."""
        pages = [p for p in self._load() if p.page_id != page_id]
        entry = ArchivedContextPage(
            page_id=page_id,
            session_id=session_id,
            turn_range=turn_range,
            image_path=str(image_path),
            tags=list(tags or []),
            summary=summary,
        )
        pages.append(entry)
        self._save(pages)
        return entry

    def list_pages(self, session_id: str | None = None) -> list[ArchivedContextPage]:
        """List archived pages, optionally filtered by session_id."""
        pages = self._load()
        if session_id:
            return [p for p in pages if p.session_id == session_id]
        return pages

    def search(
        self,
        query: str,
        session_id: str | None = None,
        limit: int = 5,
    ) -> list[ArchivedContextPage]:
        """Lightweight keyword search over tags, summary, and turn metadata."""
        tokens = [t for t in query.lower().split() if t]
        candidates = self.list_pages(session_id=session_id)
        if not tokens:
            return candidates[-limit:]

        scored: list[tuple[int, ArchivedContextPage]] = []
        for page in candidates:
            haystack = " ".join([page.page_id, page.summary, *page.tags]).lower()
            score = sum(1 for tok in tokens if tok in haystack)
            if score > 0:
                scored.append((score, page))

        scored.sort(key=lambda pair: (-pair[0], pair[1].created_at))
        return [page for _, page in scored[:limit]]
