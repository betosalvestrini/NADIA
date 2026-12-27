"""Guardrailed tool registry, execution loop, and JSONL audit log."""

from __future__ import annotations

import datetime as dt
import json
import time
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from nadia.tools.assistant_tools import (
    ToolExecutionResult,
    add_note,
    add_reminder,
    calculate,
    complete_reminder,
    convert_currency,
    days_until,
    define_word,
    delete_note,
    get_current_datetime,
    get_device_status,
    get_news_headlines,
    get_weather,
    list_notes,
    list_reminders,
    list_timers,
    set_timer,
)
from nadia.tools.sandbox_tools import (
    ToolPolicy,
    ToolRiskTier,
    _format_size,
    _is_sensitive_path,
    fetch_webpage,
    list_files,
    open_url,
    read_text_file,
    validate_public_url,
    validate_safe_path,
)
from nadia.tools.web_search import format_search_context, search_web_live

__all__ = [
    "TOOL_REGISTRY",
    "ToolPolicy",
    "ToolRiskTier",
    "ToolSpec",
    "_format_size",
    "_is_sensitive_path",
    "execute_guarded_tool",
    "fetch_webpage",
    "list_files",
    "list_registry_specs",
    "open_url",
    "read_audit_log",
    "read_text_file",
    "validate_public_url",
    "validate_safe_path",
]

def _write_audit_entry(
    policy: ToolPolicy,
    *,
    tool: str,
    tier: str,
    allowed: bool,
    ok: bool,
    reason: str,
    elapsed_ms: float,
) -> None:
    try:
        path = policy.resolved_audit_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "tool": tool,
            "tier": tier,
            "allowed": allowed,
            "ok": ok,
            "reason": reason[:200],
            "elapsed_ms": round(elapsed_ms, 1),
        }
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record) + "\n")
    except OSError:
        pass


def read_audit_log(limit: int = 20, policy: ToolPolicy | None = None) -> list[dict[str, Any]]:
    """Read the most recent guarded tool audit entries from tool_audit.jsonl."""
    pol = policy if policy is not None else ToolPolicy()
    path = pol.resolved_audit_path()
    if not path.is_file():
        return []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    out: list[dict[str, Any]] = []
    for ln in lines[-max(1, min(limit, 100)) :]:
        try:
            obj = json.loads(ln)
            if isinstance(obj, dict):
                out.append(obj)
        except json.JSONDecodeError:
            continue
    return out


class ToolSpec(BaseModel):
    """Registry specification for one guarded tool."""

    name: str
    risk_tier: ToolRiskTier
    signature: str
    description: str


def _wrap_web_search(query: str, max_results: int = 4) -> ToolExecutionResult:
    hits = search_web_live(query, max_results=max(1, min(int(max_results), 6)))
    summary = format_search_context(query, hits, voice_mode=False)
    return ToolExecutionResult(
        tool="web_search",
        ok=bool(hits),
        summary=summary,
        data={"query": query, "count": len(hits), "sources": [h.model_dump() for h in hits]},
    )


