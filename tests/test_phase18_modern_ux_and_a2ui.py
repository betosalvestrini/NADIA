"""Unit & route tests for Phase 18 Modern Cozy UI Overhaul & A2UI Setup Concierge."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from starlette.requests import Request

from nadia.server.app import create_app
from nadia.ui.a2ui import build_setup_concierge_surface
from nadia.ui.mascots import load_ui_prefs

STATIC_DIR = Path(__file__).resolve().parent.parent / "src" / "nadia" / "ui" / "static"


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


def test_phase18_static_markers_and_zero_innerhtml() -> None:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
    modern_js = (STATIC_DIR / "ui_modern_ux.js").read_text(encoding="utf-8")
    a2ui_js = (STATIC_DIR / "a2ui_renderer.js").read_text(encoding="utf-8")

    for marker in (
        "segUiMode",
        "pairQrModal",
        "mochiMemoryBento",
        "heroGreeting",
        "transparencyToggles",
        "btnFloatSetup",
        "btnFloatQr",
        "ui_modern_ux.js",
        "a2ui_renderer.js",
    ):
        assert marker in html, f"Missing marker in index.html: {marker}"
    assert "ui-simple" in css
    assert "hero-visible" in css
    # Strict XSS safety: zero .innerHTML usage in new declarative/UX modules
    assert ".innerHTML" not in modern_js
    assert ".innerHTML" not in a2ui_js


def test_setup_concierge_surface_includes_qr_and_toggles() -> None:
    surf = build_setup_concierge_surface(web_cache_enabled=True, learning_mode="ask")
    actions = {c.action.name for c in surf.components if c.action is not None}
    assert "setup.show_qr" in actions
    assert "prefs.toggle_web_cache" in actions
    assert "setup.open_tab" in actions


@pytest.mark.anyio
async def test_phase18_prefs_and_show_qr_action(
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

    p0 = await routes[("GET", "/nadia/ui/prefs")]()
    assert p0["ui_mode"] == "simple"

    p1 = await routes[("POST", "/nadia/ui/prefs")](
        _make_request(
            "POST",
            "/nadia/ui/prefs",
            body={
                "ui_mode": "pro",
                "capture_local_feedback": True,
                "adaptive_tool_promotion": True,
            },
        )
    )
    assert p1["ui_mode"] == "pro"
    assert p1["capture_local_feedback"] is True
    assert p1["adaptive_tool_promotion"] is True
    assert load_ui_prefs(nadia_home=tmp_path).ui_mode == "pro"

    qr_act = await routes[("POST", "/nadia/ui/a2ui/action")](
        _make_request(
            "POST",
            "/nadia/ui/a2ui/action",
            body={"surface_id": "s_qr", "action_name": "setup.show_qr", "payload": {}},
        )
    )
    assert qr_act["ok"] is True
    assert qr_act["open_qr"] is True


def test_docker_services_layout_and_customize_mascot_render_regression() -> None:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    css = (STATIC_DIR / "style.css").read_text(encoding="utf-8")
    app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
    mascot_js = (STATIC_DIR / "mascot.js").read_text(encoding="utf-8")

    # Docker detail output must use dedicated non-shrinking block styling, not .tool-row
    assert 'id="dockerDetailOut" class="docker-detail-out"' in html
    assert 'id="dockerDetailOut" class="tool-row"' not in html
    assert ".view-inner > * { flex-shrink: 0; }" in css
    assert ".docker-detail-out {" in css
    assert "flex-shrink: 0;" in css.split(".docker-detail-out {", 1)[1].split("}", 1)[0]
    assert "align-items: center;" in css.split(".cal-btn-row {", 1)[1].split("}", 1)[0]

    # Customize modal mascot preview must render immediately on open and handle mirror visibility
    open_block = app_js.split("const openCustomize = () => {", 1)[1].split("};", 1)[0]
    assert "mascot.render();" in open_block
    assert "_isCanvasVisible(" in mascot_js
    assert "getBoundingClientRect" in mascot_js
