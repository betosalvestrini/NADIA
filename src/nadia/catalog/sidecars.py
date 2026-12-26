"""Hardware-aware multimodal sidecar catalog (Layer 5 OCR & Layer 6 Voice I/O)."""

from __future__ import annotations

from enum import Enum
from importlib.resources import files
from typing import Literal

import yaml
from pydantic import BaseModel, Field

from nadia.catalog.recommender import recommend_models
from nadia.catalog.schema import CompatibilityStatus, ModelRecommendation
from nadia.hardware.governor import compute_memory_budget
from nadia.hardware.models import HardwareProfile, MemoryBudget, RamTier

_TIER_ORDER = {
    RamTier.TIER_4GB: 0,
    RamTier.TIER_8GB: 1,
    RamTier.TIER_12_16GB: 2,
    RamTier.TIER_16GB_PLUS: 3,
}

_STATUS_RANK = {
    CompatibilityStatus.OPTIMAL: 0,
    CompatibilityStatus.COMPATIBLE: 1,
    CompatibilityStatus.TIGHT: 2,
    CompatibilityStatus.INCOMPATIBLE: 3,
}

ExecutionPolicy = Literal[
    "spawn_and_release",
    "unload_between_turns",
    "on_demand",
    "warm_resident",
    "always_on",
]


class SidecarKind(str, Enum):
    """Multimodal sidecar role inside the six-layer N.A.D.I.A. architecture."""

    OCR = "ocr"
    VAD = "vad"
    STT = "stt"
    TTS = "tts"
    VOICE_SUITE = "voice_suite"


class SidecarSpec(BaseModel):
    """Catalog entry for a lightweight CPU-first OCR or Voice sidecar."""

    id: str
    name: str
    kind: SidecarKind
    runtime: str
    min_tier: RamTier
    disk_gb: float = Field(gt=0)
    ram_gb: float = Field(gt=0)
    zero_residency: bool = False
    realtime_factor_hint: str = ""
    upstream_repo: str = ""
    notes: str = ""


class SidecarRecommendation(BaseModel):
    """Evaluated compatibility and residency policy for a multimodal sidecar."""

    sidecar: SidecarSpec
    status: CompatibilityStatus
    execution_policy: ExecutionPolicy
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class FullStackRecommendation(BaseModel):
    """Unified 6-layer local assistant stack matched to the host hardware."""

    ram_tier: RamTier
    budget_gb: float
    llm: ModelRecommendation | None = None
    ocr: SidecarRecommendation | None = None
    vad: SidecarRecommendation | None = None
    stt: SidecarRecommendation | None = None
    tts: SidecarRecommendation | None = None
    total_disk_gb: float = 0.0
    steady_state_ram_gb: float = 0.0
    peak_transient_ram_gb: float = 0.0
    fits_steady_state_budget: bool = True
    warnings: list[str] = Field(default_factory=list)


