"""Phase 6B (Cascadia): FastAPI endpoints for authorized LAN peer-pooling."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

import httpx
import psutil
from fastapi import FastAPI, HTTPException, Request
from nadia_profiler import HardwareProfile

from nadia.cluster.auth import verify_cluster_token
from nadia.cluster.registry import PeerRegistry
from nadia.cluster.schema import ClusterConfig

_MAX_PEER_PAYLOAD = ClusterConfig().max_payload_bytes


def register_cluster_routes(
    app: FastAPI,
    *,
    host_profile: HardwareProfile,
    cluster_token: str | None = None,
    runtime_ctx: dict[str, Any] | None = None,
    registry: PeerRegistry | None = None,
    local_chat_handler: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> None:
    """Attach `/nadia/peer/*` and `/nadia/cluster/*` endpoints."""
    peer_reg = registry if registry is not None else PeerRegistry()

    def _check_peer_auth(request: Request) -> None:
        if not cluster_token:
            return
        auth_hdr = request.headers.get("authorization") or ""
        provided = (
            auth_hdr[7:].strip()
            if auth_hdr.lower().startswith("bearer ")
            else (request.headers.get("x-nadia-peer-token") or "").strip()
        )
        if not verify_cluster_token(provided, cluster_token):
            raise HTTPException(status_code=401, detail="Invalid or missing peer cluster token.")

    @app.get("/nadia/peer/info")
    async def peer_info(request: Request) -> dict[str, Any]:
        _check_peer_auth(request)
        vm = psutil.virtual_memory()
        cur_plan = (runtime_ctx or {}).get("plan")
        return {
            "node_id": os.environ.get("COMPUTERNAME") or os.environ.get("HOSTNAME") or "nadia-node",
            "os_name": host_profile.os_name,
            "ram_tier": host_profile.ram_tier.value,
            "available_ram_gb": round(vm.available / (1024**3), 2),
            "active_model": cur_plan.model.id if cur_plan is not None else None,
            "supports_rpc": bool(cur_plan is None or cur_plan.backend == "ik_llama"),
        }

    @app.post("/nadia/peer/chat")
    async def peer_chat(request: Request) -> dict[str, Any]:
        _check_peer_auth(request)
        raw = await request.body()
        if len(raw) > _MAX_PEER_PAYLOAD:
            raise HTTPException(status_code=413, detail="Peer request exceeds payload cap.")
        body: dict[str, Any] = await request.json()
        if local_chat_handler is not None:
            return local_chat_handler(body)
        cur_upstream = (runtime_ctx or {}).get("upstream_url")
        if not cur_upstream:
            raise HTTPException(status_code=503, detail="No active backend on peer node.")
        target = f"{str(cur_upstream).rstrip('/')}/v1/chat/completions"
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(target, json=body)
            resp.raise_for_status()
            return resp.json()

    @app.get("/nadia/cluster/status")
    async def cluster_status() -> dict[str, Any]:
        peers = [p.model_dump(mode="json") for p in peer_reg.list_peers()]
        return {"peer_count": len(peers), "peers": peers}

    @app.post("/nadia/cluster/join")
    async def cluster_join(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        base_url = str(body.get("base_url") or "").strip()
        name = str(body.get("name") or "").strip()
        if not base_url:
            raise HTTPException(status_code=400, detail="Provide 'base_url'.")
        try:
            node = peer_reg.add_peer(base_url, name=name)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"status": "paired", "peer": node.model_dump(mode="json")}

    @app.delete("/nadia/cluster/peers/{peer_id}")
    async def cluster_remove(peer_id: str) -> dict[str, Any]:
        ok = peer_reg.remove_peer(peer_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Peer '{peer_id}' not found.")
        return {"status": "removed", "peer_id": peer_id}
