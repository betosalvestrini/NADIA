"""Tests for Direct Docker Run App / Deploy (Up) & Phase 20 Installers / Onboarding Wizard."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from nadia_profiler import RamTier, probe_hardware
from starlette.requests import Request
from typer.testing import CliRunner

from nadia.cli import app as cli_app
from nadia.ops import build_rescue_plan, validate_installer_kit
from nadia.server.app import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "src" / "nadia" / "ui" / "static"


def _make_request(method: str, path: str, body: dict[str, Any] | None = None) -> Request:
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    sent = False

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": raw, "more_body": False}

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
    }
    return Request(scope, receive)


@pytest.mark.anyio
async def test_docker_action_up_confirmation_and_auto_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    app = create_app()
    routes = {
        (m, r.path): r.endpoint
        for r in app.routes
        if hasattr(r, "endpoint") and hasattr(r, "methods")
        for m in (r.methods or ())
    }

    # Unconfirmed call must never write or launch
    unconf = await routes[("POST", "/nadia/ui/docker/action")](
        _make_request(
            "POST",
            "/nadia/ui/docker/action",
            body={"action": "up", "target": "homeassistant", "confirm": False, "auto_draft": True},
        )
    )
    assert unconf["ok"] is False
    assert unconf["confirmation_required"] is True
    assert not (tmp_path / "stacks" / "homeassistant" / "docker-compose.yml").exists()

    # Confirmed auto_draft=True drafts compose file & invokes manage_docker_target("up", ...)
    with patch(
        "nadia.server.routes_docker.manage_docker_target",
        return_value={"ok": True, "action": "up", "target": "homeassistant", "output": "started"},
    ) as mock_run:
        res = await routes[("POST", "/nadia/ui/docker/action")](
            _make_request(
                "POST",
                "/nadia/ui/docker/action",
                body={
                    "action": "up",
                    "target": "homeassistant",
                    "confirm": True,
                    "auto_draft": True,
                },
            )
        )
    assert res["ok"] is True
    assert res["auto_drafted"] is True
    assert (tmp_path / "stacks" / "homeassistant" / "docker-compose.yml").is_file()
    mock_run.assert_called_once()


@pytest.mark.anyio
async def test_onboarding_plan_and_complete_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    app = create_app()
    routes = {
        (m, r.path): r.endpoint
        for r in app.routes
        if hasattr(r, "endpoint") and hasattr(r, "methods")
        for m in (r.methods or ())
    }

    plan_res = await routes[("GET", "/nadia/ui/onboarding/plan")]()
    assert plan_res["ok"] is True
    assert "recommended_model" in plan_res["rescue_plan"]
    assert plan_res["prefs"]["onboarding_completed"] is False

    done_res = await routes[("POST", "/nadia/ui/onboarding/complete")](
        _make_request(
            "POST",
            "/nadia/ui/onboarding/complete",
            body={
                "deployment_role": "rescue_serve_only",
                "learning_mode": "off",
                "web_cache_enabled": True,
                "capture_local_feedback": False,
                "adaptive_tool_promotion": False,
                "allow_idle_consolidation": False,
            },
        )
    )
    assert done_res["ok"] is True
    assert done_res["prefs"]["onboarding_completed"] is True
    assert done_res["prefs"]["deployment_role"] == "rescue_serve_only"
    assert done_res["prefs"]["learning_mode"] == "off"


def test_rescue_plan_scales_by_ram_tier() -> None:
    base = probe_hardware()
    p4 = build_rescue_plan(base.model_copy(update={"ram_tier": RamTier.TIER_4GB}))
    p8 = build_rescue_plan(base.model_copy(update={"ram_tier": RamTier.TIER_8GB}))
    p16 = build_rescue_plan(base.model_copy(update={"ram_tier": RamTier.TIER_12_16GB}))
    assert p4["recommended_model"] == "llama-3.2-1b-q4" and p4["recommended_ui_tier"] == "lite"
    assert p8["recommended_model"] == "qwen3.5-2b-mtp-q4"
    assert p16["recommended_model"] == "gemma-4-e2b"


def test_installer_kit_validation_cli_and_ps51_syntax() -> None:
    report = validate_installer_kit(REPO_ROOT)
    assert report["ok"] is True, report["errors"]

    runner = CliRunner()
    assert runner.invoke(cli_app, ["installer", "status"]).exit_code == 0
    r_val = runner.invoke(cli_app, ["installer", "validate"])
    assert r_val.exit_code == 0 and "PASS" in r_val.stdout
    r_plan = runner.invoke(cli_app, ["installer", "rescue-plan", "--json"])
    assert r_plan.exit_code == 0
    parsed = json.loads(r_plan.stdout)
    assert "recommended_model" in parsed and "serve_only_cmd" in parsed

    # Verify Windows PowerShell 5.1 AST syntax parses with zero errors
    ps1_path = REPO_ROOT / "installers" / "windows" / "install-windows.ps1"
    check = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            (
                "$e = $null; $t = $null; "
                f"[void][System.Management.Automation.Language.Parser]::ParseFile('{ps1_path}',"
                " [ref]$t, [ref]$e); "
                "if ($e -and $e.Count -gt 0) { $e | ForEach-Object { Write-Error $_ }; exit 1 }"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert check.returncode == 0, check.stderr or check.stdout


def test_phase20_static_invariants() -> None:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    onb_js = (STATIC_DIR / "ui_onboarding.js").read_text(encoding="utf-8")
    ad_js = (STATIC_DIR / "ui_agents_docker.js").read_text(encoding="utf-8")

    assert 'type="checkbox"' not in html
    assert 'id="onboardingModal"' in html
    assert 'id="btnOpenOnboarding"' in html
    assert "ui_onboarding.js" in html
    assert ".innerHTML" not in onb_js
    assert ".innerHTML" not in ad_js
    assert "Run App" in ad_js
    assert "Deploy (Up)" in ad_js
    assert "auto_draft: true" in ad_js
