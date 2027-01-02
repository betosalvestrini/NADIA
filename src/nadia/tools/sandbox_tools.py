"""Tool risk tiers, policy, path/SSRF sandboxes, and sandboxed file/web tools."""

from __future__ import annotations

import html
import ipaddress
import os
import re
import socket
import webbrowser
from enum import Enum
from pathlib import Path
from urllib.parse import urlparse

import httpx
from pydantic import BaseModel, Field

from nadia.tools.assistant_tools import ToolExecutionResult


class ToolRiskTier(str, Enum):
    """Risk classification governing execution without explicit opt-in."""

    READ_ONLY = "read_only"
    LOCAL_STATE = "local_state"
    SIDE_EFFECT = "side_effect"


class ToolPolicy(BaseModel):
    """Runtime guardrail policy enforced on every tool execution."""

    allow_side_effects: bool = False
    max_tool_hops: int = Field(default=2, ge=0, le=12)
    max_output_chars: int = Field(default=1800, ge=200, le=8000)
    timeout_s: float = Field(default=10.0, gt=0.5, le=60.0)
    allowed_tools: list[str] | None = None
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


def _effective_port(parsed) -> int:
    if parsed.port is not None:
        return parsed.port
    return 443 if parsed.scheme.lower() == "https" else 80


def validate_connector_url(
    url: str,
    base_url: str,
    *,
    allow_lan: bool = False,
) -> str:
    """Validate a connector request URL with exact origin pinning and metadata-IP blocks.

    - Global `validate_public_url()` remains strict for general web tools.
    - When `allow_lan=True`, RFC 1918 private LAN IPs, `.local` hosts, and explicitly
      pinned loopback origins are allowed ONLY on the connector's exact (scheme, host, port).
    - Link-local / cloud metadata ranges (169.254.0.0/16, fe80::/10, 0.0.0.0) are ALWAYS blocked.
    """
    raw = url.strip()
    base = base_url.strip().rstrip("/")
    parsed = urlparse(raw)
    pbase = urlparse(base)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise PermissionError(f"Unsupported or unsafe URL scheme in '{raw}'.")
    if pbase.scheme.lower() not in {"http", "https"} or not pbase.hostname:
        raise PermissionError(f"Invalid connector base_url '{base}'.")
    if ".." in parsed.path.split("/") or "\\" in parsed.path:
        raise PermissionError(f"Path traversal blocked in connector URL '{raw}'.")

    if (
        parsed.scheme.lower() != pbase.scheme.lower()
        or parsed.hostname.lower() != pbase.hostname.lower()
        or _effective_port(parsed) != _effective_port(pbase)
    ):
        raise PermissionError(
            f"Connector request origin mismatch: '{raw}' does not match pinned base '{base}'."
        )

    if not allow_lan:
        return validate_public_url(raw)

    host = parsed.hostname.lower()
    try:
        ip_literal = ipaddress.ip_address(host)
    except ValueError:
        ip_literal = None

    if ip_literal is not None:
        if (
            ip_literal.is_link_local
            or ip_literal.is_multicast
            or ip_literal.is_unspecified
            or ip_literal.is_reserved
        ):
            raise PermissionError(f"Blocked metadata/reserved IP '{host}' on connector URL.")
        return raw

    if host == "localhost" or host.endswith(".local"):
        return raw

    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise PermissionError(f"Could not resolve connector host '{host}': {exc}") from exc

    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:
            raise PermissionError(
                f"Connector host '{host}' resolves to blocked metadata/reserved IP '{addr}'."
            )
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


