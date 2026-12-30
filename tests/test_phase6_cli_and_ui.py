"""Tests for newly wired Phase 6A/6B/6C CLI commands and #modelPoolCard UI JS."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import anyio
import httpx
from nadia_profiler import StorageClass, simulate_profile
from typer.testing import CliRunner

from nadia.bench.quality import QualityItemResult, QualitySuiteResult
from nadia.cli import app as cli_app
from nadia.server.app import create_app

runner = CliRunner()


def test_serve_pool_and_rpc_dry_run() -> None:
    r_pool = runner.invoke(
        cli_app,
        [
            "serve",
            "llama-3.2-1b-q4",
            "--pool",
            "llama-3.2-1b-q4:general,qwen2.5-1.5b-q4:coding",
            "--dry-run",
        ],
    )
    assert r_pool.exit_code == 0, r_pool.stdout
    assert "llama-3.2-1b-q4" in r_pool.stdout
    assert "qwen2.5-1.5b-q4" in r_pool.stdout

    r_rpc = runner.invoke(
        cli_app,
        [
            "serve",
            "llama-3.2-1b-q4",
            "--rpc-peers",
            "192.168.1.50:50052",
            "--dry-run",
        ],
    )
    assert r_rpc.exit_code == 0, r_rpc.stdout
    assert "--rpc 192.168.1.50:50052" in r_rpc.stdout


def test_peer_serve_dry_run(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    r = runner.invoke(cli_app, ["peer", "serve", "llama-3.2-1b-q4", "--dry-run"])
    assert r.exit_code == 0, r.stdout
    assert "Peer worker endpoint" in r.stdout


def test_forge_verify_live_url_mode(monkeypatch, tmp_path: Path) -> None:
    gguf = tmp_path / "forged-test.gguf"
    gguf.write_bytes(b"GGUF-stub")
    home = tmp_path / "nadia_home"
    monkeypatch.setenv("NADIA_HOME", str(home))

    good_suite = QualitySuiteResult(
        model_id="forged-test",
        score=9,
        total=10,
        pass_rate=0.90,
        passed=True,
        items=[
            QualityItemResult(
                id="c1",
                category="factual_recall",
                passed=True,
                response="Canberra is the capital of Australia and gold has symbol Au.",
            )
        ],
    )
    with patch("nadia.bench.quality.run_quality_suite", return_value=good_suite):
        r_ok = runner.invoke(
            cli_app,
            ["forge", "verify", str(gguf), "--url", "http://127.0.0.1:18080", "--promote"],
        )
    assert r_ok.exit_code == 0, r_ok.stdout
    assert (home / "models" / gguf.name).is_file()

    loop_suite = QualitySuiteResult(
        model_id="forged-test",
        score=9,
        total=10,
        pass_rate=0.90,
        passed=True,
        items=[
            QualityItemResult(
                id="c1",
                category="factual_recall",
                passed=True,
                response=" ".join(["bad loop bad loop"] * 10),
            )
        ],
    )
    with patch("nadia.bench.quality.run_quality_suite", return_value=loop_suite):
        r_bad = runner.invoke(
            cli_app,
            ["forge", "verify", str(gguf), "--url", "http://127.0.0.1:18080"],
        )
    assert r_bad.exit_code == 1
    assert "repetition-loop collapse" in r_bad.stdout.lower()


def test_ui_static_js_includes_model_pool_renderer(tmp_path: Path) -> None:
    async def _run() -> None:
        app = create_app(
            profile=simulate_profile(8.0, StorageClass.NVME),
            kv_store_dir=tmp_path / "kv",
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            r = await client.get("/ui/static/app.js")
            assert r.status_code == 200
            assert "loadModelPool" in r.text
            assert "/nadia/models/pool" in r.text
            assert "Load in Slot" in r.text

    anyio.run(_run)
