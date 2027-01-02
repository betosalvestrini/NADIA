"""Tests for hardware + model-aware optimal context window sizing."""

from __future__ import annotations

from nadia_profiler import HardwareProfile, RamTier, SimdCapabilities, StorageClass

from nadia.catalog.recommender import compute_optimal_context, find_model
from nadia.deploy.planner import create_deployment_plan


def _make_profile(total_gb: float, avail_gb: float, tier: RamTier) -> HardwareProfile:
    return HardwareProfile(
        os_name="windows",
        arch="arm64",
        cpu_model="Snapdragon X Plus",
        physical_cores=8,
        logical_cores=8,
        total_ram_gb=total_gb,
        available_ram_gb=avail_gb,
        ram_tier=tier,
        memory_channels=2,
        est_bandwidth_gbps=52.7,
        storage_class=StorageClass.NVME,
        free_disk_gb=120.0,
        simd=SimdCapabilities(neon=True, dotprod=True),
    )


def test_compute_optimal_context_scales_by_tier_and_model() -> None:
    p4 = _make_profile(4.0, 2.2, RamTier.TIER_4GB)
    p8 = _make_profile(8.0, 4.5, RamTier.TIER_8GB)
    p16 = _make_profile(15.6, 8.0, RamTier.TIER_12_16GB)
    p32 = _make_profile(32.0, 20.0, RamTier.TIER_16GB_PLUS)

    m1b = find_model("llama-3.2-1b-q4")
    m_e2b = find_model("gemma-4-e2b")
    m_olmoe = find_model("olmoe-1b-7b-q4")
    m_qnn = find_model("qwen2.5-1.5b-qnn")
    m_8b = find_model("qwen3-8b-q4")
    m_30b = find_model("qwen3-30b-a3b-q2")
    assert all(x is not None for x in (m1b, m_e2b, m_olmoe, m_qnn, m_8b, m_30b))

    # Small dense 1B model scales smoothly 4k -> 8k -> 64k/128k with q4_0 KV
    assert compute_optimal_context(m1b, p4)[0] == 4096
    assert compute_optimal_context(m1b, p4)[1] == "q4_0"
    assert compute_optimal_context(m1b, p8)[0] == 8192
    assert compute_optimal_context(m1b, p16)[0] >= 65536
    assert compute_optimal_context(m1b, p32)[0] == 131072

    # Tight 4 GB host caps larger model safely at 2048; 16 GB unlocks >32K for E2B
    assert compute_optimal_context(m_e2b, p4)[0] == 2048
    assert compute_optimal_context(m_e2b, p16)[0] >= 32768

    # OLMoE native max_context=4096 & f16 KV loop-prevention invariant preserved
    c_olmoe, kv_olmoe, _ = compute_optimal_context(m_olmoe, p32)
    assert c_olmoe == 4096
    assert kv_olmoe == "f16"

    # Compiled QNN binary stays capped at 4096
    c_qnn, kv_qnn, _ = compute_optimal_context(m_qnn, p32)
    assert c_qnn == 4096
    assert kv_qnn == "q8_0"

    # Heavy 8B / 30B MoE models stay conservative on 16 GB host
    assert compute_optimal_context(m_8b, p16)[0] == 8192
    assert compute_optimal_context(m_30b, p16)[0] == 4096


def test_planner_uses_optimal_context_and_respects_override(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    p16 = _make_profile(15.6, 8.0, RamTier.TIER_12_16GB)
    m_e2b = find_model("gemma-4-e2b")
    assert m_e2b is not None

    plan_auto = create_deployment_plan(model=m_e2b, profile=p16)
    assert plan_auto.ctx_tokens >= 32768
    assert plan_auto.kv_quant == "q4_0"

    plan_ov = create_deployment_plan(model=m_e2b, profile=p16, ctx_override=4096, kv_quant="q8_0")
    assert plan_ov.ctx_tokens == 4096
    assert plan_ov.kv_quant == "q8_0"


def test_compute_optimal_context_scales_to_1m_on_capable_hardware() -> None:
    from nadia_profiler import AcceleratorInfo, AcceleratorKind

    m_base = find_model("llama-3.2-3b-q4")
    assert m_base is not None
    m_1m = m_base.model_copy(
        update={"id": "demo-1m-small", "max_context": 1_048_576, "kv_mb_per_1k_f16": 20.0}
    )

    p4 = _make_profile(4.0, 2.2, RamTier.TIER_4GB)
    p8 = _make_profile(8.0, 4.5, RamTier.TIER_8GB)
    p16 = _make_profile(15.6, 10.0, RamTier.TIER_12_16GB)
    p32_gpu = _make_profile(32.0, 24.0, RamTier.TIER_32GB).model_copy(
        update={
            "accelerators": [
                AcceleratorInfo(
                    kind=AcceleratorKind.DISCRETE_GPU,
                    name="RTX 4090",
                    vendor="nvidia",
                    vram_gb=24.0,
                    compute_api="cuda",
                )
            ]
        }
    )
    p64 = _make_profile(64.0, 52.0, RamTier.TIER_64GB_PLUS)

    assert compute_optimal_context(m_1m, p4)[0] <= 4096
    assert compute_optimal_context(m_1m, p8)[0] <= 8192
    assert compute_optimal_context(m_1m, p16)[0] <= 262144
    assert compute_optimal_context(m_1m, p32_gpu)[0] == 1_048_576
    assert compute_optimal_context(m_1m, p64)[0] == 1_048_576


def test_qwen25_15b_family_guards_against_q4_kv_collapse() -> None:
    p16 = _make_profile(15.6, 8.0, RamTier.TIER_12_16GB)
    for mid in ("qwen2.5-1.5b-q4", "deepseek-r1-1.5b-q4"):
        spec = find_model(mid)
        assert spec is not None
        _ctx, kv, _ = compute_optimal_context(spec, p16)
        assert kv == "q8_0"

    llama1b = find_model("llama-3.2-1b-q4")
    assert llama1b is not None
    assert compute_optimal_context(llama1b, p16)[1] == "q4_0"


def test_planner_auto_offload_resolves_gpu_binary_for_dgpu(tmp_path) -> None:
    from nadia_compute import BackendManager
    from nadia_profiler import AcceleratorInfo, AcceleratorKind

    cpu_dir = tmp_path / "bin" / "ik_llama"
    gpu_dir = tmp_path / "bin" / "ik_llama_vulkan"
    cpu_dir.mkdir(parents=True)
    gpu_dir.mkdir(parents=True)
    (cpu_dir / "llama-server.exe").write_bytes(b"")
    (gpu_dir / "llama-server.exe").write_bytes(b"")
    (cpu_dir / "llama-server").write_bytes(b"")
    (gpu_dir / "llama-server").write_bytes(b"")

    mgr = BackendManager(nadia_home=tmp_path)
    p_dgpu = _make_profile(32.0, 24.0, RamTier.TIER_32GB).model_copy(
        update={
            "accelerators": [
                AcceleratorInfo(
                    kind=AcceleratorKind.DISCRETE_GPU,
                    name="RX 7600",
                    vendor="amd",
                    vram_gb=8.0,
                    compute_api="vulkan",
                )
            ]
        }
    )
    spec = find_model("llama-3.2-3b-q4")
    assert spec is not None
    plan = create_deployment_plan(
        model=spec,
        profile=p_dgpu,
        backend_manager=mgr,
        offload="auto",
    )
    assert plan.gpu_layers > 0
    assert plan.binary_path is not None
    assert "ik_llama_vulkan" in plan.binary_path
