"""Gateway routes for Phase 9 MCP server management."""

from __future__ import annotations

from typing import Any

import anyio
from fastapi import FastAPI, HTTPException, Request

from nadia.mcp.client import list_mcp_tools, mount_mcp_tools
from nadia.mcp.schema import (
    McpServerConfig,
    load_mcp_servers,
    remove_mcp_server,
    save_mcp_server,
)


def register_mcp_routes(app: FastAPI) -> None:
    """Register /nadia/ui/mcp CRUD & probe routes."""

    @app.get("/nadia/ui/mcp")
    async def ui_mcp_list() -> dict[str, Any]:
        items = [s.model_dump(mode="json") for s in load_mcp_servers()]
        return {"count": len(items), "servers": items}

    @app.post("/nadia/ui/mcp")
    async def ui_mcp_save(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        try:
            cfg = McpServerConfig.model_validate(body)
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"Invalid MCP server config: {exc}"
            ) from exc
        save_mcp_server(cfg)
        return {"status": "saved", "server": cfg.model_dump(mode="json")}

    @app.post("/nadia/ui/mcp/{server_id}/test")
    async def ui_mcp_test(server_id: str) -> dict[str, Any]:
        cfg = next((s for s in load_mcp_servers() if s.id == server_id), None)
        if cfg is None:
            raise HTTPException(status_code=404, detail=f"MCP server not found: {server_id}")
        try:
            tools = await anyio.to_thread.run_sync(lambda: list_mcp_tools(cfg))
            mounted = mount_mcp_tools(cfg, tools) if cfg.enabled else []
        except Exception as exc:
            return {"ok": False, "server": server_id, "error": str(exc)[:240], "tools": []}
        return {"ok": True, "server": server_id, "tools": tools, "mounted": mounted}

    @app.delete("/nadia/ui/mcp/{server_id}")
    async def ui_mcp_delete(server_id: str) -> dict[str, Any]:
        if not remove_mcp_server(server_id):
            raise HTTPException(status_code=404, detail=f"MCP server not found: {server_id}")
        return {"status": "deleted", "id": server_id}
