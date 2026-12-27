"""Guardrailed tool policy, path/SSRF sandboxes, general-purpose tools & JSONL audit log."""

from __future__ import annotations

import datetime as dt
import html
import ipaddress
import json
import os
import re
import socket
import time
import webbrowser
from collections.abc import Callable
from enum import Enum
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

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
from nadia.tools.web_search import format_search_context, search_web_live


class ToolRiskTier(str, Enum):
    """Risk classification governing execution without explicit opt-in."""

    READ_ONLY = "read_only"
    LOCAL_STATE = "local_state"
    SIDE_EFFECT = "side_effect"


class ToolPolicy(BaseModel):
    """Runtime guardrail policy enforced on every tool execution."""

    allow_side_effects: bool = False
    max_tool_hops: int = Field(default=2, ge=0, le=5)
    max_output_chars: int = Field(default=1800, ge=200, le=8000)
    timeout_s: float = Field(default=10.0, gt=0.5, le=60.0)
    allowed_folders: list[str] = Field(
        default_factory=lambda: ["Desktop", "Documents", "Downloads"]
    )
    allowed_roots: list[Path] | None = None
    audit_log_path: Path | None = None

    def resolved_roots(self) -> list[Path]:
        if self.allowed_roots is not None:
            return [Path(p).expanduser().resolve() for p in self.allowed_roots]
        home = Path.home()
        return [(home / name).resolve() for name in self.allowed_folders]

    def resolved_audit_path(self) -> Path:
        if self.audit_log_path is not None:
            return Path(self.audit_log_path)
        return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "tool_audit.jsonl"


_SENSITIVE_PATTERNS: tuple[str, ...] = (
    ".env",
    ".ssh",
    ".aws",
    ".gnupg",
    "id_rsa",
    "id_ed25519",
    "credentials",
    "secret",
    "token",
    ".pem",
    ".key",
    ".pfx",
    "cookies",
    "login data",
)

_SAFE_TEXT_EXTS: set[str] = {
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".yaml",
    ".yml",
    ".log",
    ".py",
}


def _is_sensitive_path(path: Path) -> bool:
    low_parts = [p.lower() for p in path.parts]
    low_name = path.name.lower()
    for pat in _SENSITIVE_PATTERNS:
        if pat in low_name or any(pat == part or part.startswith(pat) for part in low_parts):
            return True
    return False


def validate_safe_path(path_str: str, policy: ToolPolicy) -> Path:
    """Validate that path_str resolves inside allowed_roots and is not sensitive."""
    raw = path_str.strip()
    if not raw:
        raise PermissionError("Empty path is not allowed.")

    roots = policy.resolved_roots()
    shorthand = raw.lower()
    home = Path.home()
    if shorthand in {f.lower() for f in policy.allowed_folders}:
        candidate = (home / raw).resolve()
    elif Path(raw).expanduser().is_absolute():
        candidate = Path(raw).expanduser().resolve()
    else:
        # Resolve relative paths against the first allowed root (never CWD).
        candidate = (roots[0] / raw).resolve() if roots else Path(raw).resolve()

    if not any(candidate == r or r in candidate.parents for r in roots):
        raise PermissionError(f"Path '{raw}' is outside allowed folders.")
    if _is_sensitive_path(candidate):
        raise PermissionError(f"Access to sensitive path '{candidate.name}' is blocked.")
    return candidate


def validate_public_url(url: str) -> str:
    """Block non-HTTP(S) schemes, localhost, and private/link-local/loopback IP ranges (SSRF)."""
    raw = url.strip()
    parsed = urlparse(raw)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise PermissionError(f"Unsupported or unsafe URL scheme in '{raw}'.")
    host = parsed.hostname.lower()
    if host == "localhost" or host.endswith((".local", ".internal")):
        raise PermissionError(f"Access to internal host '{host}' is blocked.")

    try:
        ip_literal = ipaddress.ip_address(host)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if (
            ip_literal.is_private
            or ip_literal.is_loopback
            or ip_literal.is_link_local
            or ip_literal.is_multicast
            or ip_literal.is_reserved
        ):
            raise PermissionError(f"Access to private/reserved IP '{host}' is blocked.")
        return raw

    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise PermissionError(f"Could not resolve host '{host}': {exc}") from exc

    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
        ):
            raise PermissionError(f"Host '{host}' resolves to blocked internal IP '{addr}'.")
    return raw


def _format_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.1f} MB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes} B"