def load_sidecars() -> list[SidecarSpec]:
    """Load built-in multimodal sidecar catalog from sidecars.yaml."""
    raw = files("nadia.catalog").joinpath("sidecars.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw) or {}
    return [SidecarSpec.model_validate(item) for item in data.get("sidecars", [])]


def _pick_execution_policy(sidecar: SidecarSpec, profile: HardwareProfile) -> ExecutionPolicy:
    if sidecar.kind == SidecarKind.OCR:
        # Optical recall workers are always spawned on demand and immediately released.
        return "spawn_and_release"
    if sidecar.kind == SidecarKind.VAD:
        return "always_on"
    if sidecar.kind == SidecarKind.STT:
        if profile.ram_tier == RamTier.TIER_4GB or sidecar.zero_residency:
            return "unload_between_turns"
        return "on_demand"
    if sidecar.kind == SidecarKind.TTS:
        if sidecar.ram_gb <= 0.10:
            return "warm_resident"
        return "on_demand"
    # voice_suite
    return (
        "on_demand"
        if profile.ram_tier in {RamTier.TIER_4GB, RamTier.TIER_8GB}
        else "warm_resident"
    )


def evaluate_sidecar(
    sidecar: SidecarSpec,
    profile: HardwareProfile,
    budget: MemoryBudget | None = None,
) -> SidecarRecommendation:
    """Evaluate a single OCR/VAD/STT/TTS sidecar against host hardware."""
    mem_budget = budget if budget is not None else compute_memory_budget(profile)
    policy = _pick_execution_policy(sidecar, profile)
    reasons: list[str] = []
    warnings: list[str] = []

    host_rank = _TIER_ORDER[profile.ram_tier]
    min_rank = _TIER_ORDER[sidecar.min_tier]

    if sidecar.disk_gb > profile.free_disk_gb:
        status = CompatibilityStatus.INCOMPATIBLE
        reasons.append(
            f"Requires {sidecar.disk_gb:.3f} GB disk, only {profile.free_disk_gb:.2f} GB free."
        )
    elif host_rank < min_rank:
        status = CompatibilityStatus.INCOMPATIBLE
        reasons.append(
            f"Targets {sidecar.min_tier.value}+ tier; host is {profile.ram_tier.value}."
        )
    elif sidecar.ram_gb > mem_budget.total_model_budget_gb:
        status = CompatibilityStatus.INCOMPATIBLE
        reasons.append(
            f"Peak RAM ({sidecar.ram_gb:.2f} GB) exceeds safe budget "
            f"({mem_budget.total_model_budget_gb:.2f} GB)."
        )
    elif host_rank == min_rank and sidecar.ram_gb > 0.35 and profile.ram_tier == RamTier.TIER_4GB:
        status = CompatibilityStatus.TIGHT
        reasons.append("Runnable on 4 GB host only when unloaded between turns.")
    elif sidecar.ram_gb <= 0.20 or (sidecar.zero_residency and sidecar.kind != SidecarKind.OCR):
        status = CompatibilityStatus.OPTIMAL
        reasons.append(f"Lightweight ({sidecar.ram_gb * 1024:.0f} MB) with policy={policy}.")
    else:
        status = CompatibilityStatus.COMPATIBLE
        reasons.append(f"Fits {profile.ram_tier.value} tier with policy={policy}.")

    if sidecar.kind == SidecarKind.OCR and sidecar.ram_gb > 0.20:
        warnings.append(
            f"Transient OCR RAM ({sidecar.ram_gb * 1024:.0f} MB) exceeds the 200 MB "
            "Phase 4 gate target; prefer indra-ocr or myna-ocr on tight hosts."
        )

    if (
        sidecar.kind == SidecarKind.STT
        and profile.ram_tier == RamTier.TIER_4GB
        and status != CompatibilityStatus.INCOMPATIBLE
    ):
        reasons.append("Unload STT worker between turns to preserve pinned LLM weights.")

    return SidecarRecommendation(
        sidecar=sidecar,
        status=status,
        execution_policy=policy,
        reasons=reasons,
        warnings=warnings,
    )


def recommend_sidecars(
    profile: HardwareProfile,
    sidecars: list[SidecarSpec] | None = None,
    kind: SidecarKind | None = None,
    include_incompatible: bool = False,
) -> list[SidecarRecommendation]:
    """Filter, evaluate, and rank OCR/Voice sidecars for the host hardware."""
    items = sidecars if sidecars is not None else load_sidecars()
    budget = compute_memory_budget(profile)
    results: list[SidecarRecommendation] = []
    for spec in items:
        if kind is not None and spec.kind != kind:
            continue
        rec = evaluate_sidecar(spec, profile, budget)
        if not include_incompatible and rec.status == CompatibilityStatus.INCOMPATIBLE:
            continue
        results.append(rec)

    results.sort(
        key=lambda r: (
            _STATUS_RANK[r.status],
            r.sidecar.ram_gb,
            r.sidecar.disk_gb,
        )
    )
    return results


def recommend_full_stack(
    profile: HardwareProfile,
    task: str | None = None,
) -> FullStackRecommendation:
    """Assemble a complete 6-layer assistant stack (LLM + OCR + VAD + STT + TTS)."""
    budget = compute_memory_budget(profile)
    llms = recommend_models(profile, task=task)
    sidecars = load_sidecars()

    def _best(kind: SidecarKind) -> SidecarRecommendation | None:
        ranked = recommend_sidecars(profile, sidecars=sidecars, kind=kind)
        return ranked[0] if ranked else None

    best_llm = llms[0] if llms else None
    best_ocr = _best(SidecarKind.OCR)
    best_vad = _best(SidecarKind.VAD)
    best_stt = _best(SidecarKind.STT)
    best_tts = _best(SidecarKind.TTS)

    total_disk = 0.0
    steady_ram = 0.0
    transient_spike = 0.0

    if best_llm:
        total_disk += best_llm.model.disk_gb
        steady_ram += best_llm.model.active_ram_gb + budget.kv_cache_gb
    for item in (best_vad, best_tts):
        if item:
            total_disk += item.sidecar.disk_gb
            if item.execution_policy in {"always_on", "warm_resident"}:
                steady_ram += item.sidecar.ram_gb
    for item in (best_ocr, best_stt):
        if item:
            total_disk += item.sidecar.disk_gb
            transient_spike = max(transient_spike, item.sidecar.ram_gb)

    steady_ram = round(steady_ram, 2)
    peak_ram = round(steady_ram + transient_spike, 2)
    total_disk = round(total_disk, 3)

    warnings: list[str] = []
    fits = steady_ram <= budget.total_model_budget_gb
    if not fits:
        warnings.append(
            f"Steady-state RAM ({steady_ram:.2f} GB) slightly exceeds safe budget "
            f"({budget.total_model_budget_gb:.2f} GB); pick a smaller LLM or unload TTS."
        )
    if peak_ram > profile.available_ram_gb:
        warnings.append(
            f"Peak transient RAM ({peak_ram:.2f} GB) exceeds currently free RAM "
            f"({profile.available_ram_gb:.2f} GB); ensure STT/OCR run one at a time."
        )

    return FullStackRecommendation(
        ram_tier=profile.ram_tier,
        budget_gb=budget.total_model_budget_gb,
        llm=best_llm,
        ocr=best_ocr,
        vad=best_vad,
        stt=best_stt,
        tts=best_tts,
        total_disk_gb=total_disk,
        steady_state_ram_gb=steady_ram,
        peak_transient_ram_gb=peak_ram,
        fits_steady_state_budget=fits,
        warnings=warnings,
    )
