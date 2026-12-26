"""Unit tests for Phase 3: MoE catalog entries, moe-hybrid planning, and MoE telemetry."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

from nadia_profiler import AcceleratorInfo, AcceleratorKind, StorageClass, simulate_profile

from nadia.catalog.recommender import find_model
from nadia.deploy.planner import create_deployment_plan
from nadia.server.app import create_app


def _get_endpoint(fastapi_app, path: str, method: str = "GET"):
    for route in fastapi_app.routes:
        if getattr(route, "path", None) == path and method in getattr(route, "methods", set()):
            return route.endpoint
    raise AssertionError(f"Route {method} {path} not found")


def test_phase3_moe_catalog_entries_and_hybrid_plan(tmp_path: Path) -> None:
    from nadia_compute import BackendManager

    generic_dir = tmp_path / "generic_home" / "bin" / "ik_llama_vulkan"
    generic_dir.mkdir(parents=True)
    (generic_dir / "llama-server.exe").write_bytes(b"")
    mgr = BackendManager(nadia_home=tmp_path / "generic_home")

    olmoe = find_model("olmoe-1b-7b-q4")
    qwen30 = find_model("qwen3-30b-a3b-q2")
    assert olmoe is not None and olmoe.requires_moe_streaming is True
    assert qwen30 is not None and qwen30.requires_moe_streaming is True
    assert qwen30.disk_gb < 11.0

    profile = simulate_profile(
        ram_gb=16.0,
        storage=StorageClass.SATA_SSD,
        channels=2,
        accelerators=[AcceleratorInfo(kind=AcceleratorKind.VULKAN_IGPU, name="Adreno X1-45")],
    )
    plan = create_deployment_plan(
        model=qwen30,
        profile=profile,
        backend_manager=mgr,
        offload="moe-hybrid",
        model_path=tmp_path / "qwen3-30b.gguf",
    )
    assert plan.offload_mode == "mixed"
    assert plan.gpu_layers == 99
    assert "--cpu-moe" in plan.command
    assert "-ub" in plan.command and "256" in plan.command
    assert "--moe-cache-mib" in plan.command


def test_gateway_moe_telemetry_endpoint() -> None:
    qwen30 = find_model("qwen3-30b-a3b-q2")
    assert qwen30 is not None
    profile = simulate_profile(ram_gb=16.0, storage=StorageClass.SATA_SSD, channels=2)
    plan = create_deployment_plan(qwen30, profile, offload="cpu")
    fastapi_app = create_app(plan=plan, profile=profile, backend_pid=os.getpid())

    moe_ep = _get_endpoint(fastapi_app, "/nadia/moe-telemetry", "GET")
    tel_ep = _get_endpoint(fastapi_app, "/nadia/telemetry", "GET")

    async def _run() -> None:
        moe = await moe_ep()
        assert moe["is_moe"] is True
        assert moe["storage_class"] == "sata_ssd"
        assert moe["backend_pid"] == os.getpid()
        assert moe["storage_pressure"] in {"ok", "elevated", "throttled"}

        tel = await tel_ep()
        assert "moe_telemetry" in tel
        assert tel["moe_telemetry"]["storage_class"] == "sata_ssd"

    asyncio.run(_run())


def test_phase3_opencl_adreno_moe_guard_and_tuning(tmp_path: Path) -> None:
    from nadia_compute import BackendManager

    ocl_dir = tmp_path / "nadia_home" / "bin" / "ik_llama_opencl_adreno"
    ocl_dir.mkdir(parents=True)
    (ocl_dir / "llama-server.exe").write_bytes(b"")
    mgr = BackendManager(nadia_home=tmp_path / "nadia_home")

    profile = simulate_profile(
        ram_gb=16.0,
        storage=StorageClass.SATA_SSD,
        channels=2,
        accelerators=[AcceleratorInfo(kind=AcceleratorKind.VULKAN_IGPU, name="Adreno X1-45")],
    )

    qwen30 = find_model("qwen3-30b-a3b-q2")
    olmoe = find_model("olmoe-1b-7b-q4")
    assert qwen30 is not None and olmoe is not None

    plan_q30 = create_deployment_plan(
        model=qwen30,
        profile=profile,
        backend_manager=mgr,
        offload="moe-hybrid",
        model_path=tmp_path / "qwen3-30b.gguf",
    )
    assert plan_q30.gpu_layers == 8
    assert "--cpu-moe" in plan_q30.command
    assert "--moe-cache-mib" not in plan_q30.command
    assert "--moe-cache-cpu-share" not in plan_q30.command
    assert any("repack.cpp:190/2092" in w for w in plan_q30.warnings)

    plan_olmoe = create_deployment_plan(
        model=olmoe,
        profile=profile,
        backend_manager=mgr,
        offload="moe-hybrid",
        model_path=tmp_path / "olmoe.gguf",
    )
    assert plan_olmoe.kv_quant == "f16"
    assert "-ctk" in plan_olmoe.command and "f16" in plan_olmoe.command
    assert "--cpu-moe" in plan_olmoe.command
    assert "--moe-cache-mib" not in plan_olmoe.command
    assert any("repack.cpp:190/2092" in w for w in plan_olmoe.warnings)
