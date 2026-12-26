"""Tests for deployment planning, backend adapters, and falsifiability gates."""

from __future__ import annotations

from pathlib import Path

from nadia.backends.bitnet import BitNetAdapter
from nadia.backends.ik_llama import IkLlamaAdapter
from nadia.backends.manager import BackendManager
from nadia.backends.openset import OpensetAdapter
from nadia.bench.runner import evaluate_falsifiability_gates
from nadia.catalog.recommender import find_model
from nadia.deploy.planner import create_deployment_plan
from nadia.hardware.models import AcceleratorInfo, AcceleratorKind, StorageClass
from nadia.hardware.probe import simulate_profile


def test_ik_llama_cmake_flags_avx512_and_vulkan() -> None:
    profile = simulate_profile(
        ram_gb=16,
        storage=StorageClass.NVME,
        channels=2,
        simd_level="avx512",
        accelerators=[AcceleratorInfo(kind=AcceleratorKind.VULKAN_IGPU, name="Intel Iris Xe")],
    )
    adapter = IkLlamaAdapter()
    configure, build = adapter.cmake_build_commands(profile, Path("/src/ik_llama"))
    assert "-DGGML_NATIVE=ON" in configure
    assert "-DHAVE_FANCY_SIMD=ON" in configure
    assert "-DGGML_VULKAN=ON" in configure
    assert "--config" in build and "Release" in build


def test_ik_llama_dense_and_moe_server_commands(tmp_path: Path) -> None:
    profile = simulate_profile(ram_gb=16, storage=StorageClass.NVME, channels=2)
    manager = BackendManager(nadia_home=tmp_path)

    qwen = find_model("qwen3-8b-q4")
    assert qwen is not None
    dense_plan = create_deployment_plan(qwen, profile, backend_manager=manager, mode="serve")
    assert "-fa" in dense_plan.command
    assert "-ctk" in dense_plan.command and "q8_0" in dense_plan.command
    assert "--reasoning-budget" in dense_plan.command and "0" in dense_plan.command
    assert dense_plan.env.get("OMP_PROC_BIND") == "spread"

    moe = find_model("qwen3-30b-a3b")
    assert moe is not None
    moe_plan = create_deployment_plan(moe, profile, backend_manager=manager, mode="serve")
    assert "--moe-cache-cpu-share" in moe_plan.command
    assert "--mlock" in moe_plan.command


def test_bitnet_and_openset_adapters(tmp_path: Path) -> None:
    profile = simulate_profile(ram_gb=4, storage=StorageClass.SATA_SSD, channels=2)
    manager = BackendManager(nadia_home=tmp_path)

    bitnet_model = find_model("bitnet-b1.58-2b4t")
    assert bitnet_model is not None
    bplan = create_deployment_plan(bitnet_model, profile, backend_manager=manager, mode="serve")
    assert bplan.backend == "bitnet"
    assert BitNetAdapter.binary_names[0] in bplan.command[0]

    bonsai = find_model("bonsai-2-9b")
    assert bonsai is not None
    oplan = create_deployment_plan(bonsai, profile, backend_manager=manager, mode="serve")
    assert oplan.backend == "openset"
    assert "--kv6" in oplan.command
    assert OpensetAdapter.binary_names[0] in oplan.command[0]


def test_falsifiability_gate_scoring() -> None:
    ok = evaluate_falsifiability_gates(
        model_id="bitnet-b1.58-2b4t",
        tok_per_sec=18.5,
        peak_rss_gb=0.9,
        budget_gb=2.0,
        swap_delta_mb=0.0,
    )
    assert ok.overall_pass is True
    assert ok.notes == []

    fail = evaluate_falsifiability_gates(
        model_id="too-big",
        tok_per_sec=3.2,
        peak_rss_gb=3.1,
        budget_gb=2.0,
        swap_delta_mb=512.0,
    )
    assert fail.overall_pass is False
    assert fail.passed_speed_floor is False
    assert fail.passed_memory_budget is False
    assert fail.passed_zero_swap is False
    assert len(fail.notes) == 3
