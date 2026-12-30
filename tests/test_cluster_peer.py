"""Unit tests for Phase 6B (Cascadia) LAN peer-pooling & Mode 2 RPC flag."""

from __future__ import annotations

from pathlib import Path

import anyio
import httpx
import pytest
from nadia_profiler import StorageClass, simulate_profile

from nadia.catalog.recommender import find_model
from nadia.cluster import (
    PeerCoordinator,
    PeerRegistry,
    load_or_create_cluster_token,
    validate_peer_url,
    verify_cluster_token,
)
from nadia.deploy.planner import create_deployment_plan
from nadia.server.app import create_app


def test_validate_peer_url_and_cluster_token(monkeypatch, tmp_path: Path) -> None:
    assert validate_peer_url("http://192.168.1.50:8095/") == "http://192.168.1.50:8095"
    for bad in (
        "http://169.254.169.254/latest",
        "http://0.0.0.0:8095",
        "ftp://192.168.1.10:21",
        "http://[fe80::1]:8095",
    ):
        with pytest.raises(ValueError):
            validate_peer_url(bad)

    monkeypatch.delenv("NADIA_CLUSTER_TOKEN", raising=False)
    tok = load_or_create_cluster_token(state_dir=tmp_path)
    assert verify_cluster_token(tok, tok) is True
    assert verify_cluster_token("wrong", tok) is False


def test_peer_coordinator_offload_and_circuit_breaker_fallback(tmp_path: Path) -> None:
    reg = PeerRegistry(state_dir=tmp_path)
    node = reg.add_peer("http://192.168.1.77:8095", name="Office Node")

    # Successful remote offload.
    def _ok_handler(req: httpx.Request) -> httpx.Response:
        assert req.headers.get("X-NADIA-Peer-Token") == "secret-tok"
        return httpx.Response(200, json={"choices": [{"message": {"content": "from-peer"}}]})

    coord = PeerCoordinator(
        reg, token="secret-tok", transport=httpx.MockTransport(_ok_handler)
    )
    resp, via = coord.forward_chat(
        {"messages": [{"role": "user", "content": "hi"}]},
        local_fallback=lambda: {"choices": [{"message": {"content": "from-local"}}]},
    )
    assert via == f"peer:{node.peer_id}"
    assert resp["choices"][0]["message"]["content"] == "from-peer"

    # Peer disconnects -> transparent local fallback + circuit opens after threshold.
    def _fail_handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("peer down")

    coord_fail = PeerCoordinator(
        reg, token="secret-tok", transport=httpx.MockTransport(_fail_handler)
    )
    for _ in range(2):
        r_fb, via_fb = coord_fail.forward_chat(
            {"messages": [{"role": "user", "content": "hi"}]},
            local_fallback=lambda: {"choices": [{"message": {"content": "from-local"}}]},
        )
        assert r_fb["choices"][0]["message"]["content"] == "from-local"
        assert via_fb.startswith("local_fallback:")

    assert coord_fail.select_peer() is None


def test_peer_endpoints_auth_and_mode2_rpc(tmp_path: Path) -> None:
    async def _run() -> None:
        profile = simulate_profile(8.0, StorageClass.NVME)
        app = create_app(
            profile=profile,
            kv_store_dir=tmp_path / "kv",
            cluster_token="cluster-secret-999",
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            assert (await client.get("/nadia/peer/info")).status_code == 401
            r_ok = await client.get(
                "/nadia/peer/info",
                headers={"X-NADIA-Peer-Token": "cluster-secret-999"},
            )
            assert r_ok.status_code == 200
            assert r_ok.json()["ram_tier"] == "8gb"

    anyio.run(_run)

    # Mode 2: planner forwards rpc_peers into llama-server --rpc flag.
    spec = find_model("llama-3.2-3b-q4")
    assert spec is not None
    plan = create_deployment_plan(
        model=spec,
        profile=simulate_profile(8.0, StorageClass.NVME),
        mode="serve",
        rpc_peers=["192.168.1.50:50052"],
    )
    assert "--rpc" in plan.command
    assert plan.command[plan.command.index("--rpc") + 1] == "192.168.1.50:50052"
