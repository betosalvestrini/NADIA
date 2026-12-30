"""Phase 6B (Cascadia): Cluster pairing token storage & SSRF/link-local guards."""

from __future__ import annotations

import hmac
import ipaddress
import os
import secrets
from pathlib import Path
from urllib.parse import urlparse

from nadia.state_io import atomic_write_json, read_json_file, resolve_state_dir


def validate_peer_url(url: str) -> str:
    """Validate an explicit peer URL while permanently blocking link-local/metadata/any binds."""
    raw = str(url or "").strip().rstrip("/")
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported peer URL scheme: '{parsed.scheme}'. Use http or https.")
    host = (parsed.hostname or "").strip().strip("[]").lower()
    if not host:
        raise ValueError("Peer URL must include a valid host.")
    if host in {"0.0.0.0", "::"}:
        raise ValueError(f"Refusing unspecified peer host '{host}'.")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local or ip.is_unspecified or ip.is_multicast:
            raise ValueError(f"Refusing blocked link-local/unspecified peer IP '{host}'.")
    except ValueError as exc:
        if "Refusing" in str(exc):
            raise
    return raw


def load_or_create_cluster_token(state_dir: Path | None = None) -> str:
    """Return `NADIA_CLUSTER_TOKEN` env override, else a persisted 0600 pairing secret."""
    env_tok = os.environ.get("NADIA_CLUSTER_TOKEN", "").strip()
    if env_tok:
        return env_tok
    path = resolve_state_dir(state_dir) / "cluster_secret.json"
    existing = read_json_file(path, {})
    if isinstance(existing, dict):
        tok = str(existing.get("token") or "").strip()
        if len(tok) >= 16:
            return tok
    token = secrets.token_urlsafe(32)
    atomic_write_json(path, {"token": token}, chmod_0600=True)
    return token


def verify_cluster_token(provided: str, expected: str) -> bool:
    """Constant-time token verification preventing timing side channels."""
    p = (provided or "").strip()
    e = (expected or "").strip()
    if not p or not e:
        return False
    return hmac.compare_digest(p, e)
