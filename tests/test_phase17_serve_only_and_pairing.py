"""Unit & route tests for Phase 17 (`--serve-only`, client-caps offload, QR pairing & mDNS)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from starlette.requests import Request

from nadia.server.app import create_app
from nadia.server.mdns import NadiaMdnsBeacon
from nadia.server.pairing import (
    build_pairing_payload,
    parse_client_caps,
    render_pairing_svg,
    render_pairing_terminal_box,
)


def _make_request(
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    headers: list[tuple[bytes, bytes]] | None = None,
) -> Request:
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
        "headers": headers or [(b"content-type", b"application/json")],
    }
    return Request(scope, receive)


def test_pairing_payload_svg_terminal_and_caps() -> None:
    payload = build_pairing_payload(
        host="192.168.1.50",
        port=8080,
        token="tok_secret_1234567890",
        device_name="Old Laptop",
        serve_only=True,
        model_id="gemma-4-e2b",
    )
    assert payload.protocol == "nadia-pair/v1"
    uri = payload.to_uri()
    assert uri.startswith("nadia://pair?")
    assert "mode=serve-only" in uri
    assert "tok_secret_1234567890" in uri

    svg = render_pairing_svg(payload)
    assert "<svg" in svg and "</svg>" in svg

    box = render_pairing_terminal_box(payload)
    assert "Old Laptop" in box
    assert "serve-only" in box
    # Full secret token must not appear bare in the masked Token: line
    token_line = next(ln for ln in box.splitlines() if ln.startswith("Token:"))
    assert "tok_secret_1234567890" not in token_line

    caps = parse_client_caps("stt=device, tts=device, ui=remote, ocr=device")
    assert caps == {"stt": "device", "tts": "device", "ui": "remote", "ocr": "device"}
    assert parse_client_caps("") == {}


def test_mdns_beacon_safe_lifecycle() -> None:
    beacon = NadiaMdnsBeacon(
        name="Test Node",
        port=18080,
        version="1.2.0",
        serve_only=True,
        model_id="gemma-4-e2b",
    )
    # Never raises even without optional zeroconf package
    started = beacon.start()
    assert isinstance(started, bool)
    beacon.stop()
    assert beacon.active is False


@pytest.mark.anyio
async def test_serve_only_omits_ui_routes_and_exposes_appliance_routes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    app_so = create_app(
        serve_only=True,
        node_name="Rescue Box",
        advertised_host="192.168.1.44",
        advertised_port=8080,
        api_key="nadia_test_key_12345678",
    )
    paths_so = {getattr(r, "path", "") for r in app_so.routes}
    assert "/ui" not in paths_so
    assert "/nadia/ui/widgets" not in paths_so
    assert "/nadia/node/info" in paths_so
    assert "/nadia/pair/qr" in paths_so
    assert "/nadia/pair/verify" in paths_so
    assert "/nadia/ui/learned-memory" in paths_so
    assert "/nadia/ui/a2ui/action" in paths_so

    routes_so = {
        (m, r.path): r.endpoint
        for r in app_so.routes
        if hasattr(r, "endpoint") and hasattr(r, "methods")
        for m in (r.methods or ())
    }
    health = await routes_so[("GET", "/health")]()
    assert health["serve_only"] is True

    info = await routes_so[("GET", "/nadia/node/info")]()
    assert info["serve_only"] is True
    assert info["device_name"] == "Rescue Box"
    assert info["client_caps_supported"] is True

    qr_json = await routes_so[("GET", "/nadia/pair/qr")](format="json")
    assert qr_json["serve_only"] is True
    assert qr_json["token"] == "nadia_test_key_12345678"
    assert "<svg" in qr_json["svg"]

    qr_svg = await routes_so[("GET", "/nadia/pair/qr")](format="svg")
    assert qr_svg.media_type == "image/svg+xml"

    ver = await routes_so[("POST", "/nadia/pair/verify")](
        _make_request(
            "POST",
            "/nadia/pair/verify",
            headers=[(b"x-nadia-client-caps", b"stt=device,tts=device,ui=remote")],
        )
    )
    assert ver["paired"] is True
    assert ver["client_caps_ack"] == {"stt": "device", "tts": "device", "ui": "remote"}

    # Full mode still mounts /ui AND appliance routes
    app_full = create_app(serve_only=False)
    paths_full = {getattr(r, "path", "") for r in app_full.routes}
    assert "/ui" in paths_full
    assert "/nadia/node/info" in paths_full
