"""Zero-bloat SQLite FTS5 learned user memory & deterministic correction rule store."""

from __future__ import annotations

import datetime as dt
import os
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from nadia.memory_learn.schema import (
    MAX_CORE_CARD_CHARS,
    MAX_MEMORIES_PER_PROFILE,
    CorrectionRule,
    EpisodicMemory,
    UserCoreCard,
)

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_STOP_WORDS: frozenset[str] = frozenset(
    {
        "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
        "have", "has", "had", "not", "but", "what", "when", "where", "which", "who",
        "how", "can", "could", "would", "should", "about", "into", "your", "our",
        "their", "does", "did", "show", "find", "tell", "give", "list", "please",
    }
)


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def default_learned_memory_db_path(nadia_home: Path | None = None) -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir and nadia_home is None:
        return Path(state_dir) / "learned_memory.sqlite3"
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    return base / "learned_memory.sqlite3"


def _build_fts_queries(raw_query: str) -> list[str]:
    tokens = [t.lower() for t in _TOKEN_RE.findall(raw_query or "")]
    if not tokens:
        return []
    filtered = [t for t in tokens if len(t) > 1 and t not in _STOP_WORDS]
    terms = list(dict.fromkeys((filtered or tokens)[:8]))
    quoted = [f'"{t}"' for t in terms]
    if len(quoted) == 1:
        return [quoted[0]]
    return [" AND ".join(quoted), " OR ".join(quoted)]


