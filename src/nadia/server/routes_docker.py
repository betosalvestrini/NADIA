"""Gateway routes for Phase 11 Guided Docker Service Launcher, Monitor & Exposure Advisor."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import anyio
from fastapi import FastAPI, HTTPException, Request
from nadia_profiler import HardwareProfile

from nadia.docker_ops import (
    DOCKER_SERVICE_CATALOG,
    build_network_exposure_guide,
    check_host_fit,
    default_stacks_dir,
    get_container_logs,
    get_service_blueprint,
    list_containers,
    manage_docker_target,
    write_compose_draft,
)


def register_docker_routes(
    app: FastAPI,
    *,
    host_profile: HardwareProfile,
    nadia_home: Path | None = None,
) -> None:
    """Register /nadia/ui/docker/* endpoints."""

    @app.get("/nadia/ui/docker/catalog")
    async def ui_docker_catalog() -> dict[str, Any]:
        items = [
            {**svc.model_dump(mode="json"), "fit": check_host_fit(svc, host_profile)}
            for svc in DOCKER_SERVICE_CATALOG
        ]
        return {"count": len(items), "services": items}

    @app.get("/nadia/ui/docker/containers")
    async def ui_docker_containers() -> dict[str, Any]:
        return await anyio.to_thread.run_sync(lambda: list_containers(all_containers=True))

    @app.get("/nadia/ui/docker/containers/{container_id}/logs")
    async def ui_docker_logs(container_id: str, tail: int = 80) -> dict[str, Any]:
        return await anyio.to_thread.run_sync(
            lambda: get_container_logs(container_id, tail=tail)
        )

    @app.post("/nadia/ui/docker/draft")
    async def ui_docker_draft(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        svc_id = str(body.get("service_id") or "").strip().lower()
        bind_host = str(body.get("bind_host") or "127.0.0.1").strip() or "127.0.0.1"
        host_port = int(body["host_port"]) if body.get("host_port") else None
        svc = get_service_blueprint(svc_id)
        if svc is None:
            raise HTTPException(status_code=404, detail=f"Unknown Docker service: {svc_id}")
        path = write_compose_draft(
            svc, nadia_home=nadia_home, bind_host=bind_host, host_port=host_port
        )
        return {
            "status": "drafted",
            "service_id": svc.id,
            "compose_path": str(path),
            "content": path.read_text(encoding="utf-8"),
            "manual_setup_steps": svc.manual_setup_steps,
        }

    @app.post("/nadia/ui/docker/action")
    async def ui_docker_action(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        action = str(body.get("action") or "").strip().lower()
        target = str(body.get("target") or "").strip()
        confirm = bool(body.get("confirm", False))
        auto_draft = bool(body.get("auto_draft", False))
        if not confirm:
            return {
                "ok": False,
                "confirmation_required": True,
                "message": f"Confirm running docker {action} on '{target}' before proceeding.",
            }
        auto_drafted = False
        compose_path: str | None = None
        if action == "up" and auto_draft:
            existing_compose = default_stacks_dir(nadia_home) / target / "docker-compose.yml"
            if not existing_compose.is_file():
                svc = get_service_blueprint(target)
                if svc is not None:
                    drafted = write_compose_draft(svc, nadia_home=nadia_home)
                    auto_drafted = True
                    compose_path = str(drafted)
            else:
                compose_path = str(existing_compose)
        res = await anyio.to_thread.run_sync(
            lambda: manage_docker_target(action, target, nadia_home=nadia_home)
        )
        if auto_drafted:
            res["auto_drafted"] = True
        if compose_path:
            res["compose_path"] = compose_path
        return res

    @app.get("/nadia/ui/docker/exposure-guide")
    async def ui_docker_exposure(service: str = "homeassistant", port: int = 0) -> dict[str, Any]:
        return build_network_exposure_guide(service, port=port or None)
