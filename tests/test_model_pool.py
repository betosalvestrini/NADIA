"""Unit tests for Phase 6A multi-model pool manager, LRU eviction, and auto-router."""

from __future__ import annotations

from pathlib import Path

import anyio
import httpx
import pytest
from nadia_profiler import StorageClass, simulate_profile

from nadia.deploy.pool import ModelPoolManager, is_multi_model_capable, parse_pool_spec
from nadia.server.app import create_app
from nadia.server.multi_model_router import resolve_pool_slot


def _fake_launcher(model_id: str, port: int, offload: str, ctx: int | None, kv: str | None) -> dict:
    return {
        "pid": 10000 + port,
        "backend": "ik_llama",
        "upstream_url": f"http://127.0.0.1:{port}",
        "ctx_tokens": ctx or 4096,
        "kv_quant": kv or "q8_0",
    }


def test_pool_capability_and_spec_parser() -> None:
    assert is_multi_model_capable(simulate_profile(8.0, StorageClass.NVME)) is False
    assert is_multi_model_capable(simulate_profile(16.0, StorageClass.NVME)) is False
    assert is_multi_model_capable(simulate_profile(32.0, StorageClass.NVME)) is True
    assert parse_pool_spec("gemma-4-e2b:general,qwen3-14b-q4:coding") == [
        ("gemma-4-e2b", "general"),
        ("qwen3-14b-q4", "coding"),
    ]
    with pytest.raises(ValueError, match="Invalid pool slot role"):
        parse_pool_spec("gemma-4-e2b:invalid")


def test_pool_lru_eviction_preserves_pinned_and_routes() -> None:
    big = simulate_profile(32.0, StorageClass.NVME)
    pool = ModelPoolManager(big, launcher=_fake_launcher)
    # Shrink budget so loading the 3rd slot (5.7 GB) forces LRU eviction of unpinned coding slot.
    pool.reservations.budget_gb = 9.0

    s_gen = pool.load_slot("llama-3.2-1b-q4", role="general", pinned=True)
    s_code = pool.load_slot("qwen3-4b-q4", role="coding", pinned=False)
    assert len(pool.list_slots()) == 2
    assert s_gen.port != s_code.port

    # Auto-router routes coding vs general prompts cleanly.
    picked_code, _ = resolve_pool_slot(
        pool,
        requested_model="auto",
        messages=[{"role": "user", "content": "Refactor src/app.py to fix this bug"}],
    )
    assert picked_code is not None and picked_code.slot_id == s_code.slot_id

    picked_gen, _ = resolve_pool_slot(
        pool,
        requested_model="auto",
        messages=[{"role": "user", "content": "Hello, what time is it?"}],
    )
    assert picked_gen is not None and picked_gen.slot_id == s_gen.slot_id

    # Loading another large slot evicts unpinned coding slot, keeping pinned general slot.
    s_reas = pool.load_slot("qwen3-8b-q4", role="reasoning", pinned=True)
    live_ids = {s.slot_id for s in pool.list_slots()}
    assert s_gen.slot_id in live_ids
    assert s_reas.slot_id in live_ids
    assert s_code.slot_id not in live_ids

    # Fallback routes coding prompt to general when coding slot is unloaded.
    fb, reason = resolve_pool_slot(
        pool,
        requested_model="auto",
        messages=[{"role": "user", "content": "Write a pytest unit test"}],
    )
    assert fb is not None and fb.slot_id == s_gen.slot_id
    assert "fallback_general" in reason

    # Only pinned slots remain -> loading another slot exceeding budget raises MemoryError.
    with pytest.raises(MemoryError):
        pool.load_slot("qwen3-8b-q4", role="custom")


def test_pool_gateway_endpoints(tmp_path: Path) -> None:
    async def _run() -> None:
        big = simulate_profile(32.0, StorageClass.NVME)
        pool = ModelPoolManager(big, launcher=_fake_launcher)
        app = create_app(profile=big, kv_store_dir=tmp_path / "kv", model_pool=pool)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            r_load = await client.post(
                "/nadia/models/pool/load",
                json={"model_id": "llama-3.2-1b-q4", "role": "general", "pinned": False},
            )
            assert r_load.status_code == 200
            sid = r_load.json()["slot"]["slot_id"]

            r_pin = await client.post(
                "/nadia/models/pool/pin", json={"slot_id": sid, "pinned": True}
            )
            assert r_pin.status_code == 200
            assert r_pin.json()["slot"]["pinned"] is True

            r_status = await client.get("/nadia/models/pool")
            assert r_status.status_code == 200
            assert r_status.json()["multi_model_capable"] is True
            assert len(r_status.json()["slots"]) == 1

            r_del = await client.delete(f"/nadia/models/pool/{sid}")
            assert r_del.status_code == 200
            assert len(pool.list_slots()) == 0

    anyio.run(_run)
