"""Opt-in learning detection, local feedback capture, tool promotion & idle consolidation."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

from nadia.memory_learn.schema import MemorySuggestion
from nadia.memory_learn.store import LearnedMemoryStore
from nadia.ui.mascots import UiPreferences

_REMEMBER_RE = re.compile(
    r"(?:please\s+)?remember\s+(?:that\s+)?(.{2,200})$", flags=re.I
)
_TRAILING_REMEMBER_RE = re.compile(
    r"(?:^|[,;.\s-]+)(?:please\s+)?remember(?:\s+(?:this|that|it|these|those|this one|that one))?$",
    flags=re.I,
)
_ANAPHORIC_TOKENS = frozenset(
    {"this", "that", "it", "these", "those", "above", "this one", "that one"}
)
_PREFER_RE = re.compile(
    r"\bi\s+(?:always\s+)?prefer\s+(.{4,160})$", flags=re.I
)
_ALIAS_RE = re.compile(
    r"(?:no,?\s*)?['\"]?([a-z0-9 ]{2,40})['\"]?\s+means\s+['\"]?([a-z0-9_.\-:/ ]{2,80})['\"]?$",
    flags=re.I,
)


def _state_base(nadia_home: Path | None = None) -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir and nadia_home is None:
        return Path(state_dir)
    return (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )


def detect_learning_candidate(user_text: str) -> MemorySuggestion | None:
    """Detect explicit preference, remember-this, or alias correction requests (zero LLM)."""
    text = (user_text or "").strip().rstrip(".")
    if not text or len(text) > 260:
        return None
    m_alias = _ALIAS_RE.match(text)
    if m_alias:
        trig = m_alias.group(1).strip()
        rep = m_alias.group(2).strip()
        return MemorySuggestion(
            kind="fact",
            text=f"'{trig}' means '{rep}'",
            reason="Detected entity alias correction",
            trigger_phrase=trig,
            rule_type="entity_alias",
            replacement=rep,
        )
    m_trail = _TRAILING_REMEMBER_RE.search(text)
    if m_trail:
        before = text[: m_trail.start()].strip(" ,;:-.")
        if before:
            m_pref_before = _PREFER_RE.search(before)
            if m_pref_before:
                pref = f"Prefers {m_pref_before.group(1).strip()}"
                return MemorySuggestion(
                    kind="preference",
                    text=pref,
                    reason="You asked Mochi to remember this",
                )
            if len(before) >= 4 and before.lower() not in _ANAPHORIC_TOKENS:
                return MemorySuggestion(
                    kind="fact",
                    text=before,
                    reason="You asked Mochi to remember this",
                )
    m_rem = _REMEMBER_RE.search(text)
    if m_rem:
        fact = m_rem.group(1).strip(" ,;:-.")
        if fact.lower() in _ANAPHORIC_TOKENS:
            before = text[: m_rem.start()].strip(" ,;:-.")
            if len(before) < 4 or before.lower() in _ANAPHORIC_TOKENS:
                return None
            m_pref_before = _PREFER_RE.search(before)
            if m_pref_before:
                return MemorySuggestion(
                    kind="preference",
                    text=f"Prefers {m_pref_before.group(1).strip()}",
                    reason="You asked Mochi to remember this",
                )
            fact = before
        if len(fact) < 4:
            return None
        return MemorySuggestion(
            kind="fact",
            text=fact,
            reason="You asked Mochi to remember this",
        )
    m_pref = _PREFER_RE.search(text)
    if m_pref:
        pref = f"Prefers {m_pref.group(1).strip()}"
        return MemorySuggestion(
            kind="preference",
            text=pref,
            reason="Detected personal preference",
        )
    return None


def record_local_feedback(
    rating: str,
    *,
    prompt_tag: str = "",
    model_id: str = "",
    note: str = "",
    enabled: bool = False,
    nadia_home: Path | None = None,
) -> dict[str, Any]:
    """Append local-only thumbs-up/down feedback ONLY when explicitly opted in."""
    if not enabled:
        return {"recorded": False, "reason": "capture_local_feedback is disabled (opt-in only)."}
    clean_rating = rating.strip().lower()
    if clean_rating not in {"up", "down"}:
        raise ValueError("rating must be 'up' or 'down'.")
    path = _state_base(nadia_home) / "local_feedback.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "rating": clean_rating,
        "model_id": model_id.strip()[:80],
        "prompt_tag": prompt_tag.strip()[:80],
        "note": note.strip()[:240],
    }
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"recorded": True, "path": str(path), "entry": entry}


def get_promoted_hot_tools(
    *,
    enabled: bool = False,
    limit: int = 2,
    core_hot: frozenset[str] = frozenset(
        {"web_search", "get_weather", "calculate", "get_current_datetime"}
    ),
    nadia_home: Path | None = None,
) -> list[str]:
    """Return top locally-used COLD tools ONLY when adaptive_tool_promotion is opted in."""
    if not enabled or limit <= 0:
        return []
    audit_path = _state_base(nadia_home) / "tool_audit.jsonl"
    if not audit_path.is_file():
        return []
    counts: Counter[str] = Counter()
    try:
        for line in audit_path.read_text(encoding="utf-8", errors="replace").splitlines()[-500:]:
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            tname = str(obj.get("tool") or "").strip()
            if tname and tname not in core_hot and obj.get("ok", True):
                counts[tname] += 1
    except OSError:
        return []
    return [name for name, cnt in counts.most_common(limit) if cnt >= 2]


def run_idle_consolidation(
    store: LearnedMemoryStore,
    prefs: UiPreferences,
    *,
    thermal_ceiling_c: float = 75.0,
) -> dict[str, Any]:
    """Prune expired memories only when opted in AND on AC power with cool thermals."""
    if not prefs.allow_idle_consolidation:
        return {
            "ran": False,
            "reason": "allow_idle_consolidation is disabled (opt-in only).",
            "pruned": 0,
        }
    try:
        from nadia_profiler import read_power_thermal

        snap = read_power_thermal()
        if snap.on_ac_power is False:
            return {"ran": False, "reason": "Skipped on battery power.", "pruned": 0}
        if snap.cpu_temp_c is not None and snap.cpu_temp_c >= thermal_ceiling_c:
            return {
                "ran": False,
                "reason": f"Skipped due to temperature ({snap.cpu_temp_c:.1f} C).",
                "pruned": 0,
            }
    except Exception:
        pass
    pruned = store.prune_expired()
    return {"ran": True, "pruned": pruned, "stats": store.stats()}
