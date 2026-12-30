"""Hardware-aware model loading, evaluation, and recommendation engine."""

from __future__ import annotations

import functools
import os
from importlib.resources import files
from pathlib import Path

import yaml
from nadia_profiler import (
    AcceleratorKind,
    HardwareProfile,
    MemoryBudget,
    RamTier,
    StorageClass,
    compute_memory_budget,
)

from nadia.catalog.schema import (
    CompatibilityStatus,
    ModelArch,
    ModelRecommendation,
    ModelSpec,
    QuantTier,
)

DEFAULT_CUSTOM_CATALOG = (
    Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "custom_models.yaml"
)


def _default_custom_catalog_path() -> Path:
    return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "custom_models.yaml"


@functools.lru_cache(maxsize=1)
def _load_builtin_models() -> tuple[ModelSpec, ...]:
    raw_yaml = files("nadia.catalog").joinpath("models.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw_yaml) or {}
    return tuple(ModelSpec.model_validate(item) for item in data.get("models", []))


_CUSTOM_CATALOG_CACHE: dict[Path, tuple[int, tuple[ModelSpec, ...]]] = {}


def clear_catalog_cache() -> None:
    """Clear cached built-in and custom model catalogs."""
    _load_builtin_models.cache_clear()
    _CUSTOM_CATALOG_CACHE.clear()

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
    """Load built-in catalog merged with optional user custom_models.yaml (cached)."""
    models = list(_load_builtin_models())
    user_file = (
        custom_path if custom_path is not None else _default_custom_catalog_path()
    )
    if user_file.exists():
        resolved = user_file.resolve()
        try:
            mtime_ns = resolved.stat().st_mtime_ns
        except OSError:
            return models
        cached = _CUSTOM_CATALOG_CACHE.get(resolved)
        if cached is not None and cached[0] == mtime_ns:
            custom_specs = cached[1]
        else:
            user_data = yaml.safe_load(resolved.read_text(encoding="utf-8")) or {}
            parsed: list[ModelSpec] = []
            for item in user_data.get("models", []):
                item_copy = dict(item)
                item_copy["is_custom"] = True
                parsed.append(ModelSpec.model_validate(item_copy))
            custom_specs = tuple(parsed)
            _CUSTOM_CATALOG_CACHE[resolved] = (mtime_ns, custom_specs)
        by_id = {m.id: m for m in models}
        for spec in custom_specs:
            by_id[spec.id] = spec
        models = list(by_id.values())

    return models


def add_custom_model(
    spec: ModelSpec,
    custom_path: Path | None = None,
) -> tuple[ModelSpec, list[str]]:
    """Persist a user-supplied custom GGUF model and return quantization warnings."""
    user_file = (
        custom_path if custom_path is not None else _default_custom_catalog_path()
    )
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
    _CUSTOM_CATALOG_CACHE.pop(user_file.resolve(), None)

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


_KV_QUANT_FACTOR: dict[str, float] = {
    "f16": 1.0,
    "q8_0": 0.52,
    "kv8": 0.52,
    "kv6": 0.40,
    "kv5": 0.34,
    "q4_0": 0.28,
    "kv4": 0.28,
}


def compute_optimal_context(
    model: ModelSpec,
    profile: HardwareProfile,
    budget: MemoryBudget | None = None,
    kv_quant: str | None = None,
    available_ram_gb: float | None = None,
) -> tuple[int, str, str]:
    """Compute hardware + model-aware optimal (ctx_tokens, kv_quant, reason)."""
    if model.preferred_backend == "qnn":
        ctx = min(4096, model.max_context)
        return (
            ctx,
            model.kv_quant_default,
            f"Compiled QNN HTP context binary fixed at {ctx:,} tokens ({model.kv_quant_default}).",
        )

    mem_budget = budget if budget is not None else compute_memory_budget(profile)
    explicit_kv = kv_quant.strip().lower() if kv_quant else ""
    mid_low = model.id.lower()
    if explicit_kv and explicit_kv != "auto":
        resolved_kv = explicit_kv
    elif model.kv_quant_default == "f16" or model.preferred_backend == "openset":
        resolved_kv = model.kv_quant_default
    elif mid_low.startswith(("qwen2.5-1.5b", "deepseek-r1-1.5b")):
        # 2-head GQA Qwen2.5-1.5B family collapses to gibberish under q4_0 KV on llama.cpp b13721.
        resolved_kv = "q8_0"
    else:
        resolved_kv = "q4_0"

    if model.kv_mb_per_1k_f16 is not None:
        f16_mb_per_1k = model.kv_mb_per_1k_f16
    else:
        if model.arch == ModelArch.SPARSE_MOE:
            eff_b = min(model.total_params_b, max(model.active_params_b * 2.2, 4.0))
        else:
            eff_b = model.active_params_b
        f16_mb_per_1k = max(12.0, min(256.0, 18.0 * (eff_b**0.75)))
    kv_mb_per_1k = f16_mb_per_1k * _KV_QUANT_FACTOR.get(resolved_kv, 0.52)

    avail = available_ram_gb if available_ram_gb is not None else profile.available_ram_gb
    effective_budget = max(mem_budget.total_model_budget_gb, avail * 0.72)
    headroom_gb = max(0.0, effective_budget - model.active_ram_gb)

    max_vram = max((float(a.vram_gb or 0.0) for a in profile.accelerators), default=0.0)
    tier = profile.ram_tier
    if tier in {RamTier.TIER_4GB, RamTier.TIER_8GB}:
        kv_budget_gb = max(0.18, min(mem_budget.kv_cache_gb * 1.5, headroom_gb * 0.45 + 0.15))
    elif tier in {RamTier.TIER_32GB, RamTier.TIER_64GB_PLUS} or max_vram >= 24.0:
        kv_cap = max(mem_budget.kv_cache_gb * 4.0, max_vram * 0.55)
        kv_budget_gb = max(0.50, min(headroom_gb * 0.65, kv_cap))
    else:
        kv_budget_gb = max(0.25, min(mem_budget.kv_cache_gb * 2.5, headroom_gb * 0.50 + 0.20))

    if tier == RamTier.TIER_4GB:
        tier_cap = (
            2048
            if (
                headroom_gb < 0.6
                or model.active_ram_gb > 1.8
                or model.preferred_backend == "openset"
            )
            else 4096
        )
    elif tier == RamTier.TIER_8GB:
        tier_cap = 4096 if (headroom_gb < 1.0 or model.active_ram_gb > 3.5) else 8192
    elif tier == RamTier.TIER_12_16GB:
        if model.active_ram_gb <= 2.5 and headroom_gb >= 5.0:
            tier_cap = 262144
        elif model.active_ram_gb <= 2.5 and headroom_gb >= 4.0:
            tier_cap = 131072
        elif model.active_ram_gb <= 3.5 and headroom_gb >= 2.0:
            tier_cap = 65536
        elif model.active_ram_gb <= 6.2 and headroom_gb >= 0.8:
            tier_cap = 8192
        else:
            tier_cap = 4096
    elif tier == RamTier.TIER_16GB_PLUS:
        if model.active_ram_gb <= 4.0 and headroom_gb >= 6.0:
            tier_cap = 524288
        elif model.active_ram_gb <= 10.5 and headroom_gb >= 3.0:
            tier_cap = 131072
        else:
            tier_cap = 32768
    elif tier == RamTier.TIER_32GB:
        if model.active_ram_gb <= 8.0 and headroom_gb >= 8.0:
            tier_cap = 1048576
        elif model.active_ram_gb <= 16.0 and headroom_gb >= 6.0:
            tier_cap = 262144
        else:
            tier_cap = 65536
    else:
        tier_cap = 1048576 if headroom_gb >= 12.0 else 131072

    if max_vram >= 24.0 and tier_cap < 1048576:
        tier_cap = max(tier_cap, 262144)
    elif max_vram >= 16.0 and tier_cap < 131072:
        tier_cap = max(tier_cap, 65536)

    max_fit_tokens = int((kv_budget_gb * 1024.0) / max(kv_mb_per_1k, 4.0)) * 1024
    ceiling = min(model.max_context, tier_cap, max(2048, max_fit_tokens))
    floor = min(2048, model.max_context)
    candidates = [2048, 4096, 8192, 16384, 32768, 65536, 131072, 262144, 524288, 1048576]
    chosen = floor
    for cand in candidates:
        if cand <= ceiling:
            chosen = cand

    reason = (
        f"{tier.value} host / {model.id} (native {model.max_context:,}, "
        f"{avail:.1f} GB free): {chosen:,} tokens with {resolved_kv} KV cache "
        f"(~{kv_mb_per_1k * (chosen / 1024.0):.0f} MB KV)."
    )
    return chosen, resolved_kv, reason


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

    # Recommended ctx scales cleanly with hardware tier, free RAM, and native max_context.
    rec_ctx, _rec_kv, _rec_reason = compute_optimal_context(model, profile, mem_budget)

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
