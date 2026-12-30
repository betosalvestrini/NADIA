"""Phase 16B Hot/Cold online knowledge cache (in-memory LRU + SQLite FTS5, offline resilient)."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

MAX_HOT_ITEMS = 32
MAX_COLD_BYTES = 20 * 1024 * 1024  # 20 MiB cap

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")
_VOLATILE_RE = re.compile(
    r"\b(?:weather|forecast|rain|temperature|today|tonight|now|live|score|scores|"
    r"stock|stocks|price|prices|news|breaking|exchange rate|traffic|current time)\b",
    flags=re.I,
)
_SEMI_FRESH_RE = re.compile(
    r"\b(?:latest|release|released|version|changelog|update|pricing|benchmark|2025|2026|new)\b",
    flags=re.I,
)


class CachedSearchBundle(BaseModel):
    """Cached web lookup bundle returned from Hot LRU or Cold SQLite FTS5."""

    entry_id: str
    query: str
    freshness: str
    ttl_s: int
    fetched_at: str
    tier: str  # "hot" | "cold" | "cold_offline"
    stale: bool = False
    results: list[dict[str, Any]] = Field(default_factory=list)


def default_web_cache_db_path(nadia_home: Path | None = None) -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir and nadia_home is None:
        return Path(state_dir) / "web_knowledge.sqlite3"
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    return base / "web_knowledge.sqlite3"


def normalize_cache_query(query: str) -> str:
    tokens = [t.lower() for t in _TOKEN_RE.findall(query or "")]
    return " ".join(tokens).strip()


def classify_freshness(query: str) -> tuple[str, int]:
    """Classify query freshness into (label, ttl_seconds)."""
    if _VOLATILE_RE.search(query or ""):
        return "volatile", 900  # 15 min
    if _SEMI_FRESH_RE.search(query or ""):
        return "semi_fresh", 604800  # 7 days
    return "evergreen", 7776000  # 90 days


class WebKnowledgeCache:
    """Two-tier Hot (32-item RAM LRU) + Cold (SQLite FTS5 20 MiB cap) web lookup cache."""

    def __init__(
        self,
        db_path: Path | None = None,
        *,
        nadia_home: Path | None = None,
        max_hot_items: int = MAX_HOT_ITEMS,
    ) -> None:
        self.db_path = (
            Path(db_path) if db_path is not None else default_web_cache_db_path(nadia_home)
        )
        self.max_hot_items = max(4, max_hot_items)
        self._hot: OrderedDict[str, tuple[float, CachedSearchBundle]] = OrderedDict()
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
                CREATE TABLE IF NOT EXISTS web_cache (
                    entry_id TEXT PRIMARY KEY,
                    norm_query TEXT NOT NULL UNIQUE,
                    query TEXT NOT NULL,
                    freshness TEXT NOT NULL,
                    ttl_s INTEGER NOT NULL,
                    fetched_epoch REAL NOT NULL,
                    fetched_at TEXT NOT NULL,
                    last_hit_epoch REAL NOT NULL,
                    results_json TEXT NOT NULL,
                    snippet_text TEXT NOT NULL
                )
                """
            )
            con.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS web_cache_fts USING fts5(
                    entry_id UNINDEXED,
                    norm_query,
                    snippet_text
                )
                """
            )

    def _make_id(self, norm_q: str) -> str:
        return "wc_" + hashlib.sha256(norm_q.encode("utf-8")).hexdigest()[:12]

    def _hot_put(self, norm_q: str, bundle: CachedSearchBundle, epoch: float) -> None:
        self._hot[norm_q] = (epoch, bundle)
        self._hot.move_to_end(norm_q)
        while len(self._hot) > self.max_hot_items:
            self._hot.popitem(last=False)

    def lookup(
        self,
        query: str,
        *,
        allow_stale_offline: bool = False,
        now_epoch: float | None = None,
    ) -> CachedSearchBundle | None:
        """Look up query in Hot LRU -> Cold exact -> Cold FTS5."""
        norm_q = normalize_cache_query(query)
        if not norm_q:
            return None
        now = time.time() if now_epoch is None else now_epoch

        # 1. HOT in-memory LRU
        hot_item = self._hot.get(norm_q)
        if hot_item is not None:
            fetched_ep, bundle = hot_item
            age = now - fetched_ep
            if age < bundle.ttl_s:
                self._hot.move_to_end(norm_q)
                return bundle.model_copy(update={"tier": "hot", "stale": False})
            if allow_stale_offline:
                return bundle.model_copy(update={"tier": "cold_offline", "stale": True})
            self._hot.pop(norm_q, None)

        # 2. COLD SQLite exact match
        with self._connect() as con:
            row = con.execute(
                "SELECT * FROM web_cache WHERE norm_query = ?", (norm_q,)
            ).fetchone()
            if row is not None:
                age = now - float(row["fetched_epoch"])
                is_stale = age >= int(row["ttl_s"])
                if not is_stale or allow_stale_offline:
                    con.execute(
                        "UPDATE web_cache SET last_hit_epoch = ? WHERE entry_id = ?",
                        (now, row["entry_id"]),
                    )
                    bundle = CachedSearchBundle(
                        entry_id=row["entry_id"],
                        query=row["query"],
                        freshness=row["freshness"],
                        ttl_s=int(row["ttl_s"]),
                        fetched_at=row["fetched_at"],
                        tier="cold_offline" if is_stale else "cold",
                        stale=is_stale,
                        results=json.loads(row["results_json"]),
                    )
                    if not is_stale:
                        self._hot_put(norm_q, bundle, float(row["fetched_epoch"]))
                    return bundle

            # 3. COLD FTS5 fuzzy match only for offline fallback
            if allow_stale_offline:
                toks = norm_q.split()[:6]
                if toks:
                    fq = " AND ".join(f'"{t}"' for t in toks)
                    fts_row = con.execute(
                        "SELECT entry_id FROM web_cache_fts "
                        "WHERE web_cache_fts MATCH ? ORDER BY bm25(web_cache_fts) ASC LIMIT 1",
                        (fq,),
                    ).fetchone()
                    if fts_row:
                        r2 = con.execute(
                            "SELECT * FROM web_cache WHERE entry_id = ?",
                            (fts_row["entry_id"],),
                        ).fetchone()
                        if r2:
                            return CachedSearchBundle(
                                entry_id=r2["entry_id"],
                                query=r2["query"],
                                freshness=r2["freshness"],
                                ttl_s=int(r2["ttl_s"]),
                                fetched_at=r2["fetched_at"],
                                tier="cold_offline",
                                stale=True,
                                results=json.loads(r2["results_json"]),
                            )
        return None

    def store(
        self,
        query: str,
        results: list[dict[str, Any]],
        *,
        now_epoch: float | None = None,
    ) -> CachedSearchBundle | None:
        """Persist fresh search results into both Hot LRU and Cold SQLite FTS5."""
        norm_q = normalize_cache_query(query)
        if not norm_q or not results:
            return None
        now = time.time() if now_epoch is None else now_epoch
        freshness, ttl_s = classify_freshness(query)
        eid = self._make_id(norm_q)
        fetched_at = dt.datetime.fromtimestamp(now, tz=dt.timezone.utc).isoformat(
            timespec="seconds"
        )
        snippet_text = " ".join(
            f"{r.get('title', '')} {r.get('snippet', '')}" for r in results[:6]
        )[:4000]
        res_json = json.dumps(results, ensure_ascii=False)
        with self._connect() as con:
            con.execute(
                """
                INSERT INTO web_cache (
                    entry_id, norm_query, query, freshness, ttl_s,
                    fetched_epoch, fetched_at, last_hit_epoch, results_json, snippet_text
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(norm_query) DO UPDATE SET
                    query = excluded.query,
                    freshness = excluded.freshness,
                    ttl_s = excluded.ttl_s,
                    fetched_epoch = excluded.fetched_epoch,
                    fetched_at = excluded.fetched_at,
                    last_hit_epoch = excluded.last_hit_epoch,
                    results_json = excluded.results_json,
                    snippet_text = excluded.snippet_text
                """,
                (eid, norm_q, query.strip(), freshness, ttl_s, now, fetched_at, now, res_json,
                 snippet_text),
            )
            con.execute("DELETE FROM web_cache_fts WHERE entry_id = ?", (eid,))
            con.execute(
                "INSERT INTO web_cache_fts (entry_id, norm_query, snippet_text) VALUES (?, ?, ?)",
                (eid, norm_q, snippet_text),
            )
        self._enforce_size_cap()
        bundle = CachedSearchBundle(
            entry_id=eid,
            query=query.strip(),
            freshness=freshness,
            ttl_s=ttl_s,
            fetched_at=fetched_at,
            tier="hot",
            stale=False,
            results=results,
        )
        self._hot_put(norm_q, bundle, now)
        return bundle

    def _enforce_size_cap(self) -> None:
        if not self.db_path.exists() or self.db_path.stat().st_size <= MAX_COLD_BYTES:
            return
        with self._connect() as con:
            victims = con.execute(
                "SELECT entry_id FROM web_cache ORDER BY last_hit_epoch ASC LIMIT 25"
            ).fetchall()
            for v in victims:
                con.execute("DELETE FROM web_cache WHERE entry_id = ?", (v["entry_id"],))
                con.execute("DELETE FROM web_cache_fts WHERE entry_id = ?", (v["entry_id"],))

    def list_entries(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as con:
            rows = con.execute(
                "SELECT entry_id, query, freshness, ttl_s, fetched_at FROM web_cache "
                "ORDER BY last_hit_epoch DESC LIMIT ?",
                (max(1, min(limit, 200)),),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_entry(self, entry_id: str) -> bool:
        self._hot = OrderedDict(
            (k, v) for k, v in self._hot.items() if v[1].entry_id != entry_id
        )
        with self._connect() as con:
            cur = con.execute("DELETE FROM web_cache WHERE entry_id = ?", (entry_id,))
            con.execute("DELETE FROM web_cache_fts WHERE entry_id = ?", (entry_id,))
            return cur.rowcount > 0

    def clear(self) -> int:
        self._hot.clear()
        with self._connect() as con:
            cnt = int(con.execute("SELECT COUNT(*) FROM web_cache").fetchone()[0])
            con.execute("DELETE FROM web_cache")
            con.execute("DELETE FROM web_cache_fts")
            return cnt

    def stats(self) -> dict[str, Any]:
        with self._connect() as con:
            cnt = int(con.execute("SELECT COUNT(*) FROM web_cache").fetchone()[0])
        size_kb = (
            round(self.db_path.stat().st_size / 1024.0, 1) if self.db_path.exists() else 0.0
        )
        return {
            "hot_entries": len(self._hot),
            "cold_entries": cnt,
            "db_size_kb": size_kb,
            "max_mb": round(MAX_COLD_BYTES / (1024 * 1024), 1),
            "resident_idle_mb": 0.0,
        }


_DEFAULT_CACHE_BY_PATH: dict[str, WebKnowledgeCache] = {}


def get_web_knowledge_cache() -> WebKnowledgeCache:
    path = str(default_web_cache_db_path())
    cached = _DEFAULT_CACHE_BY_PATH.get(path)
    if cached is None:
        cached = WebKnowledgeCache(Path(path))
        _DEFAULT_CACHE_BY_PATH[path] = cached
    return cached
