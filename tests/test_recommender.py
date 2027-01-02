"""Tests for the hardware-aware model catalog and recommendation engine."""

from __future__ import annotations

from pathlib import Path

from nadia_profiler import RamTier, StorageClass, simulate_profile

from nadia.catalog.recommender import (
    add_custom_model,
    evaluate_model,
    find_model,
    inspect_filename_warnings,
    load_catalog,
    recommend_models,
)
from nadia.catalog.schema import CompatibilityStatus, ModelArch, ModelSpec, QuantTier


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


def test_new_2026_models_present_and_valid() -> None:
    expected_ids = {
        "qwen4-35b-a3b-q2",
        "qwen4-35b-a3b-q4",
        "qwen3.8-27b-q4",
        "qwen3.6-35b-a3b-q2",
        "qwen3.6-35b-a3b-q4",
        "qwen3.5-0.8b-q4",
        "qwen3.5-9b-q4",
        "qwen3-coder-30b-a3b-q2",
        "lfm3-1.7b-q4",
        "lfm2-8b-a1b-q4",
        "smollm3-3b-q4",
        "granite-4.2-3b-q4",
        "granite-4.2-8b-q4",
        "ministral-3-3b-q4",
        "ministral-3-8b-q4",
        "deepseek-r1-0528-qwen3-8b-q4",
        "gpt-oss-20b-q4",
        "glm-4.7-flash-q2",
        "gemma-4-12b-q4",
        "gemma-4-31b-q4",
        "devstral-small-2-24b-q4",
    }
    catalog = load_catalog()
    ids = [m.id for m in catalog]
    assert len(ids) == len(set(ids)), "Duplicate model IDs in catalog"
    by_id = {m.id: m for m in catalog}
    for mid in expected_ids:
        assert mid in by_id, f"Missing model {mid}"
        spec = by_id[mid]
        assert spec.hf_repo and spec.hf_filename

    assert by_id["qwen4-35b-a3b-q2"].max_context == 1048576
    assert by_id["qwen4-35b-a3b-q4"].max_context == 1048576

    p4 = simulate_profile(ram_gb=4, storage=StorageClass.NVME, channels=2)
    ids4 = {r.model.id for r in recommend_models(p4)}
    for mid in ("qwen3.5-0.8b-q4", "lfm3-1.7b-q4", "smollm3-3b-q4", "ministral-3-3b-q4"):
        assert mid in ids4

    p16 = simulate_profile(ram_gb=16, storage=StorageClass.NVME, channels=2)
    ids16 = {r.model.id for r in recommend_models(p16)}
    for mid in ("qwen3.5-9b-q4", "gpt-oss-20b-q4", "qwen3.6-35b-a3b-q2", "glm-4.7-flash-q2"):
        assert mid in ids16

    p32 = simulate_profile(ram_gb=32, storage=StorageClass.NVME, channels=2)
    ids32 = {r.model.id for r in recommend_models(p32)}
    assert "qwen4-35b-a3b-q2" in ids32
    assert "qwen4-35b-a3b-q4" in ids32


def test_split_gguf_expansion_and_mmproj_resolution(tmp_path: Path) -> None:
    from nadia.deploy.downloader import expand_split_gguf_filenames, resolve_mmproj_path

    shards = expand_split_gguf_filenames(
        "UD-Q2_K_XL/Qwen4-35B-A3B-UD-Q2_K_XL-00001-of-00002.gguf"
    )
    assert shards == [
        "UD-Q2_K_XL/Qwen4-35B-A3B-UD-Q2_K_XL-00001-of-00002.gguf",
        "UD-Q2_K_XL/Qwen4-35B-A3B-UD-Q2_K_XL-00002-of-00002.gguf",
    ]
    assert expand_split_gguf_filenames("single-model-Q4_K_M.gguf") == ["single-model-Q4_K_M.gguf"]

    qwen4 = find_model("qwen4-35b-a3b-q2")
    assert qwen4 is not None
    model_root = tmp_path / qwen4.id
    shard_dir = model_root / "UD-Q2_K_XL"
    shard_dir.mkdir(parents=True)
    (shard_dir / "Qwen4-35B-A3B-UD-Q2_K_XL-00001-of-00002.gguf").write_bytes(b"s1")
    mmproj = model_root / "mmproj-F16.gguf"
    mmproj.write_bytes(b"mm")
    assert resolve_mmproj_path(qwen4, models_dir=tmp_path) == mmproj
