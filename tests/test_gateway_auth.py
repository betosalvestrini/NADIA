"""Tests for gateway non-loopback Bearer auth middleware and 32GB/64GB+ planner cache sizing."""

from __future__ import annotations

from pathlib import Path

import anyio
import httpx
from nadia_profiler import StorageClass, compute_memory_budget, simulate_profile

from nadia.catalog.recommender import find_model
from nadia.deploy.planner import create_deployment_plan
from nadia.server.app import create_app
from nadia.server.auth import is_loopback_host, load_or_create_gateway_token


def test_is_loopback_host() -> None:
    assert is_loopback_host("127.0.0.1") is True
    assert is_loopback_host("127.0.1.1") is True
    assert is_loopback_host("::1") is True
    assert is_loopback_host("localhost") is True
    assert is_loopback_host("0.0.0.0") is False
    assert is_loopback_host("::") is False
    assert is_loopback_host("192.168.1.48") is False


def test_load_or_create_gateway_token(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("NADIA_API_KEY", raising=False)
    tok1 = load_or_create_gateway_token(state_dir=tmp_path)
    tok2 = load_or_create_gateway_token(state_dir=tmp_path)
    assert len(tok1) >= 24
    assert tok1 == tok2
    assert (tmp_path / "gateway_auth.json").is_file()

    monkeypatch.setenv("NADIA_API_KEY", "override-secret-token")
    assert load_or_create_gateway_token(state_dir=tmp_path) == "override-secret-token"


def test_gateway_auth_middleware_enforced_when_api_key_set(tmp_path: Path) -> None:
    async def _run() -> None:
        profile = simulate_profile(8.0, storage=StorageClass.NVME)
        app_unauth = create_app(profile=profile, kv_store_dir=tmp_path / "kv1")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_unauth), base_url="http://test"
        ) as client:
            assert (await client.get("/health")).status_code == 200
            assert (await client.get("/v1/models")).status_code == 200

        token = "my-lan-secret-token-123456"
        app_auth = create_app(profile=profile, kv_store_dir=tmp_path / "kv2", api_key=token)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_auth), base_url="http://test"
        ) as client:
            # /health and /ui shell remain accessible.
            assert (await client.get("/health")).status_code == 200
            assert (await client.get("/ui")).status_code == 200

            # API routes reject missing or wrong token.
            assert (await client.get("/v1/models")).status_code == 401
            assert (
                await client.get(
                    "/nadia/telemetry", headers={"Authorization": "Bearer wrong-token"}
                )
            ).status_code == 401

            # Valid Bearer or X-NADIA-Token succeeds.
            assert (
                await client.get("/v1/models", headers={"Authorization": f"Bearer {token}"})
            ).status_code == 200
            assert (
                await client.get("/nadia/telemetry", headers={"X-NADIA-Token": token})
            ).status_code == 200

    anyio.run(_run)


def test_planner_cache_ram_mib_32gb_and_64gb() -> None:
    spec = find_model("llama-3.2-3b-q4")
    assert spec is not None

    for ram_gb, expected in ((32.0, "2048"), (64.0, "4096")):
        profile = simulate_profile(ram_gb, storage=StorageClass.NVME)
        budget = compute_memory_budget(profile)
        plan = create_deployment_plan(model=spec, profile=profile, budget=budget, mode="serve")
        assert "-cram" in plan.command
        idx = plan.command.index("-cram")
        assert plan.command[idx + 1] == expected
