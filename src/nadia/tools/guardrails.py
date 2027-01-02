"""Guardrailed tool registry (Hot/Cold lazy lifecycle), execution & JSONL audit log."""

from __future__ import annotations

import datetime as dt
import json
import time
from typing import Any

from pydantic import BaseModel

from nadia.tools.lifecycle import (
    ToolLifecycleManager,
    ToolResidency,
    ToolTemperature,
)
from nadia.tools.personal_tools import ToolExecutionResult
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

DEFAULT_TOOL_MANAGER = ToolLifecycleManager()

__all__ = [
    "DEFAULT_TOOL_MANAGER",
    "TOOL_REGISTRY",
    "ToolLifecycleManager",
    "ToolPolicy",
    "ToolResidency",
    "ToolRiskTier",
    "ToolSpec",
    "ToolTemperature",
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


class ToolSpec(BaseModel):
    """Registry specification for one guarded tool."""

    name: str
    risk_tier: ToolRiskTier
    signature: str
    description: str
    temperature: ToolTemperature = ToolTemperature.COLD
    residency: ToolResidency = ToolResidency.IN_PROCESS


# Lightweight metadata map preserving backward compatibility with callers checking TOOL_REGISTRY.
TOOL_REGISTRY: dict[str, ToolSpec] = {
    s.name: ToolSpec(
        name=s.name,
        risk_tier=s.risk_tier,
        signature=s.signature,
        description=s.description,
        temperature=s.temperature,
        residency=s.residency,
    )
    for s in DEFAULT_TOOL_MANAGER.specs.values()
}


def _write_audit_entry(
    policy: ToolPolicy,
    *,
    tool: str,
    tier: str,
    temp: str = "cold",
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
            "temp": temp,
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


def list_registry_specs(policy: ToolPolicy | None = None) -> list[ToolSpec]:
    """Return specs visible under the active policy."""
    pol = policy if policy is not None else ToolPolicy()
    out: list[ToolSpec] = []
    for spec in TOOL_REGISTRY.values():
        if spec.risk_tier == ToolRiskTier.SIDE_EFFECT and not pol.allow_side_effects:
            continue
        out.append(spec)
    return out


def _normalize_tool_args(name: str, args: dict[str, Any]) -> dict[str, Any]:
    out = dict(args)
    if name == "convert_currency":
        if "from_currency" in out and "src_currency" not in out:
            out["src_currency"] = out.pop("from_currency")
        if "to_currency" in out and "dst_currency" not in out:
            out["dst_currency"] = out.pop("to_currency")
        if "src" in out and "src_currency" not in out:
            out["src_currency"] = out.pop("src")
        if "dst" in out and "dst_currency" not in out:
            out["dst_currency"] = out.pop("dst")
    elif name == "days_until":
        if "target" in out and "target_desc" not in out:
            out["target_desc"] = out.pop("target")
    elif name == "get_current_datetime":
        if out.get("location") == "":
            out["location"] = None
    elif name == "get_news_headlines":
        if out.get("topic") == "":
            out["topic"] = None
    elif name == "delete_note" and "note_id" in out:
        out["note_id"] = int(out["note_id"])
    elif name == "complete_reminder" and "reminder_id" in out:
        out["reminder_id"] = int(out["reminder_id"])
    elif name == "set_timer" and "duration_seconds" in out:
        out["duration_seconds"] = float(out["duration_seconds"])
    elif name == "create_calendar_event":
        if "event_title" in out and "title" not in out:
            out["title"] = out.pop("event_title")
        if "start_time" in out and "start" not in out:
            out["start"] = out.pop("start_time")
    elif name == "list_calendar_events" and "range" in out and "range_desc" not in out:
        out["range_desc"] = out.pop("range")
    elif name == "split_bill":
        if "num_people" in out and "people" not in out:
            out["people"] = int(out.pop("num_people"))
        if "tip" in out and "tip_percent" not in out:
            out["tip_percent"] = float(out.pop("tip"))
    return out


def execute_guarded_tool(
    name: str,
    args: dict[str, Any] | None = None,
    policy: ToolPolicy | None = None,
    manager: ToolLifecycleManager | None = None,
) -> ToolExecutionResult:
    """Execute an allowlisted Hot/Cold tool under guardrails with lazy load & audit logging."""
    pol = policy if policy is not None else ToolPolicy()
    mgr = manager if manager is not None else DEFAULT_TOOL_MANAGER
    mgr.evict_idle_cold_tools()
    t0 = time.perf_counter()
    clean_name = name.strip()
    call_args = _normalize_tool_args(clean_name, dict(args or {}))

    lazy_spec = mgr.get_spec(clean_name)
    if lazy_spec is None:
        elapsed = (time.perf_counter() - t0) * 1000
        reason = f"Tool '{clean_name}' is not in the allowlist."
        _write_audit_entry(
            pol,
            tool=clean_name,
            tier="unknown",
            temp="unknown",
            allowed=False,
            ok=False,
            reason=reason,
            elapsed_ms=elapsed,
        )
        return ToolExecutionResult(tool=clean_name, ok=False, summary=f"[BLOCKED] {reason}")

    if not mgr.is_enabled(clean_name):
        elapsed = (time.perf_counter() - t0) * 1000
        reason = f"Tool '{clean_name}' is disabled in Settings."
        _write_audit_entry(
            pol,
            tool=clean_name,
            tier=lazy_spec.risk_tier.value,
            temp=lazy_spec.temperature.value,
            allowed=False,
            ok=False,
            reason=reason,
            elapsed_ms=elapsed,
        )
        return ToolExecutionResult(
            tool=clean_name, ok=False, summary=f"[DISABLED] {reason}", data={"disabled": True}
        )

    if pol.allowed_tools is not None:
        allowed_set = set(pol.allowed_tools)
        is_allowed_custom = mgr.is_custom(clean_name) and "create_custom_tool" in allowed_set
        if clean_name not in allowed_set and not is_allowed_custom:
            elapsed = (time.perf_counter() - t0) * 1000
            reason = f"Tool '{clean_name}' is not permitted for the active persona agent."
            _write_audit_entry(
                pol,
                tool=clean_name,
                tier=lazy_spec.risk_tier.value,
                temp=lazy_spec.temperature.value,
                allowed=False,
                ok=False,
                reason=reason,
                elapsed_ms=elapsed,
            )
            return ToolExecutionResult(
                tool=clean_name, ok=False, summary=f"[BLOCKED] {reason}", data={"blocked": True}
            )

    is_connector = lazy_spec.module_path in {
        "nadia.connectors.runtime",
        "nadia.tools.homeassistant_tools",
    }
    if (
        lazy_spec.risk_tier == ToolRiskTier.SIDE_EFFECT
        and not pol.allow_side_effects
        and not is_connector
    ):
        elapsed = (time.perf_counter() - t0) * 1000
        reason = f"Side-effect tool '{clean_name}' blocked (allow_side_effects=False)."
        _write_audit_entry(
            pol,
            tool=clean_name,
            tier=lazy_spec.risk_tier.value,
            temp=lazy_spec.temperature.value,
            allowed=False,
            ok=False,
            reason=reason,
            elapsed_ms=elapsed,
        )
        return ToolExecutionResult(tool=clean_name, ok=False, summary=f"[BLOCKED] {reason}")

    if is_connector or clean_name in {
        "list_files",
        "read_text_file",
        "fetch_webpage",
        "open_url",
        "create_calendar_event",
        "update_calendar_event",
        "merge_calendar_events",
        "delete_calendar_event",
    }:
        call_args["policy"] = pol

    try:
        _, fn = mgr.resolve_callable(clean_name)
        res = fn(**call_args)
    except PermissionError as exc:
        elapsed = (time.perf_counter() - t0) * 1000
        reason = str(exc)
        _write_audit_entry(
            pol,
            tool=clean_name,
            tier=lazy_spec.risk_tier.value,
            temp=lazy_spec.temperature.value,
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
            tier=lazy_spec.risk_tier.value,
            temp=lazy_spec.temperature.value,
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
        tier=lazy_spec.risk_tier.value,
        temp=lazy_spec.temperature.value,
        allowed=True,
        ok=res.ok,
        reason="ok" if res.ok else summary[:120],
        elapsed_ms=elapsed,
    )
    return res