class LearnedMemoryStore:
    """Persistent SQLite FTS5 store for Core Card, episodic memories & correction rules."""

    def __init__(self, db_path: Path | None = None, *, nadia_home: Path | None = None) -> None:
        self.db_path = (
            Path(db_path) if db_path is not None else default_learned_memory_db_path(nadia_home)
        )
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
                CREATE TABLE IF NOT EXISTS core_cards (
                    profile_id TEXT PRIMARY KEY,
                    text TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    profile_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL,
                    text TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 0.85,
                    hits INTEGER NOT NULL DEFAULT 0,
                    ttl_days INTEGER,
                    pinned INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    last_used_at TEXT NOT NULL
                )
                """
            )
            con.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
                    memory_id UNINDEXED,
                    profile_id UNINDEXED,
                    agent_id UNINDEXED,
                    text
                )
                """
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS correction_rules (
                    id TEXT PRIMARY KEY,
                    profile_id TEXT NOT NULL,
                    trigger_phrase TEXT NOT NULL,
                    rule_type TEXT NOT NULL,
                    target TEXT NOT NULL DEFAULT '',
                    replacement TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )

    def get_core_card(self, profile_id: str = "admin") -> UserCoreCard:
        pid = profile_id.strip().lower() or "admin"
        with self._connect() as con:
            row = con.execute(
                "SELECT profile_id, text, updated_at FROM core_cards WHERE profile_id = ?",
                (pid,),
            ).fetchone()
        if not row:
            return UserCoreCard(profile_id=pid, text="", updated_at="")
        return UserCoreCard(
            profile_id=row["profile_id"], text=row["text"], updated_at=row["updated_at"]
        )

    def set_core_card(self, text: str, profile_id: str = "admin") -> UserCoreCard:
        pid = profile_id.strip().lower() or "admin"
        card = UserCoreCard(profile_id=pid, text=text, updated_at=_now_iso())
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO core_cards (profile_id, text, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(profile_id) DO UPDATE SET
                    text = excluded.text,
                    updated_at = excluded.updated_at
                """,
                (card.profile_id, card.text, card.updated_at),
            )
        return card

    def _row_to_memory(self, row: sqlite3.Row) -> EpisodicMemory:
        return EpisodicMemory(
            id=row["id"],
            profile_id=row["profile_id"],
            agent_id=row["agent_id"],
            kind=row["kind"],
            text=row["text"],
            confidence=float(row["confidence"]),
            hits=int(row["hits"]),
            ttl_days=row["ttl_days"],
            pinned=bool(row["pinned"]),
            created_at=row["created_at"],
            last_used_at=row["last_used_at"],
        )

    def add_memory(
        self,
        text: str,
        *,
        kind: str = "preference",
        profile_id: str = "admin",
        agent_id: str = "",
        confidence: float = 0.85,
        ttl_days: int | None = None,
        pinned: bool = False,
    ) -> EpisodicMemory:
        cleaned = " ".join(text.strip().split())
        if not cleaned:
            raise ValueError("Memory text cannot be empty.")
        pid = profile_id.strip().lower() or "admin"
        aid = agent_id.strip().lower()
        k = kind if kind in {"preference", "fact", "procedure"} else "preference"
        now = _now_iso()
        with self._connect() as con:
            existing = con.execute(
                """
                SELECT id FROM memories
                WHERE profile_id = ? AND agent_id = ? AND lower(text) = lower(?)
                """,
                (pid, aid, cleaned),
            ).fetchone()
            if existing:
                con.execute(
                    """
                    UPDATE memories
                    SET last_used_at = ?, confidence = MAX(confidence, ?),
                        pinned = MAX(pinned, ?)
                    WHERE id = ?
                    """,
                    (now, float(confidence), int(pinned), existing["id"]),
                )
                row = con.execute(
                    "SELECT * FROM memories WHERE id = ?", (existing["id"],)
                ).fetchone()
                return self._row_to_memory(row)

            mem_id = f"mem_{uuid.uuid4().hex[:10]}"
            con.execute(
                """
                INSERT INTO memories (
                    id, profile_id, agent_id, kind, text, confidence, hits,
                    ttl_days, pinned, created_at, last_used_at
                ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?)
                """,
                (mem_id, pid, aid, k, cleaned, float(confidence), ttl_days, int(pinned), now, now),
            )
            con.execute(
                "INSERT INTO memories_fts (memory_id, profile_id, agent_id, text) "
                "VALUES (?, ?, ?, ?)",
                (mem_id, pid, aid, cleaned),
            )
        self._enforce_cap(pid)
        return EpisodicMemory(
            id=mem_id,
            profile_id=pid,
            agent_id=aid,
            kind=k,  # type: ignore[arg-type]
            text=cleaned,
            confidence=float(confidence),
            hits=0,
            ttl_days=ttl_days,
            pinned=pinned,
            created_at=now,
            last_used_at=now,
        )

    def _enforce_cap(self, profile_id: str) -> int:
        """Keep at most MAX_MEMORIES_PER_PROFILE active rows per profile (never evict pinned)."""
        with self._connect() as con:
            cnt = int(
                con.execute(
                    "SELECT COUNT(*) FROM memories WHERE profile_id = ?", (profile_id,)
                ).fetchone()[0]
            )
            overflow = cnt - MAX_MEMORIES_PER_PROFILE
            if overflow <= 0:
                return 0
            victims = con.execute(
                """
                SELECT id FROM memories
                WHERE profile_id = ? AND pinned = 0
                ORDER BY hits ASC, last_used_at ASC
                LIMIT ?
                """,
                (profile_id, overflow),
            ).fetchall()
            for v in victims:
                con.execute("DELETE FROM memories WHERE id = ?", (v["id"],))
                con.execute("DELETE FROM memories_fts WHERE memory_id = ?", (v["id"],))
            return len(victims)

    def list_memories(
        self,
        *,
        profile_id: str = "admin",
        agent_id: str | None = None,
        kind: str | None = None,
        limit: int = 100,
    ) -> list[EpisodicMemory]:
        pid = profile_id.strip().lower() or "admin"
        sql = "SELECT * FROM memories WHERE profile_id = ?"
        params: list[Any] = [pid]
        if agent_id is not None:
            sql += " AND (agent_id = '' OR agent_id = ?)"
            params.append(agent_id.strip().lower())
        if kind:
            sql += " AND kind = ?"
            params.append(kind)
        sql += " ORDER BY pinned DESC, last_used_at DESC LIMIT ?"
        params.append(max(1, min(limit, MAX_MEMORIES_PER_PROFILE)))
        with self._connect() as con:
            rows = con.execute(sql, params).fetchall()
        return [self._row_to_memory(r) for r in rows]

    def search_memories(
        self,
        query: str,
        *,
        profile_id: str = "admin",
        agent_id: str = "",
        limit: int = 3,
    ) -> list[EpisodicMemory]:
        """Return top relevant episodic memories scoped to profile & agent."""
        pid = profile_id.strip().lower() or "admin"
        aid = agent_id.strip().lower()
        fts_queries = _build_fts_queries(query)
        if not fts_queries:
            return []
        found_ids: list[str] = []
        with self._connect() as con:
            for fq in fts_queries:
                rows = con.execute(
                    """
                    SELECT memory_id, bm25(memories_fts) AS rank
                    FROM memories_fts
                    WHERE memories_fts MATCH ? AND profile_id = ?
                      AND (agent_id = '' OR agent_id = ?)
                    ORDER BY rank ASC
                    LIMIT ?
                    """,
                    (fq, pid, aid, limit * 2),
                ).fetchall()
                for r in rows:
                    mid = r["memory_id"]
                    if mid not in found_ids:
                        found_ids.append(mid)
                if len(found_ids) >= limit:
                    break
            if not found_ids:
                return []
            placeholders = ",".join("?" for _ in found_ids[:limit])
            mem_rows = con.execute(
                f"SELECT * FROM memories WHERE id IN ({placeholders})",
                found_ids[:limit],
            ).fetchall()
            now = _now_iso()
            for mr in mem_rows:
                con.execute(
                    "UPDATE memories SET hits = hits + 1, last_used_at = ? WHERE id = ?",
                    (now, mr["id"]),
                )
        by_id = {r["id"]: self._row_to_memory(r) for r in mem_rows}
        return [by_id[mid] for mid in found_ids[:limit] if mid in by_id]

    def update_memory(
        self,
        memory_id: str,
        *,
        text: str | None = None,
        pinned: bool | None = None,
        kind: str | None = None,
    ) -> EpisodicMemory | None:
        with self._connect() as con:
            row = con.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
            if not row:
                return None
            new_text = " ".join(text.strip().split()) if text is not None else row["text"]
            new_pinned = int(pinned) if pinned is not None else int(row["pinned"])
            new_kind = kind if kind in {"preference", "fact", "procedure"} else row["kind"]
            now = _now_iso()
            con.execute(
                "UPDATE memories SET text = ?, pinned = ?, kind = ?, last_used_at = ? "
                "WHERE id = ?",
                (new_text, new_pinned, new_kind, now, memory_id),
            )
            con.execute(
                "UPDATE memories_fts SET text = ? WHERE memory_id = ?",
                (new_text, memory_id),
            )
            updated = con.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        return self._row_to_memory(updated) if updated else None

    def delete_memory(self, memory_id: str) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            con.execute("DELETE FROM memories_fts WHERE memory_id = ?", (memory_id,))
            return cur.rowcount > 0

    def add_correction_rule(
        self,
        trigger_phrase: str,
        replacement: str,
        *,
        rule_type: str = "entity_alias",
        target: str = "",
        profile_id: str = "admin",
    ) -> CorrectionRule:
        trig = trigger_phrase.strip()
        rep = replacement.strip()
        if not trig or not rep:
            raise ValueError("trigger_phrase and replacement are required.")
        pid = profile_id.strip().lower() or "admin"
        rtype = (
            rule_type
            if rule_type in {"entity_alias", "tool_default", "style_rule"}
            else "entity_alias"
        )
        rid = f"rule_{uuid.uuid4().hex[:8]}"
        now = _now_iso()
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO correction_rules
                    (id, profile_id, trigger_phrase, rule_type, target, replacement, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (rid, pid, trig, rtype, target.strip(), rep, now),
            )
        return CorrectionRule(
            id=rid,
            profile_id=pid,
            trigger_phrase=trig,
            rule_type=rtype,  # type: ignore[arg-type]
            target=target.strip(),
            replacement=rep,
            created_at=now,
        )

    def list_correction_rules(self, profile_id: str = "admin") -> list[CorrectionRule]:
        pid = profile_id.strip().lower() or "admin"
        with self._connect() as con:
            rows = con.execute(
                "SELECT * FROM correction_rules WHERE profile_id = ? ORDER BY created_at DESC",
                (pid,),
            ).fetchall()
        return [
            CorrectionRule(
                id=r["id"],
                profile_id=r["profile_id"],
                trigger_phrase=r["trigger_phrase"],
                rule_type=r["rule_type"],
                target=r["target"],
                replacement=r["replacement"],
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def delete_correction_rule(self, rule_id: str) -> bool:
        with self._connect() as con:
            cur = con.execute("DELETE FROM correction_rules WHERE id = ?", (rule_id,))
            return cur.rowcount > 0

    def apply_correction_rules(
        self, query: str, *, profile_id: str = "admin"
    ) -> tuple[str, list[str]]:
        """Apply deterministic <1 ms alias rewrites & collect matching style/default hints."""
        if not query:
            return query, []
        rules = self.list_correction_rules(profile_id)
        if not rules:
            return query, []
        updated = query
        hints: list[str] = []
        q_low = query.lower()
        for r in rules:
            trig_low = r.trigger_phrase.lower()
            if trig_low not in q_low:
                continue
            if r.rule_type == "entity_alias":
                pat = re.compile(re.escape(r.trigger_phrase), flags=re.I)
                updated = pat.sub(r.replacement, updated)
            elif r.rule_type == "tool_default":
                hints.append(f"User default for '{r.trigger_phrase}': {r.replacement}")
            elif r.rule_type == "style_rule":
                hints.append(f"User preference: {r.replacement}")
        return updated, hints

    def prune_expired(self) -> int:
        """Delete unpinned memories past their ttl_days."""
        now_dt = dt.datetime.now(dt.timezone.utc)
        removed = 0
        with self._connect() as con:
            rows = con.execute(
                "SELECT id, created_at, ttl_days FROM memories "
                "WHERE pinned = 0 AND ttl_days IS NOT NULL"
            ).fetchall()
            for r in rows:
                try:
                    created = dt.datetime.fromisoformat(r["created_at"])
                    if created.tzinfo is None:
                        created = created.replace(tzinfo=dt.timezone.utc)
                    age_days = (now_dt - created).total_seconds() / 86400.0
                    if age_days >= float(r["ttl_days"]):
                        con.execute("DELETE FROM memories WHERE id = ?", (r["id"],))
                        con.execute("DELETE FROM memories_fts WHERE memory_id = ?", (r["id"],))
                        removed += 1
                except ValueError:
                    continue
        return removed

    def stats(self, profile_id: str = "admin") -> dict[str, Any]:
        pid = profile_id.strip().lower() or "admin"
        with self._connect() as con:
            mem_cnt = int(
                con.execute(
                    "SELECT COUNT(*) FROM memories WHERE profile_id = ?", (pid,)
                ).fetchone()[0]
            )
            rule_cnt = int(
                con.execute(
                    "SELECT COUNT(*) FROM correction_rules WHERE profile_id = ?", (pid,)
                ).fetchone()[0]
            )
            core = self.get_core_card(pid)
        size_kb = (
            round(self.db_path.stat().st_size / 1024.0, 1) if self.db_path.exists() else 0.0
        )
        return {
            "profile_id": pid,
            "core_card_chars": len(core.text),
            "core_card_max_chars": MAX_CORE_CARD_CHARS,
            "memories_count": mem_cnt,
            "memories_cap": MAX_MEMORIES_PER_PROFILE,
            "correction_rules_count": rule_cnt,
            "db_size_kb": size_kb,
            "resident_ram_mb": 0.0,
        }


def format_learned_memory_context(
    memories: list[EpisodicMemory],
    rule_hints: list[str] | None = None,
) -> str:
    """Format retrieved episodic memories & rule hints for injection before the user turn."""
    lines: list[str] = []
    if memories:
        lines.append("[RELEVANT USER MEMORY]")
        for m in memories:
            lines.append(f"- ({m.kind}) {m.text}")
    if rule_hints:
        lines.append("[USER PREFERENCES / DEFAULTS]")
        for h in rule_hints:
            lines.append(f"- {h}")
    return "\n".join(lines)