def _build_registry() -> dict[str, tuple[ToolSpec, Callable[..., ToolExecutionResult]]]:
    entries: list[tuple[ToolSpec, Callable[..., ToolExecutionResult]]] = [
        (
            ToolSpec(
                name="web_search",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature='web_search(query: str)',
                description="Search the live web for facts, news, people, or movies.",
            ),
            _wrap_web_search,
        ),
        (
            ToolSpec(
                name="fetch_webpage",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature='fetch_webpage(url: str)',
                description="Read clean text from a public HTTP(S) URL (SSRF-guarded).",
            ),
            fetch_webpage,
        ),
        (
            ToolSpec(
                name="get_weather",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature='get_weather(location: str)',
                description="Live weather, rain probability, umbrella advice & tomorrow forecast.",
            ),
            get_weather,
        ),
        (
            ToolSpec(
                name="get_current_datetime",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature='get_current_datetime(location: str = "")',
                description="Current local date/time or time in a city.",
            ),
            lambda location="": get_current_datetime(location or None),
        ),
        (
            ToolSpec(
                name="days_until",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature='days_until(target: str)',
                description="Offline calendar math (tomorrow, New Year, Christmas, YYYY-MM-DD).",
            ),
            days_until,
        ),
        (
            ToolSpec(
                name="calculate",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature='calculate(expression: str)',
                description="Safe math, percentages, and unit conversions.",
            ),
            calculate,
        ),
        (
            ToolSpec(
                name="convert_currency",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature='convert_currency(amount: float, from_currency: str, to_currency: str)',
                description="Live currency exchange rate conversion.",
            ),
            lambda amount, from_currency="USD", to_currency="EUR": convert_currency(
                float(amount), str(from_currency), str(to_currency)
            ),
        ),
        (
            ToolSpec(
                name="define_word",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature='define_word(word: str)',
                description="Concise English dictionary definition.",
            ),
            define_word,
        ),
        (
            ToolSpec(
                name="get_news_headlines",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature='get_news_headlines(topic: str = "")',
                description="Top live news headlines from Google News RSS.",
            ),
            lambda topic="": get_news_headlines(topic=topic or None),
        ),
        (
            ToolSpec(
                name="list_files",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature='list_files(folder: str = "Downloads", pattern: str = "*")',
                description="List non-sensitive files in Desktop, Documents, or Downloads.",
            ),
            list_files,
        ),
        (
            ToolSpec(
                name="read_text_file",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature='read_text_file(path: str)',
                description="Read a safe text file inside Desktop, Documents, or Downloads.",
            ),
            read_text_file,
        ),
        (
            ToolSpec(
                name="get_device_status",
                risk_tier=ToolRiskTier.READ_ONLY,
                signature="get_device_status()",
                description="Battery level, free RAM, and free disk space.",
            ),
            get_device_status,
        ),
        (
            ToolSpec(
                name="add_note",
                risk_tier=ToolRiskTier.LOCAL_STATE,
                signature='add_note(text: str)',
                description="Save a persistent local note.",
            ),
            add_note,
        ),
        (
            ToolSpec(
                name="list_notes",
                risk_tier=ToolRiskTier.LOCAL_STATE,
                signature="list_notes()",
                description="List saved local notes.",
            ),
            list_notes,
        ),
        (
            ToolSpec(
                name="delete_note",
                risk_tier=ToolRiskTier.LOCAL_STATE,
                signature="delete_note(note_id: int)",
                description="Delete a saved local note by ID.",
            ),
            lambda note_id: delete_note(int(note_id)),
        ),
        (
            ToolSpec(
                name="add_reminder",
                risk_tier=ToolRiskTier.LOCAL_STATE,
                signature='add_reminder(text: str, when: str = "")',
                description="Save a persistent local reminder.",
            ),
            add_reminder,
        ),
        (
            ToolSpec(
                name="list_reminders",
                risk_tier=ToolRiskTier.LOCAL_STATE,
                signature="list_reminders()",
                description="List active local reminders.",
            ),
            list_reminders,
        ),
        (
            ToolSpec(
                name="complete_reminder",
                risk_tier=ToolRiskTier.LOCAL_STATE,
                signature="complete_reminder(reminder_id: int)",
                description="Mark a local reminder complete by ID.",
            ),
            lambda reminder_id: complete_reminder(int(reminder_id)),
        ),
        (
            ToolSpec(
                name="set_timer",
                risk_tier=ToolRiskTier.LOCAL_STATE,
                signature='set_timer(duration_seconds: float, label: str = "")',
                description="Set a local countdown timer.",
            ),
            lambda duration_seconds, label="": set_timer(float(duration_seconds), label=label),
        ),
        (
            ToolSpec(
                name="list_timers",
                risk_tier=ToolRiskTier.LOCAL_STATE,
                signature="list_timers()",
                description="List active countdown timers.",
            ),
            list_timers,
        ),
        (
            ToolSpec(
                name="open_url",
                risk_tier=ToolRiskTier.SIDE_EFFECT,
                signature='open_url(url: str)',
                description="Open a public URL in the browser (requires --allow-side-effects).",
            ),
            open_url,
        ),
    ]
    return {spec.name: (spec, fn) for spec, fn in entries}


