"""Tests for Ajax 9B catalog entries and companion LoRA auto-download/forwarding."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from nadia_profiler import StorageClass, simulate_profile

from nadia.catalog.recommender import clear_catalog_cache, find_model
from nadia.deploy.downloader import ensure_model_downloaded, resolve_lora_path
from nadia.deploy.planner import create_deployment_plan


def test_ajax_catalog_entries_loaded_with_lora_and_mmproj() -> None:
    clear_catalog_cache()
    q4 = find_model("ajax-9b-q4")
    q8 = find_model("ajax-9b-q8")
    assert q4 is not None and q8 is not None

    for spec, expected_file in (
        (q4, "ajax-base-Q4_K_M.gguf"),
        (q8, "ajax-base-Q8_0.gguf"),
    ):
        assert spec.hf_repo == "pewdsiepie/Ajax-9B-GGUF"
        assert spec.hf_filename == expected_file
        assert spec.lora_hf_repo == "pewdsiepie/Ajax-9B-GGUF"
        assert spec.lora_hf_filename == "ajax-adapter-f32.gguf"
        assert spec.mmproj_hf_repo == "pewdsiepie/Ajax-9B-GGUF"
        assert spec.mmproj_hf_filename == "mmproj-ajax-f16.gguf"
        assert spec.max_context == 262144
        assert spec.supports_thinking_toggle is True
        assert spec.supports_vision is True


def test_planner_forwards_lora_and_warns_when_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    clear_catalog_cache()
    spec = find_model("ajax-9b-q4")
    assert spec is not None

    model_dir = tmp_path / "ajax-9b-q4"
    model_dir.mkdir(parents=True)
    model_file = model_dir / "ajax-base-Q4_K_M.gguf"
    model_file.write_bytes(b"base")

    profile = simulate_profile(16.0, StorageClass.NVME, channels=2, os_name="linux")

    # Without LoRA adapter: omitted from command + explicit warning emitted
    plan_missing = create_deployment_plan(
        spec,
        profile,
        model_path=model_file,
        backend_override="ik_llama",
    )
    assert plan_missing.lora_path is None
    assert "--lora" not in plan_missing.command
    assert any("ajax-adapter-f32.gguf" in w for w in plan_missing.warnings)

    # With LoRA adapter alongside model: auto-resolved and forwarded via --lora
    lora_file = model_dir / "ajax-adapter-f32.gguf"
    lora_file.write_bytes(b"lora")
    plan_with_lora = create_deployment_plan(
        spec,
        profile,
        model_path=model_file,
        backend_override="ik_llama",
    )
    assert plan_with_lora.lora_path == lora_file
    assert "--lora" in plan_with_lora.command
    assert plan_with_lora.command[plan_with_lora.command.index("--lora") + 1] == str(lora_file)
    assert not any("Required LoRA adapter" in w for w in plan_with_lora.warnings)


def test_ensure_model_downloaded_fetches_base_and_required_lora(tmp_path: Path) -> None:
    clear_catalog_cache()
    spec = find_model("ajax-9b-q4")
    assert spec is not None

    calls: list[tuple[str, str, str]] = []

    def fake_download(*, repo_id: str, filename: str, local_dir: str) -> str:
        calls.append((repo_id, filename, local_dir))
        out = Path(local_dir) / filename
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"ok")
        return str(out)

    # First call: neither base nor LoRA exists -> downloads both
    with patch("huggingface_hub.hf_hub_download", side_effect=fake_download):
        result = ensure_model_downloaded(spec, models_dir=tmp_path)
    assert result == tmp_path / "ajax-9b-q4" / "ajax-base-Q4_K_M.gguf"
    assert [c[1] for c in calls] == ["ajax-base-Q4_K_M.gguf", "ajax-adapter-f32.gguf"]
    assert resolve_lora_path(spec, models_dir=tmp_path) == (
        tmp_path / "ajax-9b-q4" / "ajax-adapter-f32.gguf"
    )

    # Second call: remove only LoRA -> downloads ONLY the missing LoRA
    calls.clear()
    (tmp_path / "ajax-9b-q4" / "ajax-adapter-f32.gguf").unlink()
    with patch("huggingface_hub.hf_hub_download", side_effect=fake_download):
        ensure_model_downloaded(spec, models_dir=tmp_path)
    assert [c[1] for c in calls] == ["ajax-adapter-f32.gguf"]

    # Third call: both present -> zero downloads
    calls.clear()
    with patch("huggingface_hub.hf_hub_download", side_effect=fake_download):
        ensure_model_downloaded(spec, models_dir=tmp_path)
    assert calls == []


def test_ajax_router_eligibility_by_hardware() -> None:
    from nadia_profiler import AcceleratorInfo, AcceleratorKind

    from nadia.tools.ajax_router import assess_ajax_router_eligibility

    snap = simulate_profile(16.0, StorageClass.SATA_SSD, channels=1, os_name="windows").model_copy(
        update={"arch": "ARM64"}
    )
    res_snap = assess_ajax_router_eligibility(snap, model_ram_gb=6.8)
    assert res_snap.eligible is False
    assert "ToolLifecycleManager" in res_snap.reason

    amd_linux = simulate_profile(16.0, StorageClass.NVME, channels=2, os_name="linux").model_copy(
        update={"arch": "x86_64"}
    )
    res_amd = assess_ajax_router_eligibility(amd_linux, model_ram_gb=6.8)
    assert res_amd.eligible is False

    mac_24 = simulate_profile(24.0, StorageClass.NVME, channels=2, os_name="macos").model_copy(
        update={"arch": "arm64", "available_ram_gb": 18.0}
    )
    res_mac = assess_ajax_router_eligibility(mac_24, model_ram_gb=6.8)
    assert res_mac.eligible is True
    assert res_mac.recommended_install and "jeff-runtime[mac]" in res_mac.recommended_install

    nvidia_24 = simulate_profile(24.0, StorageClass.NVME, channels=2, os_name="linux").model_copy(
        update={
            "arch": "x86_64",
            "accelerators": [
                AcceleratorInfo(
                    kind=AcceleratorKind.DISCRETE_GPU,
                    name="NVIDIA GeForce RTX 4080",
                    vendor="nvidia",
                    vram_gb=16.0,
                )
            ],
        }
    )
    res_nv = assess_ajax_router_eligibility(nvidia_24, model_ram_gb=6.8)
    assert res_nv.eligible is True
    assert res_nv.recommended_install and "jeff-runtime[cuda]" in res_nv.recommended_install


def test_tool_lifecycle_neural_router_respects_guardrails() -> None:
    from nadia.tools.lifecycle import ToolLifecycleManager
    from nadia.tools.sandbox_tools import ToolPolicy

    class FakeRouter:
        def __init__(self, picks: list[str]) -> None:
            self.picks = picks
            self.seen_candidates: list[str] = []

        def route_tools(self, query: str, candidates, top_k: int = 8) -> list[str]:
            self.seen_candidates = [c.name for c in candidates]
            return [p for p in self.picks if p in self.seen_candidates][:top_k]

    mgr = ToolLifecycleManager()
    # Ask for a harmless query with zero keyword matches; ask router to pick
    # both a read-only COLD tool and a SIDE_EFFECT tool.
    fake = FakeRouter(["list_notes", "delete_agent_persona"])
    mgr.set_neural_router(fake)
    assert mgr.get_neural_router() is fake

    selected, promoted = mgr.select_prompt_specs(
        "show what I jotted down earlier",
        policy=ToolPolicy(allow_side_effects=False),
    )
    names = {s.name for s in selected}
    assert "list_notes" in names and "list_notes" in promoted
    # Side-effect tool must NOT even be offered to the neural router when disallowed
    assert "delete_agent_persona" not in fake.seen_candidates
    assert "delete_agent_persona" not in names

    # Clearing router restores zero-overhead baseline
    mgr.set_neural_router(None)
    assert mgr.get_neural_router() is None
