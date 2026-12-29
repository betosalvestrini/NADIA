"""Gateway routes for connected self-hosted services (Phase 7)."""

from __future__ import annotations

from typing import Any

import anyio
from fastapi import FastAPI, HTTPException, Request

from nadia.connectors.discovery import discover_service_endpoints, import_openapi_spec
from nadia.connectors.registry import sync_connectors_to_tool_manager
from nadia.connectors.runtime import test_connector
from nadia.connectors.schema import ConnectorWidgetSpec, ServiceConnectorManifest
from nadia.connectors.store import (
    BUILTIN_BLUEPRINTS,
    delete_connector,
    get_blueprint,
    get_connector,
    has_connector_secret,
    load_connectors,
    save_connector,
    set_connector_secret,
)


def _summary(m: ServiceConnectorManifest) -> dict[str, Any]:
    return m.public_summary(has_secret=has_connector_secret(m.auth, connector_id=m.id))


def register_connector_routes(app: FastAPI) -> None:
    sync_connectors_to_tool_manager()

    @app.get("/nadia/ui/connectors")
    async def connectors_list() -> dict[str, Any]:
        return {
            "connectors": [_summary(m) for m in load_connectors()],
            "blueprints": [
                {"id": k, "name": v["name"], "description": v["description"]}
                for k, v in BUILTIN_BLUEPRINTS.items()
            ],
        }

    @app.post("/nadia/ui/connectors")
    async def connectors_save(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        secret = str(body.pop("secret_value", "") or "")
        blueprint = str(body.pop("blueprint", "") or "")
        try:
            if blueprint:
                manifest = get_blueprint(
                    blueprint,
                    base_url=str(body.get("base_url") or "") or None,
                    allow_lan=bool(body.get("allow_lan", False)),
                )
                if manifest is None:
                    raise ValueError(f"Unknown blueprint '{blueprint}'.")
                if body.get("id"):
                    manifest = manifest.model_copy(update={"id": str(body["id"])})
            else:
                manifest = ServiceConnectorManifest.model_validate(body)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        save_connector(manifest)
        if secret:
            set_connector_secret(manifest.id, secret)
        sync_connectors_to_tool_manager()
        return {"status": "saved", "connector": _summary(manifest)}

    @app.post("/nadia/ui/connectors/discover")
    async def connectors_discover(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        service = str(body.get("service") or "").strip()
        if not service:
            raise HTTPException(status_code=400, detail="Provide 'service'.")
        res = await anyio.to_thread.run_sync(
            lambda: discover_service_endpoints(
                service,
                base_url=str(body.get("base_url") or ""),
                allow_lan=True if body.get("allow_lan") else None,
                probe_live=bool(body.get("probe_live", True)),
                save_draft=bool(body.get("save_draft", False)),
            )
        )
        res.pop("draft_manifest", None)
        res["endpoints"] = res["endpoints"][:120]
        return res

    @app.post("/nadia/ui/connectors/import-openapi")
    async def connectors_import(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        try:
            manifest, eps = import_openapi_spec(
                str(body.get("spec") or ""),
                service_id=str(body.get("id") or ""),
                base_url=str(body.get("base_url") or ""),
                allow_lan=bool(body.get("allow_lan", False)),
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        save_connector(manifest)
        return {"status": "draft", "endpoints": len(eps), "connector": _summary(manifest)}

    @app.post("/nadia/ui/connectors/{connector_id}/test")
    async def connectors_test(connector_id: str) -> dict[str, Any]:
        m = get_connector(connector_id)
        if m is None:
            raise HTTPException(status_code=404, detail="Connector not found.")
        try:
            return await anyio.to_thread.run_sync(lambda: test_connector(m))
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc

    @app.post("/nadia/ui/connectors/{connector_id}/toggle")
    async def connectors_toggle(connector_id: str, request: Request) -> dict[str, Any]:
        m = get_connector(connector_id)
        if m is None:
            raise HTTPException(status_code=404, detail="Connector not found.")
        body: dict[str, Any] = await request.json()
        changes = {k: bool(body[k]) for k in ("enabled", "allow_writes") if k in body}
        updated = m.model_copy(update=changes)
        save_connector(updated)
        sync_connectors_to_tool_manager()
        return {"status": "ok", "connector": _summary(updated)}

    @app.post("/nadia/ui/connectors/{connector_id}/secret")
    async def connectors_secret(connector_id: str, request: Request) -> dict[str, Any]:
        if get_connector(connector_id) is None:
            raise HTTPException(status_code=404, detail="Connector not found.")
        body: dict[str, Any] = await request.json()
        set_connector_secret(connector_id, str(body.get("secret_value") or ""))
        return {"status": "ok"}

    @app.post("/nadia/ui/connectors/{connector_id}/widget")
    async def connectors_widget(connector_id: str, request: Request) -> dict[str, Any]:
        m = get_connector(connector_id)
        if m is None:
            raise HTTPException(status_code=404, detail="Connector not found.")
        body: dict[str, Any] = await request.json()
        try:
            spec = ConnectorWidgetSpec.model_validate(body)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        updated = m.model_copy(update={"widget": spec})
        save_connector(updated)
        return {"status": "ok", "connector": _summary(updated)}

    @app.delete("/nadia/ui/connectors/{connector_id}")
    async def connectors_delete(connector_id: str) -> dict[str, Any]:
        if not delete_connector(connector_id):
            raise HTTPException(status_code=404, detail="Connector not found.")
        sync_connectors_to_tool_manager()
        return {"status": "deleted", "id": connector_id}

    @app.get("/nadia/ui/discover-lan")
    async def connectors_discover_lan() -> dict[str, Any]:
        from nadia.tools.lan_discovery import discover_lan_services

        found = await anyio.to_thread.run_sync(discover_lan_services)
        return {"count": len(found), "services": found}
