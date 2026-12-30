"""Tests for fixed-preset responsive widget grid & Phase 19 Desktop/Mobile thin-client suite."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from starlette.requests import Request
from typer.testing import CliRunner

from nadia.apps.sync import sync_app_web_assets, validate_app_workspaces
from nadia.cli import app as cli_app
from nadia.server.app import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "src" / "nadia" / "ui" / "static"


def _make_request(
    method: str,
    path: str,
    headers: list[tuple[bytes, bytes]] | None = None,
) -> Request:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "headers": headers or [],
    }
    return Request(scope)


def test_fixed_preset_widget_grid_and_responsive_small_screen_dock() -> None:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
    js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")

    # Zero legacy checkboxes & modal resize handle preserved without widget resize handles
    assert 'type="checkbox"' not in html
    assert 'id="itemModalResizeHandle"' in html
    assert "widget-resize-handle" not in html
    assert "widget-resize-handle" not in css
    assert "attachResizeHandle" not in js

    # Predetermined fixed size presets + responsive breakpoints
    for cls in (".widget-card.size-1x1", ".widget-card.size-2x1", ".widget-card.size-2x2"):
        assert cls in css
    assert "@media (max-width: 1140px)" in css
    assert "@media (max-width: 640px)" in css
    assert "#btnChats, #btnHibernate, #btnArchive" in css
    assert "overflow-x: auto;" in css.split("@media (max-width: 640px)", 1)[1]
    assert "@media (max-width: 440px)" in css

    # Small-screen default dock hiding without clobbering desktop preference
    assert "smallScreenDockOverride" in js
    assert "window.innerWidth <= 960" in js
    assert "getWidgetPresetSize" in js
    assert "resizable: true" not in js


def test_client_bridge_and_mobile_shell_zero_innerhtml() -> None:
    bridge_js = (STATIC_DIR / "ui_client_bridge.js").read_text(encoding="utf-8")
    mobile_js = (REPO_ROOT / "apps" / "mobile" / "www" / "mobile_shell.js").read_text(
        encoding="utf-8"
    )
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    assert ".innerHTML" not in bridge_js
    assert ".innerHTML" not in mobile_js
    assert "ui_client_bridge.js" in html
    assert "hostConnectionCard" in html
    assert "X-NADIA-Client-Caps" in bridge_js
    assert "quick-mochi-window" in bridge_js


@pytest.mark.anyio
async def test_client_bootstrap_in_full_and_serve_only_modes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    for serve_only in (False, True):
        app = create_app(serve_only=serve_only, node_name="Test Node")
        routes: dict[tuple[str, str], Any] = {
            (m, r.path): r.endpoint
            for r in app.routes
            if hasattr(r, "endpoint") and hasattr(r, "methods")
            for m in (r.methods or ())
        }
        assert ("GET", "/nadia/client/bootstrap") in routes
        req = _make_request(
            "GET",
            "/nadia/client/bootstrap",
            headers=[(b"x-nadia-client-caps", b"ui=remote,stt=device,tts=device")],
        )
        data = await routes[("GET", "/nadia/client/bootstrap")](req)
        assert data["ok"] is True
        assert data["node"]["serve_only"] is serve_only
        assert data["node"]["device_name"] == "Test Node"
        assert data["client_caps_ack"]["stt"] == "device"
        assert data["endpoints"]["chat"] == "/v1/chat/completions"


@pytest.mark.anyio
async def test_cors_middleware_registered_for_tauri_and_capacitor() -> None:
    app = create_app(serve_only=True)
    cors_mw = [m for m in app.user_middleware if "CORSMiddleware" in str(m.cls)]
    assert len(cors_mw) == 1
    opts = cors_mw[0].kwargs
    assert "tauri://localhost" in opts["allow_origins"]
    assert "capacitor://localhost" in opts["allow_origins"]
    assert "X-NADIA-Client-Caps-Ack" in opts["expose_headers"]


def test_apps_sync_validate_and_cli() -> None:
    res = sync_app_web_assets(REPO_ROOT)
    assert res["ok"] is True
    assert res["copied_files"] >= 10

    report = validate_app_workspaces(REPO_ROOT)
    assert report["ok"] is True, report["errors"]

    runner = CliRunner()
    r_status = runner.invoke(cli_app, ["apps", "status"])
    assert r_status.exit_code == 0
    r_val = runner.invoke(cli_app, ["apps", "validate"])
    assert r_val.exit_code == 0
    assert "PASS" in r_val.stdout


def test_simple_mode_agents_and_docker_ui_and_screenshot_rule() -> None:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
    ad_js = (STATIC_DIR / "ui_agents_docker.js").read_text(encoding="utf-8")
    agents_md = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8")

    assert 'body.ui-pro [data-simple-only="1"]' in css
    assert 'type="checkbox"' not in html
    assert 'id="simpleAgentCard" data-simple-only="1"' in html
    assert 'id="dockerSimpleBanner" data-simple-only="1"' in html
    assert 'id="dockerSimpleGuide" data-simple-only="1"' in html
    assert ".innerHTML" not in ad_js
    assert "UI Screenshot Refresh Rule" in agents_md
