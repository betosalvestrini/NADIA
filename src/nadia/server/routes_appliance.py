"""Gateway routes for Phase 17 `--serve-only` node info & 5-second QR pairing."""

from __future__ import annotations

import socket
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import Response
from nadia_profiler import HardwareProfile

from nadia import __version__
from nadia.server.pairing import (
    build_pairing_payload,
    node_capabilities,
    parse_client_caps,
    render_pairing_svg,
)
from nadia.ui.mascots import load_ui_prefs


def register_appliance_routes(
    app: FastAPI,
    *,
    host_profile: HardwareProfile,
    runtime_ctx: dict[str, Any],
    serve_only: bool = False,
    node_name: str | None = None,
    advertised_host: str = "127.0.0.1",
    advertised_port: int = 8080,
    gateway_token: str = "",
) -> None:
    """Register thin-client discovery & QR pairing endpoints (active in all modes)."""
    resolved_name = (node_name or socket.gethostname() or "N.A.D.I.A. Node").strip()

    def _node_snapshot() -> dict[str, Any]:
        plan = runtime_ctx.get("plan")
        model_id = plan.model.id if plan is not None else "local"
        backend = plan.backend if plan is not None else "none"
        return {
            "device_name": resolved_name,
            "version": __version__,
            "serve_only": bool(serve_only),
            "model_id": model_id,
            "backend": backend,
            "ram_tier": host_profile.ram_tier.value,
            "total_ram_gb": round(host_profile.total_ram_gb, 2),
            "available_ram_gb": round(host_profile.available_ram_gb, 2),
            "capabilities": node_capabilities(),
            "client_caps_supported": True,
        }

    @app.get("/nadia/node/info")
    async def nadia_node_info() -> dict[str, Any]:
        return _node_snapshot()

    @app.get("/nadia/pair/qr")
    async def nadia_pair_qr(format: str = "json") -> Any:
        plan = runtime_ctx.get("plan")
        payload = build_pairing_payload(
            host=advertised_host,
            port=advertised_port,
            token=gateway_token,
            device_name=resolved_name,
            serve_only=serve_only,
            model_id=plan.model.id if plan is not None else "local",
        )
        svg = render_pairing_svg(payload)
        if format.strip().lower() == "svg":
            return Response(content=svg, media_type="image/svg+xml")
        return {
            **payload.model_dump(mode="json"),
            "uri": payload.to_uri(),
            "svg": svg,
        }

    @app.post("/nadia/pair/verify")
    async def nadia_pair_verify(request: Request) -> dict[str, Any]:
        caps = parse_client_caps(request.headers.get("x-nadia-client-caps"))
        return {
            "ok": True,
            "paired": True,
            "node": _node_snapshot(),
            "client_caps_ack": caps,
        }

    @app.get("/nadia/client/bootstrap")
    async def nadia_client_bootstrap(request: Request) -> dict[str, Any]:
        """Single-round-trip bootstrap for Tauri Desktop & Capacitor Mobile thin clients."""
        caps = parse_client_caps(request.headers.get("x-nadia-client-caps"))
        pr = load_ui_prefs()
        safe_prefs = {
            "mascot_id": pr.mascot_id,
            "theme_id": pr.theme_id,
            "accessory": pr.accessory,
            "persona_name": pr.persona_name,
            "ui_mode": pr.ui_mode,
            "ui_tier": pr.ui_tier,
            "voice_id": pr.voice_id,
            "voice_gender": pr.voice_gender,
            "voice_speed": pr.voice_speed,
        }
        return {
            "ok": True,
            "node": _node_snapshot(),
            "client_caps_ack": caps,
            "prefs": safe_prefs,
            "endpoints": {
                "chat": "/v1/chat/completions",
                "pair_verify": "/nadia/pair/verify",
                "ha_action": "/nadia/ui/ha/action",
                "learned_memory": "/nadia/ui/learned-memory",
                "web_cache": "/nadia/ui/web-cache",
                "hibernate": "/nadia/hibernate",
            },
        }
