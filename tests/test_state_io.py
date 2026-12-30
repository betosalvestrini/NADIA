"""Unit tests for concurrency-safe atomic state_io helpers."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from nadia.state_io import atomic_write_json, read_json_file, resolve_state_dir, scrub_secret


def test_atomic_write_json_concurrent_no_race_or_tmp_leak(tmp_path: Path) -> None:
    target = tmp_path / "shared.json"

    def _writer(i: int) -> None:
        atomic_write_json(target, {"writer": i, "items": list(range(20))}, chmod_0600=(i % 2 == 0))

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(_writer, range(40)))

    assert target.is_file()
    parsed = json.loads(target.read_text(encoding="utf-8"))
    assert isinstance(parsed.get("writer"), int)
    assert len(parsed.get("items") or []) == 20
    # Zero leftover temp sibling files.
    assert list(tmp_path.glob("*.tmp")) == []


def test_read_json_file_fallback_and_scrub(tmp_path: Path) -> None:
    missing = tmp_path / "nope.json"
    assert read_json_file(missing, {"ok": False}) == {"ok": False}

    bad = tmp_path / "bad.json"
    bad.write_text("{not valid json", encoding="utf-8")
    assert read_json_file(bad, []) == []

    assert scrub_secret("token=super-secret-123 ok", "super-secret-123") == (
        "token=***REDACTED*** ok"
    )
    assert scrub_secret("plain", "") == "plain"


def test_resolve_state_dir_precedence(monkeypatch, tmp_path: Path) -> None:
    override = tmp_path / "override"
    env_state = tmp_path / "env_state"
    env_home = tmp_path / "env_home"

    assert resolve_state_dir(override) == override

    monkeypatch.delenv("NADIA_STATE_DIR", raising=False)
    monkeypatch.setenv("NADIA_HOME", str(env_home))
    assert resolve_state_dir() == env_home

    monkeypatch.setenv("NADIA_STATE_DIR", str(env_state))
    assert resolve_state_dir() == env_state
