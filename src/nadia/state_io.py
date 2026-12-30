"""Shared atomic state-dir JSON I/O and secret-scrubbing utilities."""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

_PATH_LOCKS_GUARD = threading.Lock()
_PATH_LOCKS: dict[Path, threading.RLock] = {}


def _lock_for(path: Path) -> threading.RLock:
    """Return a re-entrant lock scoped to a resolved file path."""
    key = path.resolve()
    with _PATH_LOCKS_GUARD:
        lock = _PATH_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _PATH_LOCKS[key] = lock
        return lock


def resolve_state_dir(override: Path | None = None) -> Path:
    """Return the active N.A.D.I.A. state directory (NADIA_STATE_DIR -> NADIA_HOME -> ~/.nadia)."""
    if override is not None:
        return override
    env = os.environ.get("NADIA_STATE_DIR", "").strip()
    if env:
        return Path(env)
    home_env = os.environ.get("NADIA_HOME", "").strip()
    return Path(home_env) if home_env else (Path.home() / ".nadia")


def read_json_file(path: Path, default: Any) -> Any:
    """Read JSON from disk, returning `default` if missing or unreadable."""
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def read_json_dict(path: Path, default: dict[str, Any] | None = None) -> dict[str, Any]:
    """Read a JSON object from disk, falling back to `default` (or `{}`)."""
    val = read_json_file(path, default if default is not None else {})
    return val if isinstance(val, dict) else (dict(default) if default is not None else {})


def atomic_write_json(path: Path, data: Any, *, chmod_0600: bool = False) -> None:
    """Concurrency-safe atomic JSON write with optional 0600 permissions for secrets."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock_for(path):
        tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
        try:
            tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            if chmod_0600 and os.name == "posix":
                try:
                    os.chmod(tmp, 0o600)
                except OSError:
                    pass
            for attempt in range(6):
                try:
                    os.replace(tmp, path)
                    break
                except PermissionError:
                    if attempt == 5:
                        raise
                    time.sleep(0.015 * (attempt + 1))
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass


def scrub_secret(text: str, secret: str) -> str:
    """Replace any literal secret occurrences with a redaction marker."""
    if not secret or not text:
        return text
    return text.replace(secret, "***REDACTED***")
