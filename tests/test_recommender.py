"""Tests for the hardware-aware model catalog and recommendation engine."""

from __future__ import annotations

from pathlib import Path

from nadia.catalog.recommender import (
    add_custom_model,
    evaluate_model,
    find_model,
    inspect_filename_warnings,
    load_catalog,
    recommend_models,
)
from nadia.catalog.schema import CompatibilityStatus, ModelArch, ModelSpec, QuantTier
from nadia.hardware.models import RamTier, StorageClass
from nadia.hardware.probe import simulate_profile


def test_4gb_single_channel_hdd_recommendations() -> None:
    profile = simulate_profile(ram_gb=4, storage=StorageClass.HDD, channels=1)
    recs = recommend_models(profile, include_incompatible=False)
    ids = {r.model.id for r in recs}

    assert "bitnet-b1.58-2b4t" in ids
    assert "oxibonsai-8b-1bit" in ids
    assert "qwen3-30b-a3b" not in ids
    assert "gemma-4-26b-a4b" not in ids

    moe = find_model("qwen3-30b-a3b")
    assert moe is not None
    ev = evaluate_model(moe, profile)
    assert ev.status == CompatibilityStatus.INCOMPATIBLE


def test_8gb_dual_channel_nvme_recommendations() -> None:
    profile = simulate_profile(ram_gb=8, storage=StorageClass.NVME, channels=2)
    ids = {r.model.id for r in recommend_models(profile)}

    for expected in ("phi-4-mini-3.8b-q4", "qwen-3.5-4b-q4", "gemma-4-e2b", "gemma-4-e4b"):
        assert expected in ids


def test_16gb_moe_streaming_nvme_vs_hdd() -> None:
    nvme_profile = simulate_profile(ram_gb=16, storage=StorageClass.NVME, channels=2)
    hdd_profile = simulate_profile(ram_gb=16, storage=StorageClass.HDD, channels=2)

    moe = find_model("qwen3-30b-a3b")
    assert moe is not None

    rec_nvme = evaluate_model(moe, nvme_profile)
    rec_hdd = evaluate_model(moe, hdd_profile)

    assert rec_nvme.status in {CompatibilityStatus.OPTIMAL, CompatibilityStatus.COMPATIBLE}
    assert rec_hdd.est_tok_s < rec_nvme.est_tok_s
    assert any("HDD" in w for w in rec_hdd.warnings)


def test_filename_warnings_and_custom_model_persistence(tmp_path: Path) -> None:
    assert any("_XL" in w for w in inspect_filename_warnings("Qwen3-8B-UD-Q4_K_XL.gguf"))
    assert any("dequantization trap" in w for w in inspect_filename_warnings("model-Q2_K.gguf"))

    custom_file = tmp_path / "custom_models.yaml"
    spec = ModelSpec(
        id="custom-test-xl",
        name="Custom Test XL",
        arch=ModelArch.DENSE,
        quant_tier=QuantTier.B,
        quant_format="UD-Q4_K_XL",
        min_tier=RamTier.TIER_8GB,
        disk_gb=3.0,
        active_ram_gb=3.5,
        total_params_b=4.0,
        active_params_b=4.0,
        preferred_backend="ik_llama",
        local_path="/tmp/custom-UD-Q4_K_XL.gguf",
        tasks=["chat"],
    )
    stored, warnings = add_custom_model(spec, custom_path=custom_file)
    assert stored.is_custom is True
    assert any("_XL" in w for w in warnings)

    loaded = load_catalog(custom_path=custom_file)
    assert any(m.id == "custom-test-xl" for m in loaded)
