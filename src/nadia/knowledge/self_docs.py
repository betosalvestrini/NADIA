"""Built-in offline N.A.D.I.A. Handbook FTS5 index (0 MB idle RAM, 100% offline)."""

from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

from pydantic import BaseModel

import nadia

_HANDBOOK_DIR = Path(__file__).resolve().parent / "handbook"
_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_STOP_WORDS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
        "have", "has", "had", "not", "but", "what", "when", "where", "which", "who",
        "how", "can", "could", "would", "should", "about", "into", "your", "does",
        "did", "tell", "explain", "nadia", "mochi",
    }
)
_SELF_HELP_RE = re.compile(
    r"\b(?:in nadia|about nadia|does nadia|how do i .*nadia|nadia['’]s|"
    r"hot and cold tool|serve[- ]only mode|a2ui|nadia handbook|nadia doctor|"
    r"offline handbook|what can you do|how do your .* work|how does your .* work|"
    r"how do i connect google calendar|connect.*google calendar|"
    r"connect.*(?:icloud|outlook|caldav)|write access|secret address.*(?:ics|ical)|"
    r"how do i set up home assistant|"
    r"how do i back up nadia|does nadia collect telemetry|free ram hibernate)\b",
    flags=re.I,
)


class HandbookHit(BaseModel):
    """Ranked section from N.A.D.I.A.'s bundled offline Markdown handbook."""

    file: str
    section: str
    content: str
    score: float


def is_nadia_self_help_query(query: str) -> bool:
    """Return True when a user is asking how N.A.D.I.A. itself works or how to configure it."""
    q = re.sub(r"\bn\.a\.d\.i\.a\.?", "nadia", (query or "").strip(), flags=re.I)
    if not q:
        return False
    return bool(_SELF_HELP_RE.search(q))


def _default_handbook_db_path() -> Path:
    ver = re.sub(r"[^A-Za-z0-9._-]", "_", str(getattr(nadia, "__version__", "dev")))
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir:
        return Path(state_dir) / f"nadia_handbook_{ver}.sqlite3"
    base = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    return base / f"nadia_handbook_{ver}.sqlite3"


def _split_markdown_sections(filename: str, text: str) -> list[tuple[str, str, str]]:
    sections: list[tuple[str, str, str]] = []
    cur_heading = filename
    buf: list[str] = []
    for line in text.splitlines():
        if line.startswith("#"):
            if buf:
                body = "\n".join(buf).strip()
                if body:
                    sections.append((filename, cur_heading, body))
                buf = []
            cur_heading = line.lstrip("#").strip() or filename
        else:
            buf.append(line)
    if buf:
        body = "\n".join(buf).strip()
        if body:
            sections.append((filename, cur_heading, body))
    return sections


class NadiaHandbookIndex:
    """Version-hashed SQLite FTS5 index over bundled plain-English N.A.D.I.A. docs."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path is not None else _default_handbook_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_indexed()

    def _connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path), timeout=10.0)
        con.row_factory = sqlite3.Row
        return con

    def _ensure_indexed(self) -> None:
        if self.db_path.exists() and self.db_path.stat().st_size > 0:
            try:
                with self._connect() as con:
                    cnt = int(con.execute("SELECT COUNT(*) FROM handbook_fts").fetchone()[0])
                    if cnt > 0:
                        return
            except sqlite3.Error:
                pass
        with self._connect() as con:
            con.execute("DROP TABLE IF EXISTS handbook_fts")
            con.execute(
                "CREATE VIRTUAL TABLE handbook_fts USING fts5(file, section, content)"
            )
            if _HANDBOOK_DIR.is_dir():
                for md in sorted(_HANDBOOK_DIR.glob("*.md")):
                    raw = md.read_text(encoding="utf-8")
                    for fname, heading, body in _split_markdown_sections(md.name, raw):
                        con.execute(
                            "INSERT INTO handbook_fts (file, section, content) VALUES (?, ?, ?)",
                            (fname, heading, body),
                        )

    def search(self, query: str, *, limit: int = 3) -> list[HandbookHit]:
        tokens = [t.lower() for t in _TOKEN_RE.findall(query or "")]
        terms = list(dict.fromkeys([t for t in tokens if len(t) > 1 and t not in _STOP_WORDS]))[:8]
        if not terms:
            terms = [t for t in tokens if len(t) > 1][:4]
        if not terms:
            return []
        queries = (
            [" AND ".join(f'"{t}"' for t in terms), " OR ".join(f'"{t}"' for t in terms)]
            if len(terms) > 1
            else [f'"{terms[0]}"']
        )
        seen: set[tuple[str, str]] = set()
        hits: list[HandbookHit] = []
        with self._connect() as con:
            for fq in queries:
                rows = con.execute(
                    "SELECT file, section, content, bm25(handbook_fts) AS rank "
                    "FROM handbook_fts WHERE handbook_fts MATCH ? "
                    "ORDER BY rank ASC LIMIT ?",
                    (fq, limit * 2),
                ).fetchall()
                for r in rows:
                    key = (r["file"], r["section"])
                    if key in seen:
                        continue
                    seen.add(key)
                    hits.append(
                        HandbookHit(
                            file=r["file"],
                            section=r["section"],
                            content=r["content"],
                            score=round(float(r["rank"]), 3),
                        )
                    )
                    if len(hits) >= limit:
                        return hits
        return hits


def format_handbook_context(hits: list[HandbookHit]) -> str:
    if not hits:
        return ""
    lines = ["[N.A.D.I.A. OFFLINE HANDBOOK]"]
    for h in hits:
        lines.append(f"## {h.section} ({h.file})\n{h.content}")
    return "\n\n".join(lines)