def list_files(
    folder: str = "Downloads",
    pattern: str = "*",
    limit: int = 15,
    policy: ToolPolicy | None = None,
) -> ToolExecutionResult:
    """List non-sensitive files inside an allowed user folder sorted by newest first."""
    pol = policy if policy is not None else ToolPolicy()
    target = validate_safe_path(folder, pol)
    if not target.is_dir():
        return ToolExecutionResult(
            tool="list_files", ok=False, summary=f"Folder '{folder}' does not exist."
        )
    clamped = max(1, min(int(limit), 30))
    matches: list[Path] = []
    for p in target.glob(pattern or "*"):
        if not p.is_file():
            continue
        if _is_sensitive_path(p):
            continue
        matches.append(p)
    matches.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    selected = matches[:clamped]
    if not selected:
        return ToolExecutionResult(
            tool="list_files",
            summary=f"No matching files found in {target.name} (pattern='{pattern}').",
            data={"folder": str(target), "files": []},
        )
    entries = [
        {"name": p.name, "size": _format_size(p.stat().st_size), "path": str(p)} for p in selected
    ]
    desc = "; ".join(f"{e['name']} ({e['size']})" for e in entries)
    return ToolExecutionResult(
        tool="list_files",
        summary=f"Found {len(matches)} file(s) in {target.name} (showing {len(entries)}): {desc}",
        data={"folder": str(target), "total": len(matches), "files": entries},
    )


def read_text_file(
    path: str,
    max_chars: int = 1500,
    policy: ToolPolicy | None = None,
) -> ToolExecutionResult:
    """Read a safe plain-text file inside an allowed user folder (capped at 4 KB)."""
    pol = policy if policy is not None else ToolPolicy()
    target = validate_safe_path(path, pol)
    if not target.is_file():
        return ToolExecutionResult(
            tool="read_text_file", ok=False, summary=f"File '{path}' does not exist."
        )
    if target.suffix.lower() not in _SAFE_TEXT_EXTS:
        raise PermissionError(
            f"Extension '{target.suffix or '(none)'}' is not allowed for read_text_file."
        )
    with target.open("r", encoding="utf-8", errors="replace") as fh:
        raw = fh.read(4096)
    cap = max(100, min(int(max_chars), pol.max_output_chars))
    snippet = raw[:cap].strip()
    return ToolExecutionResult(
        tool="read_text_file",
        summary=f"Contents of {target.name}:\n{snippet}",
        data={"path": str(target), "chars": len(snippet), "truncated": len(raw) > cap},
    )


def fetch_webpage(
    url: str,
    max_chars: int = 1500,
    policy: ToolPolicy | None = None,
) -> ToolExecutionResult:
    """Fetch readable text from a public HTTP(S) webpage with SSRF protection (max 256 KB)."""
    pol = policy if policy is not None else ToolPolicy()
    safe_url = validate_public_url(url)
    collected = bytearray()
    with httpx.Client(timeout=min(pol.timeout_s, 8.0), follow_redirects=False) as client:
        with client.stream("GET", safe_url, headers={"User-Agent": "NADIA-Assistant/0.3"}) as resp:
            if resp.status_code in {301, 302, 303, 307, 308}:
                loc = resp.headers.get("location", "")
                raise PermissionError(f"Redirect refused for safety (target='{loc[:80]}').")
            resp.raise_for_status()
            for chunk in resp.iter_bytes():
                collected.extend(chunk)
                if len(collected) >= 262_144:
                    break
    text = collected.decode("utf-8", errors="replace")
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", html.unescape(text)).strip()
    cap = max(100, min(int(max_chars), pol.max_output_chars))
    excerpt = text[:cap]
    return ToolExecutionResult(
        tool="fetch_webpage",
        summary=f"Excerpt from {safe_url}:\n{excerpt}",
        data={"url": safe_url, "chars": len(excerpt)},
    )


def open_url(url: str, policy: ToolPolicy | None = None) -> ToolExecutionResult:
    """Open a validated public HTTP(S) URL in the default browser (side_effect opt-in)."""
    pol = policy if policy is not None else ToolPolicy()
    if not pol.allow_side_effects:
        raise PermissionError("open_url is blocked unless allow_side_effects is enabled.")
    safe_url = validate_public_url(url)
    opened = webbrowser.open(safe_url)
    return ToolExecutionResult(
        tool="open_url",
        ok=bool(opened),
        summary=f"Opened {safe_url} in your browser." if opened else f"Could not open {safe_url}.",
        data={"url": safe_url, "opened": bool(opened)},
    )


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
