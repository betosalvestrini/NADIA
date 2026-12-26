"""Hardware-aware model loading, evaluation, and recommendation engine."""

from __future__ import annotations

import os
from importlib.resources import files
from pathlib import Path

import yaml

from nadia.catalog.schema import (
    CompatibilityStatus,
    ModelArch,
    ModelRecommendation,
    ModelSpec,
    QuantTier,
)
from nadia.hardware.governor import compute_memory_budget
from nadia.hardware.models import (
    AcceleratorKind,
    HardwareProfile,
    MemoryBudget,
    RamTier,
    StorageClass,
)

DEFAULT_CUSTOM_CATALOG = (
    Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "custom_models.yaml"
)

_STATUS_RANK = {
    CompatibilityStatus.OPTIMAL: 0,
    CompatibilityStatus.COMPATIBLE: 1,
    CompatibilityStatus.TIGHT: 2,
    CompatibilityStatus.INCOMPATIBLE: 3,
}


def inspect_filename_warnings(filename_or_path: str | None) -> list[str]:
    """Check model filenames against known N.A.D.I.A. quantization pitfalls."""
    if not filename_or_path:
        return []
    upper = Path(filename_or_path).name.upper()
    warnings: list[str] = []
    if "_XL" in upper or "UD-Q" in upper and "XL" in upper:
        warnings.append(
            "Filename indicates an '_XL' build retaining f16 tensors. Avoid Unsloth _XL "
            "GGUFs on constrained 4-16 GB RAM budgets per ik_llama.cpp guidance."
        )
    if "Q2_K" in upper or "Q3_K_M" in upper:
        warnings.append(
            "Conventional sub-4-bit PTQ (Q2_K / Q3_K_M) triggers the CPU dequantization trap "
            "(no speed gain and significant quality loss). Prefer Tier A ternary or IQ_K/Q4_K_M."
        )
    return warnings


