"""Deterministic deployment planner composing router, memory, and compute layers."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from nadia_compute import BackendLaunchSpec, BackendManager, SpeculationConfig
from nadia_memory import plan_residency
from nadia_profiler import (
    HardwareProfile,
    MemoryBudget,
    RamTier,
    StorageClass,
    compute_memory_budget,
)
from nadia_router import plan_dispatch
from pydantic import BaseModel, Field

from nadia.catalog.recommender import compute_optimal_context, evaluate_model
from nadia.catalog.schema import ModelArch, ModelSpec
from nadia.deploy.downloader import resolve_lora_path, resolve_mmproj_path, resolve_model_path


class DeploymentPlan(BaseModel):
    """Complete execution blueprint emitted before launching any runtime."""

    model: ModelSpec
    backend: str
    binary_path: str | None = None
    model_path: Path
    command: list[str] = Field(default_factory=list)
    env: dict[str, str] = Field(default_factory=dict)
    ctx_tokens: int
    kv_quant: str
    offload_mode: str
    gpu_layers: int = 0
    allow_mlock: bool = False
    thinking_disabled: bool = True
    est_ram_gb: float
    est_tok_s: float
    spec_type: str = "none"
    slot_save_path: Path | None = None
    mmproj_path: Path | None = None
    lora_path: Path | None = None
    mode: Literal["serve", "chat"] = "serve"
    warnings: list[str] = Field(default_factory=list)


def create_deployment_plan(
    model: ModelSpec,
    profile: HardwareProfile,
    budget: MemoryBudget | None = None,
    backend_manager: BackendManager | None = None,
    backend_override: str = "auto",
    ctx_override: int | None = None,
    offload: str = "auto",
    no_think: bool = True,
    host: str = "127.0.0.1",
    port: int = 8080,
    mode: Literal["serve", "chat"] = "serve",
    model_path: Path | None = None,
    prompt: str | None = None,
    max_tokens: int | None = None,
    threads: int | None = None,
    gpu_layers: int | None = None,
    repack: Literal["auto", "on", "off"] = "auto",
    spec_type: str = "none",
    draft_model: ModelSpec | None = None,
    draft_model_path: Path | None = None,
    draft_max: int = 8,
    slot_save_path: Path | None = None,
    kv_quant: str | None = None,
    mmproj_path: Path | str | None = None,
    lora_path: Path | str | None = None,
    rpc_peers: list[str] | None = None,
) -> DeploymentPlan:
    """Build a reproducible DeploymentPlan tuned to the host HardwareProfile."""
    mem_budget = budget if budget is not None else compute_memory_budget(profile)
    manager = backend_manager if backend_manager is not None else BackendManager()
    rec = evaluate_model(model, profile, mem_budget)

    prefer_gpu = offload.strip().lower() in {"igpu", "dgpu", "mixed", "moe-hybrid"}
    adapter, binary_path = manager.select_backend(
        preferred=model.preferred_backend,
        fallbacks=model.fallback_backends,
        override=backend_override,
        mode=mode,
        prefer_gpu=prefer_gpu,
    )

    dispatch = plan_dispatch(
        profile=profile,
        backend_name=adapter.name,
        is_ternary=(model.arch == ModelArch.TERNARY),
        is_moe=model.requires_moe_streaming,
        requested_offload=offload,
        gpu_layers=gpu_layers,
    )
    if dispatch.gpu_layers > 0 and not prefer_gpu:
        gpu_bin = manager.resolve_binary(adapter.name, mode=mode, prefer_gpu=True)
        if gpu_bin:
            binary_path = gpu_bin
    residency = plan_residency(
        profile=profile,
        budget=mem_budget,
        disk_gb=model.disk_gb,
        active_ram_gb=model.active_ram_gb,
        is_moe=model.requires_moe_streaming,
        gpu_layers=dispatch.gpu_layers,
    )

    opt_ctx, resolved_kv_quant, _ctx_reason = compute_optimal_context(
        model=model,
        profile=profile,
        budget=mem_budget,
        kv_quant=kv_quant,
    )
    if ctx_override is not None:
        ctx_tokens = ctx_override
    elif model.preferred_backend != "qnn":
        from nadia.bench.context_bench import load_benchmarked_context

        benched_ctx = load_benchmarked_context(model.id)
        if benched_ctx is not None and benched_ctx <= model.max_context:
            ctx_tokens = benched_ctx
        else:
            ctx_tokens = opt_ctx
    else:
        ctx_tokens = opt_ctx
    resolved_model_path = model_path if model_path is not None else resolve_model_path(model)

    lazy_ple = (profile.storage_class != StorageClass.HDD) and (
        "ple" in (model.notes or "").lower()
        or model.id.startswith(("gemma-4-e2b", "gemma-4-e4b"))
    )

    # Adaptive repacking: keep fast ARM64/AVX repacked kernels when free RAM comfortably
    # fits both mmap and repacked copies. On tight-RAM dense non-PLE models, prefer
    # --load-mode none (repacked kernels without duplicate mmap copy) when supported;
    # otherwise fall back to --no-repack.
    repack_mode = repack.strip().lower()
    resolved_load_mode: str | None = None
    if repack_mode == "on":
        disable_repack = False
    elif repack_mode == "off":
        disable_repack = True
    else:
        tight_repack = model.disk_gb > 1.25 and (
            model.disk_gb * 2.0 > profile.available_ram_gb
        )
        from nadia_compute.adapters.ik_llama import _binary_supports_flag

        if (
            tight_repack
            and not model.requires_moe_streaming
            and not lazy_ple
            and not residency.use_mlock
            and adapter.name == "ik_llama"
            and _binary_supports_flag(binary_path, "--load-mode")
        ):
            disable_repack = False
            resolved_load_mode = "none"
        else:
            disable_repack = tight_repack
    is_opencl_binary = bool(
        binary_path and "opencl" in Path(binary_path).as_posix().lower()
    )
    opencl_moe_warning: str | None = None
    if is_opencl_binary and model.requires_moe_streaming and dispatch.gpu_layers > 0:
        if gpu_layers is None and model.disk_gb > 6.0:
            dispatch = dispatch.model_copy(update={"gpu_layers": 8})
        if kv_quant is None and model.disk_gb <= 6.0:
            resolved_kv_quant = "f16"
        opencl_moe_warning = (
            "OpenCL Adreno MoE detected: omitting --moe-cache-mib to prevent ggml-opencl "
            "repack assertion (repack.cpp:190/2092); note that CPU-only mmap (--offload cpu) "
            "remains faster on unified-RAM Snapdragon X Plus."
        )

    cache_ram_mib = {
        RamTier.TIER_4GB: 256,
        RamTier.TIER_8GB: 512,
        RamTier.TIER_12_16GB: 512,
        RamTier.TIER_16GB_PLUS: 1024,
        RamTier.TIER_32GB: 2048,
        RamTier.TIER_64GB_PLUS: 4096,
    }.get(profile.ram_tier, 512)
    warnings = [*rec.warnings, *dispatch.warnings, *residency.warnings]
    if opencl_moe_warning is not None:
        warnings.append(opencl_moe_warning)
    if disable_repack:
        warnings.append(
            "Passing --no-repack to prevent weight repacking from exceeding free RAM headroom."
        )
    effective_spec = spec_type.strip().lower()
    spec_cfg: SpeculationConfig | None = None
    if effective_spec in {"draft-simple", "draft-eagle3"}:
        if draft_model is not None and (
            model.active_ram_gb + draft_model.active_ram_gb > mem_budget.total_model_budget_gb
        ):
            warnings.append(
                f"Draft model '{draft_model.id}' + target '{model.id}' exceed safe RAM budget "
                f"({mem_budget.total_model_budget_gb:.2f} GB); "
                "falling back to zero-RAM ngram-cache."
            )
            effective_spec = "ngram-cache"
            spec_cfg = SpeculationConfig(strategy="ngram-cache")
        elif draft_model_path is not None:
            spec_cfg = SpeculationConfig(
                strategy=effective_spec,  # type: ignore[arg-type]
                draft_model_id=draft_model.id if draft_model else None,
                draft_model_path=draft_model_path,
                draft_n_max=draft_max,
            )
        else:
            warnings.append(
                f"{effective_spec} requested without a resolved draft model path; "
                "falling back to zero-RAM ngram-cache."
            )
            effective_spec = "ngram-cache"
            spec_cfg = SpeculationConfig(strategy="ngram-cache")
    elif effective_spec == "draft-mtp":
        spec_cfg = SpeculationConfig(
            strategy="draft-mtp",
            draft_n_max=draft_max,
            use_mtp_head=True,
        )
    elif effective_spec in {
        "ngram-cache",
        "ngram-mod",
        "ngram-simple",
        "ngram-map-k",
        "ngram-map-k4v",
    }:
        spec_cfg = SpeculationConfig(strategy=effective_spec)  # type: ignore[arg-type]
    else:
        effective_spec = "none"
        if (
            model.supports_mtp
            and not disable_repack
            and dispatch.gpu_layers == 0
            and adapter.name == "ik_llama"
        ):
            effective_spec = "draft-mtp"
            spec_cfg = SpeculationConfig(
                strategy="draft-mtp",
                draft_n_max=3,
                use_mtp_head=True,
            )

    if binary_path is None:
        warnings.append(
            f"Backend binary for '{adapter.name}' ({mode} mode) was not found. "
            f"Install via 'nadia backend install {adapter.name} --prebuilt' or register a binary."
        )

    resolved_mmproj = resolve_mmproj_path(model, override=mmproj_path)
    resolved_lora = resolve_lora_path(model, override=lora_path)
    if resolved_lora is None and not lora_path and model.lora_hf_filename:
        cand_lora = (
            resolved_model_path if resolved_model_path.is_dir() else resolved_model_path.parent
        ) / model.lora_hf_filename
        if cand_lora.is_file():
            resolved_lora = cand_lora
    if model.lora_hf_filename and resolved_lora is None:
        warnings.append(
            f"Required LoRA adapter '{model.lora_hf_filename}' not found locally; "
            f"run 'nadia models download {model.id}' to download it."
        )

    launch_spec = BackendLaunchSpec(
        model_id=model.id,
        model_path=resolved_model_path,
        binary_path=binary_path,
        ctx_tokens=ctx_tokens,
        kv_quant=resolved_kv_quant,
        supports_thinking_toggle=model.supports_thinking_toggle,
        thinking_disabled=no_think,
        is_moe=model.requires_moe_streaming,
        disable_repack=disable_repack,
        load_mode=resolved_load_mode,
        lazy_ple_tensors=lazy_ple,
        cache_prompt=True,
        cache_ram_mib=cache_ram_mib,
        cache_reuse_min=256,
        no_warmup=True,
        batch_size=512 if profile.ram_tier in {RamTier.TIER_4GB, RamTier.TIER_8GB} else None,
        speculation=spec_cfg,
        slot_save_path=slot_save_path,
        mmproj_path=resolved_mmproj,
        lora_path=resolved_lora,
        rpc_peers=list(rpc_peers or []),
        threads=threads,
        prompt=prompt,
        max_tokens=max_tokens,
    )

    if mode == "serve":
        cmd, env = adapter.build_server_cmd(
            launch_spec, profile, dispatch, residency, host=host, port=port
        )
    else:
        cmd, env = adapter.build_chat_cmd(launch_spec, profile, dispatch, residency)

    return DeploymentPlan(
        model=model,
        backend=adapter.name,
        binary_path=binary_path,
        model_path=resolved_model_path,
        command=cmd,
        env=env,
        ctx_tokens=ctx_tokens,
        kv_quant=resolved_kv_quant,
        offload_mode=dispatch.device,
        gpu_layers=dispatch.gpu_layers,
        allow_mlock=residency.use_mlock,
        thinking_disabled=no_think,
        est_ram_gb=rec.est_total_ram_gb,
        est_tok_s=rec.est_tok_s,
        spec_type=effective_spec,
        slot_save_path=slot_save_path,
        mmproj_path=resolved_mmproj,
        lora_path=resolved_lora,
        mode=mode,
        warnings=warnings,
    )
