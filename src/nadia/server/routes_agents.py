"""Gateway routes for Phase 10 Independent Persona Agents, schedules & Mobile LAN PWA."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from nadia.agents.scheduler import (
    add_agent_schedule,
    list_all_schedules,
    remove_agent_schedule,
)
from nadia.agents.schema import AgentManifest, AgentSchedule
from nadia.agents.store import (
    clone_agent,
    delete_agent,
    get_agent,
    list_agents,
    save_agent,
)

_STATIC_DIR = Path(__file__).resolve().parent.parent / "ui" / "static"


def register_agents_routes(app: FastAPI, *, nadia_home: Path | None = None) -> None:
    """Register /nadia/ui/agents*, /nadia/ui/schedules*, and PWA manifest/sw routes."""

    @app.get("/ui/manifest.json", include_in_schema=False)
    async def ui_pwa_manifest() -> FileResponse:
        return FileResponse(_STATIC_DIR / "manifest.json", media_type="application/manifest+json")

    @app.get("/ui/sw.js", include_in_schema=False)
    async def ui_pwa_sw() -> FileResponse:
        return FileResponse(_STATIC_DIR / "sw.js", media_type="application/javascript")

    @app.get("/nadia/ui/agents")
    async def ui_agents_list() -> dict[str, Any]:
        items = [a.model_dump(mode="json") for a in list_agents(nadia_home)]
        return {"count": len(items), "agents": items}

    @app.get("/nadia/ui/agents/catalog")
    async def ui_agents_catalog(group: str = "") -> dict[str, Any]:
        from nadia.agents.catalog import catalog_status_payload

        return catalog_status_payload(group=group or None, nadia_home=nadia_home)

    @app.post("/nadia/ui/agents/catalog/{agent_id}/install")
    async def ui_agents_catalog_install(agent_id: str, request: Request) -> dict[str, Any]:
        from nadia.agents.catalog import install_prebuilt_agent

        include_side = True
        try:
            body: dict[str, Any] = await request.json()
            include_side = bool(body.get("include_side_agents", True))
        except Exception:
            include_side = True
        try:
            installed = install_prebuilt_agent(
                agent_id,
                include_side_agents=include_side,
                nadia_home=nadia_home,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            "status": "installed",
            "count": len(installed),
            "installed": [a.model_dump(mode="json") for a in installed],
        }

    @app.post("/nadia/ui/agents")
    async def ui_agents_create(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        try:
            manifest = AgentManifest.model_validate(body)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid agent manifest: {exc}") from exc
        save_agent(manifest, nadia_home=nadia_home)
        return {"status": "saved", "agent": manifest.model_dump(mode="json")}

    @app.get("/nadia/ui/agents/{agent_id}")
    async def ui_agents_get(agent_id: str) -> dict[str, Any]:
        agent = get_agent(agent_id, nadia_home=nadia_home)
        if agent is None:
            raise HTTPException(status_code=404, detail=f"Agent not found: {agent_id}")
        return {"agent": agent.model_dump(mode="json")}

    @app.put("/nadia/ui/agents/{agent_id}")
    async def ui_agents_update(agent_id: str, request: Request) -> dict[str, Any]:
        existing = get_agent(agent_id, nadia_home=nadia_home)
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Agent not found: {agent_id}")
        body: dict[str, Any] = await request.json()
        merged = {**existing.model_dump(mode="json"), **body, "id": existing.id}
        try:
            updated = AgentManifest.model_validate(merged)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid agent update: {exc}") from exc
        save_agent(updated, nadia_home=nadia_home)
        return {"status": "updated", "agent": updated.model_dump(mode="json")}

    @app.delete("/nadia/ui/agents/{agent_id}")
    async def ui_agents_delete(agent_id: str) -> dict[str, Any]:
        if not delete_agent(agent_id, nadia_home=nadia_home):
            raise HTTPException(status_code=404, detail=f"Agent not found: {agent_id}")
        return {"status": "deleted", "id": agent_id}

    @app.post("/nadia/ui/agents/{agent_id}/clone")
    async def ui_agents_clone(agent_id: str, request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        new_id = str(body.get("new_id") or f"{agent_id}-copy").strip().lower()
        new_name = str(body.get("new_name") or "").strip()
        try:
            cloned = clone_agent(agent_id, new_id, new_name=new_name, nadia_home=nadia_home)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"status": "cloned", "agent": cloned.model_dump(mode="json")}

    @app.post("/nadia/ui/agents/{agent_id}/toggle")
    async def ui_agents_toggle(agent_id: str) -> dict[str, Any]:
        existing = get_agent(agent_id, nadia_home=nadia_home)
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Agent not found: {agent_id}")
        updated = save_agent(
            existing.model_copy(update={"enabled": not existing.enabled}), nadia_home=nadia_home
        )
        return {"status": "ok", "id": updated.id, "enabled": updated.enabled}

    @app.get("/nadia/ui/schedules")
    async def ui_schedules_list() -> dict[str, Any]:
        items = list_all_schedules(nadia_home=nadia_home)
        return {"count": len(items), "schedules": items}

    @app.post("/nadia/ui/schedules")
    async def ui_schedules_add(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        agent_id = str(body.get("agent_id") or "").strip().lower()
        try:
            sch = AgentSchedule.model_validate(
                {
                    "id": body.get("id") or "routine",
                    "label": body.get("label") or body.get("id") or "Routine",
                    "schedule": body.get("schedule") or "daily:07:30",
                    "prompt": body.get("prompt") or "",
                    "enabled": bool(body.get("enabled", True)),
                }
            )
            add_agent_schedule(agent_id, sch, nadia_home=nadia_home)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid schedule: {exc}") from exc
        return {"status": "saved", "agent_id": agent_id, "schedule": sch.model_dump(mode="json")}

    @app.delete("/nadia/ui/schedules/{agent_id}/{schedule_id}")
    async def ui_schedules_delete(agent_id: str, schedule_id: str) -> dict[str, Any]:
        if not remove_agent_schedule(agent_id, schedule_id, nadia_home=nadia_home):
            raise HTTPException(status_code=404, detail="Schedule not found.")
        return {"status": "deleted", "agent_id": agent_id, "schedule_id": schedule_id}
