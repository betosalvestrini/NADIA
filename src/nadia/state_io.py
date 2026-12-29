"""Shared atomic state-dir JSON I/O and secret-scrubbing utilities."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


def resolve_state_dir(override: Path | None = None) -> Path:
    """Return the active N.A.D.I.A. state directory (respects NADIA_STATE_DIR)."""
    if override is not None:
        return override
    env = os.environ.get("NADIA_STATE_DIR", "").strip()
    return Path(env) if env else (Path.home() / ".nadia")


def read_json_file(path: Path, default: Any) -> Any:
    """Read JSON from disk, returning `default` if missing or unreadable."""
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def atomic_write_json(path: Path, data: Any, *, chmod_0600: bool = False) -> None:
    """Atomically write JSON with optional restrictive 0600 permissions for secrets."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    if chmod_0600:
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    os.replace(tmp, path)


def scrub_secret(text: str, secret: str) -> str:
    """Replace any literal secret occurrences with a redaction marker."""
    if not secret or not text:
        return text
    return text.replace(secret, "***REDACTED***")