def load_catalog(custom_path: Path | None = None) -> list[ModelSpec]:
    """Load built-in catalog merged with optional user custom_models.yaml."""
    raw_yaml = files("nadia.catalog").joinpath("models.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw_yaml) or {}
    models = [ModelSpec.model_validate(item) for item in data.get("models", [])]

    user_file = custom_path if custom_path is not None else DEFAULT_CUSTOM_CATALOG
    if user_file.exists():
        user_data = yaml.safe_load(user_file.read_text(encoding="utf-8")) or {}
        by_id = {m.id: m for m in models}
        for item in user_data.get("models", []):
            item_copy = dict(item)
            item_copy["is_custom"] = True
            spec = ModelSpec.model_validate(item_copy)
            by_id[spec.id] = spec
        models = list(by_id.values())

    return models


def add_custom_model(
    spec: ModelSpec,
    custom_path: Path | None = None,
) -> tuple[ModelSpec, list[str]]:
    """Persist a user-supplied custom GGUF model and return quantization warnings."""
    user_file = custom_path if custom_path is not None else DEFAULT_CUSTOM_CATALOG
    user_file.parent.mkdir(parents=True, exist_ok=True)

    existing: list[dict] = []
    if user_file.exists():
        loaded = yaml.safe_load(user_file.read_text(encoding="utf-8")) or {}
        existing = [m for m in loaded.get("models", []) if m.get("id") != spec.id]

    stored = spec.model_copy(update={"is_custom": True})
    existing.append(stored.model_dump(mode="json"))
    user_file.write_text(
        yaml.safe_dump({"models": existing}, sort_keys=False),
        encoding="utf-8",
    )

    warnings = inspect_filename_warnings(spec.local_path or spec.hf_filename)
    return stored, warnings


def find_model(model_id: str, catalog: list[ModelSpec] | None = None) -> ModelSpec | None:
    """Lookup a model by exact id (case-insensitive)."""
    items = catalog if catalog is not None else load_catalog()
    target = model_id.strip().lower()
    for spec in items:
        if spec.id.lower() == target:
            return spec
    return None


def _estimate_active_bytes_gb(model: ModelSpec) -> float:
    """Approximate active weight bytes read per generated token (in GB)."""
    if model.arch == ModelArch.TERNARY:
        # Native ternary/1-bit weights occupy ~0.2-0.3 GB per billion parameters.
        return max(model.disk_gb * 0.90, 0.30)
    if model.arch == ModelArch.SPARSE_MOE:
        # Only active parameters + shared attention/embeddings stream per token.
        # Approximate Q4_K_M footprint: ~0.58 GB per active B parameter + small shared floor.
        return round(max(model.active_params_b * 0.58 + 0.35, 0.5), 2)
    return max(model.disk_gb, 0.40)


def _select_offload_mode(model: ModelSpec, profile: HardwareProfile) -> str:
    """Choose best chipset prefill offload mode from detected accelerators."""
    kinds = {acc.kind for acc in profile.accelerators}
    if AcceleratorKind.OPENVINO_NPU in kinds or AcceleratorKind.SNAPDRAGON_NPU in kinds:
        return "npu"
    if (
        AcceleratorKind.VULKAN_IGPU in kinds
        or AcceleratorKind.INTEL_SYCL in kinds
        or AcceleratorKind.DISCRETE_GPU in kinds
    ):
        if model.arch != ModelArch.TERNARY:
            return "igpu"
    return "cpu"


def evaluate_model(
    model: ModelSpec,
    profile: HardwareProfile,
    budget: MemoryBudget | None = None,
) -> ModelRecommendation:
    """Score a single model against a host HardwareProfile and MemoryBudget."""
    mem_budget = budget if budget is not None else compute_memory_budget(profile)
    reasons: list[str] = []
    warnings: list[str] = inspect_filename_warnings(model.local_path or model.hf_filename)

    # Throughput estimate using PromptQuorum/Teclops bandwidth law + kernel/storage modifiers.
    active_stream_gb = _estimate_active_bytes_gb(model)
    base_tok_s = profile.est_bandwidth_gbps / active_stream_gb

    if model.arch == ModelArch.TERNARY:
        kernel_factor = 1.65 if profile.simd.has_fast_ternary_simd() else 0.90
    elif model.preferred_backend == "ik_llama":
        kernel_factor = 1.15 if profile.simd.has_fast_ternary_simd() else 0.95
    else:
        kernel_factor = 1.0

    storage_factor = 1.0
    if model.requires_moe_streaming:
        if profile.storage_class == StorageClass.HDD:
            storage_factor = 0.15
            warnings.append(
                "HDD detected with Sparse MoE streaming: cold-expert cache misses will "
                "severely stall generation. Upgrade to NVMe or pick a dense/ternary model."
            )
        elif profile.storage_class == StorageClass.SATA_SSD:
            storage_factor = 0.45
            warnings.append(
                "SATA SSD detected with Sparse MoE streaming: cold-expert stalls may occur "
                "compared to NVMe SSDs."
            )
        elif profile.storage_class == StorageClass.UNKNOWN:
            storage_factor = 0.75
            warnings.append("Storage class unknown; verify NVMe SSD for smooth MoE streaming.")

    est_tok_s = round(max(base_tok_s * kernel_factor * storage_factor, 0.2), 1)
    est_total_ram_gb = round(model.active_ram_gb + mem_budget.kv_cache_gb, 2)
    offload = _select_offload_mode(model, profile)

    # Recommended ctx cap stays conservative on tighter tiers.
    if model.arch == ModelArch.TERNARY and model.preferred_backend == "openset":
        rec_ctx = 4096 if profile.ram_tier != RamTier.TIER_4GB else 2048
    else:
        rec_ctx = mem_budget.default_ctx_tokens

    # Eligibility & status classification.
    if model.disk_gb > profile.free_disk_gb:
        status = CompatibilityStatus.INCOMPATIBLE
        reasons.append(
            f"Requires {model.disk_gb:.2f} GB free disk, only {profile.free_disk_gb:.2f} GB free."
        )
    elif model.requires_moe_streaming and profile.ram_tier == RamTier.TIER_4GB:
        status = CompatibilityStatus.INCOMPATIBLE
        reasons.append(
            "Sparse MoE hot-expert cache exceeds the 4 GB RAM tier floor."
        )
    elif model.active_ram_gb > profile.total_ram_gb * 0.90:
        status = CompatibilityStatus.INCOMPATIBLE
        reasons.append(
            f"Active RAM ({model.active_ram_gb:.2f} GB) exceeds physical RAM "
            f"({profile.total_ram_gb:.2f} GB); guaranteed swap collapse."
        )
    elif (
        model.requires_moe_streaming
        and profile.storage_class == StorageClass.HDD
        and est_tok_s < 4.0
    ):
        status = CompatibilityStatus.TIGHT
        reasons.append("MoE streaming on HDD falls below human reading pace (6 tok/s).")
    elif model.active_ram_gb <= mem_budget.active_weights_gb:
        if est_tok_s >= 6.0 and not (
            model.requires_moe_streaming and profile.storage_class == StorageClass.SATA_SSD
        ):
            status = (
                CompatibilityStatus.COMPATIBLE
                if (model.requires_moe_streaming or model.requires_mmap)
                else CompatibilityStatus.OPTIMAL
            )
            if status == CompatibilityStatus.OPTIMAL:
                reasons.append(
                    f"Fits fully within {mem_budget.active_weights_gb:.2f} GB weight budget "
                    f"at ~{est_tok_s:.1f} tok/s."
                )
            elif model.requires_moe_streaming:
                reasons.append(
                    "Hot experts fit in RAM budget; cold experts stream via "
                    f"{profile.storage_class.value}."
                )
            else:
                reasons.append(
                    f"Fits via mmap within {mem_budget.active_weights_gb:.2f} GB weight budget."
                )
        else:
            status = CompatibilityStatus.COMPATIBLE
            if est_tok_s < 6.0:
                warnings.append(
                    f"Estimated {est_tok_s:.1f} tok/s is below the 6 tok/s silent reading floor."
                )
            reasons.append("Fits RAM budget with reduced speed or SATA streaming caveat.")
    elif model.active_ram_gb <= mem_budget.total_model_budget_gb * 1.15:
        status = CompatibilityStatus.TIGHT
        warnings.append(
            f"Active RAM ({model.active_ram_gb:.2f} GB) pushes near the "
            f"{mem_budget.total_model_budget_gb:.2f} GB safe budget. Close background apps "
            "and cap context."
        )
        reasons.append("Runnable via mmap with tight RAM headroom.")
    else:
        status = CompatibilityStatus.INCOMPATIBLE
        reasons.append(
            f"Active RAM ({model.active_ram_gb:.2f} GB) exceeds safe model budget "
            f"({mem_budget.total_model_budget_gb:.2f} GB)."
        )

    if model.supports_thinking_toggle:
        reasons.append("Supports --no-think default to save CPU tokens.")
    if profile.memory_channels == 1 and status != CompatibilityStatus.INCOMPATIBLE:
        warnings.append("Single-channel RAM roughly halves token generation throughput.")

    return ModelRecommendation(
        model=model,
        status=status,
        est_tok_s=est_tok_s,
        recommended_backend=model.preferred_backend,
        recommended_offload=offload,
        recommended_ctx=rec_ctx,
        est_total_ram_gb=est_total_ram_gb,
        reasons=reasons,
        warnings=warnings,
    )


def recommend_models(
    profile: HardwareProfile,
    catalog: list[ModelSpec] | None = None,
    task: str | None = None,
    tier: QuantTier | None = None,
    arch: ModelArch | None = None,
    include_incompatible: bool = False,
) -> list[ModelRecommendation]:
    """Filter, score, and rank models for the supplied hardware profile."""
    items = catalog if catalog is not None else load_catalog()
    budget = compute_memory_budget(profile)
    task_norm = task.strip().lower() if task else None

    results: list[ModelRecommendation] = []
    for spec in items:
        if task_norm and task_norm not in [t.lower() for t in spec.tasks]:
            continue
        if tier is not None and spec.quant_tier != tier:
            continue
        if arch is not None and spec.arch != arch:
            continue
        rec = evaluate_model(spec, profile, budget)
        if not include_incompatible and rec.status == CompatibilityStatus.INCOMPATIBLE:
            continue
        results.append(rec)

    results.sort(
        key=lambda r: (
            _STATUS_RANK[r.status],
            0 if r.est_tok_s >= 6.0 else 1,
            -r.est_tok_s,
            r.model.active_ram_gb,
        )
    )
    return results