TOOL_REGISTRY = _build_registry()


def list_registry_specs(policy: ToolPolicy | None = None) -> list[ToolSpec]:
    """Return specs visible under the active policy."""
    pol = policy if policy is not None else ToolPolicy()
    out: list[ToolSpec] = []
    for spec, _ in TOOL_REGISTRY.values():
        if spec.risk_tier == ToolRiskTier.SIDE_EFFECT and not pol.allow_side_effects:
            continue
        out.append(spec)
    return out


def execute_guarded_tool(
    name: str,
    args: dict[str, Any] | None = None,
    policy: ToolPolicy | None = None,
) -> ToolExecutionResult:
    """Execute an allowlisted tool under path/SSRF/tier guardrails with JSONL audit logging."""
    pol = policy if policy is not None else ToolPolicy()
    t0 = time.perf_counter()
    clean_name = name.strip()
    call_args = dict(args or {})

    if clean_name not in TOOL_REGISTRY:
        elapsed = (time.perf_counter() - t0) * 1000
        reason = f"Tool '{clean_name}' is not in the allowlist."
        _write_audit_entry(
            pol,
            tool=clean_name,
            tier="unknown",
            allowed=False,
            ok=False,
            reason=reason,
            elapsed_ms=elapsed,
        )
        return ToolExecutionResult(tool=clean_name, ok=False, summary=f"[BLOCKED] {reason}")

    spec, fn = TOOL_REGISTRY[clean_name]
    if spec.risk_tier == ToolRiskTier.SIDE_EFFECT and not pol.allow_side_effects:
        elapsed = (time.perf_counter() - t0) * 1000
        reason = f"Side-effect tool '{clean_name}' blocked (allow_side_effects=False)."
        _write_audit_entry(
            pol,
            tool=clean_name,
            tier=spec.risk_tier.value,
            allowed=False,
            ok=False,
            reason=reason,
            elapsed_ms=elapsed,
        )
        return ToolExecutionResult(tool=clean_name, ok=False, summary=f"[BLOCKED] {reason}")

    # Inject policy only for tools that accept it.
    if clean_name in {"list_files", "read_text_file", "fetch_webpage", "open_url"}:
        call_args["policy"] = pol

    try:
        res = fn(**call_args)
    except PermissionError as exc:
        elapsed = (time.perf_counter() - t0) * 1000
        reason = str(exc)
        _write_audit_entry(
            pol,
            tool=clean_name,
            tier=spec.risk_tier.value,
            allowed=False,
            ok=False,
            reason=reason,
            elapsed_ms=elapsed,
        )
        return ToolExecutionResult(
            tool=clean_name, ok=False, summary=f"[BLOCKED] {reason}", data={"blocked": True}
        )
    except Exception as exc:
        elapsed = (time.perf_counter() - t0) * 1000
        reason = f"Tool error: {exc}"
        _write_audit_entry(
            pol,
            tool=clean_name,
            tier=spec.risk_tier.value,
            allowed=True,
            ok=False,
            reason=reason,
            elapsed_ms=elapsed,
        )
        return ToolExecutionResult(tool=clean_name, ok=False, summary=reason)

    elapsed = (time.perf_counter() - t0) * 1000
    summary = res.summary
    if len(summary) > pol.max_output_chars:
        summary = summary[: pol.max_output_chars].rstrip() + " ... [truncated]"
        res = res.model_copy(update={"summary": summary})

    _write_audit_entry(
        pol,
        tool=clean_name,
        tier=spec.risk_tier.value,
        allowed=True,
        ok=res.ok,
        reason="ok" if res.ok else summary[:120],
        elapsed_ms=elapsed,
    )
    return res
