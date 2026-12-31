"""Phase 25 tests: Linux edge optimizations & Roadmap Phases 25-27."""

from __future__ import annotations

from pathlib import Path

from nadia_compute import BackendLaunchSpec, IkLlamaAdapter
from nadia_compute.adapters import ik_llama as ik_mod
from nadia_memory import plan_residency
from nadia_profiler import StorageClass, compute_memory_budget, simulate_profile
from nadia_profiler.governor import _parse_cpu_governor, _parse_zram_stat
from nadia_router import plan_dispatch

from nadia.catalog import find_model
from nadia.deploy.planner import create_deployment_plan


def test_planner_lazy_ple_tensors_gating(tmp_path: Path) -> None:
    fake_bin = tmp_path / "llama-server"
    fake_bin.write_bytes(b"")
    ik_mod._BINARY_HELP_CACHE[str(fake_bin)] = "--lazy-mode --load-mode"
    try:
        nvme_linux = simulate_profile(
            16, StorageClass.NVME, channels=2, os_name="linux"
        ).model_copy(update={"physical_cores": 6, "logical_cores": 12})
        hdd_linux = nvme_linux.model_copy(update={"storage_class": StorageClass.HDD})

        gemma_e2b = find_model("gemma-4-e2b")
        assert gemma_e2b is not None
        plan_nvme = create_deployment_plan(
            gemma_e2b,
            nvme_linux,
            model_path=tmp_path / "gemma-4-e2b.gguf",
            backend_override="ik_llama",
        )
        # Direct IkLlamaAdapter check with known binary supporting --lazy-mode
        budget = compute_memory_budget(nvme_linux)
        dispatch = plan_dispatch(nvme_linux, "ik_llama")
        residency = plan_residency(
            nvme_linux, budget, disk_gb=2.5, active_ram_gb=3.0, is_moe=False
        )
        spec_on = BackendLaunchSpec(
            model_id="gemma-4-e2b",
            model_path=tmp_path / "gemma-4-e2b.gguf",
            binary_path=str(fake_bin),
            ctx_tokens=4096,
            lazy_ple_tensors=True,
        )
        cmd_on, _ = IkLlamaAdapter().build_server_cmd(
            spec_on, nvme_linux, dispatch, residency
        )
        assert "--lazy-mode" in cmd_on and cmd_on[cmd_on.index("--lazy-mode") + 1] == "on"
        assert cmd_on[cmd_on.index("-t") + 1] == "6"
        assert cmd_on[cmd_on.index("-tb") + 1] == "12"
        assert plan_nvme.model.id == "gemma-4-e2b"

        # HDD must not enable lazy_ple_tensors
        plan_hdd = create_deployment_plan(
            gemma_e2b,
            hdd_linux,
            model_path=tmp_path / "gemma-4-e2b.gguf",
            backend_override="ik_llama",
        )
        assert "--lazy-mode" not in plan_hdd.command

        # Non-PLE model must not enable lazy_ple_tensors even if binary supports it
        llama = find_model("llama-3.2-3b-q4")
        assert llama is not None
        plan_llama = create_deployment_plan(
            llama,
            nvme_linux,
            model_path=tmp_path / "llama.gguf",
            backend_override="ik_llama",
        )
        assert "--lazy-mode" not in plan_llama.command
    finally:
        ik_mod._BINARY_HELP_CACHE.pop(str(fake_bin), None)


def test_profiler_linux_governor_and_zram_parsers() -> None:
    assert _parse_cpu_governor("powersave").status == "warn"
    assert _parse_cpu_governor("schedutil").status == "ok"
    assert _parse_cpu_governor("performance").status == "ok"
    assert _parse_zram_stat(f"{3 * 1024**3} {1024**3} 0 0").status == "warn"
    assert _parse_zram_stat(f"{1024**3} {256 * 1024**2} 0 0").status == "ok"


def test_roadmap_contains_phases_25_to_27_with_validation_gates() -> None:
    roadmap = Path(__file__).resolve().parents[1] / "docs" / "ROADMAP.md"
    text = roadmap.read_text(encoding="utf-8")
    for heading in ("## Phase 25:", "## Phase 26:", "## Phase 27:"):
        assert heading in text, f"Missing {heading} in docs/ROADMAP.md"
        section = text.split(heading, 1)[1].split("\n## ", 1)[0]
        assert "**Validation Gate**:" in section, f"Missing Validation Gate in {heading}"
