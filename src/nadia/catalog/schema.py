"""Schema definitions for the N.A.D.I.A. model catalog and recommendations."""

from __future__ import annotations

from enum import Enum

from nadia_profiler import RamTier
from pydantic import BaseModel, Field


class QuantTier(str, Enum):
    """Quantization/storage tier from the N.A.D.I.A. specification."""

    A = "A"  # Native 1.58-bit / 1-bit ternary QAT models
    B = "B"  # Generic GGUF (Q4_K_M / IQ_K / trellis)
    C = "C"  # Disk-light serialization (CTranslate2 / OpenVINO IR)


class ModelArch(str, Enum):
    """Execution architecture class."""

    TERNARY = "ternary"
    DENSE = "dense"
    SPARSE_MOE = "sparse_moe"


class CompatibilityStatus(str, Enum):
    """Hardware compatibility verdict for a model on a given host."""

    OPTIMAL = "optimal"
    COMPATIBLE = "compatible"
    TIGHT = "tight"
    INCOMPATIBLE = "incompatible"


class ModelSpec(BaseModel):
    """Single deployable model entry in the N.A.D.I.A. catalog."""

    id: str
    name: str
    arch: ModelArch
    quant_tier: QuantTier
    quant_format: str
    min_tier: RamTier
    disk_gb: float = Field(gt=0)
    active_ram_gb: float = Field(gt=0)
    total_params_b: float = Field(gt=0)
    active_params_b: float = Field(gt=0)
    preferred_backend: str
    fallback_backends: list[str] = Field(default_factory=list)
    requires_mmap: bool = False
    requires_moe_streaming: bool = False
    supports_thinking_toggle: bool = False
    supports_mtp: bool = False
    supports_vision: bool = False
    mmproj_hf_repo: str | None = None
    mmproj_hf_filename: str | None = None
    lora_hf_repo: str | None = None
    lora_hf_filename: str | None = None
    kv_quant_default: str = "q8_0"
    max_context: int = Field(default=32768, ge=512)
    kv_mb_per_1k_f16: float | None = Field(default=None, gt=0)
    hf_repo: str | None = None
    hf_filename: str | None = None
    local_path: str | None = None
    tasks: list[str] = Field(default_factory=list)
    notes: str = ""
    is_custom: bool = False


class ModelRecommendation(BaseModel):
    """Evaluated compatibility, speed estimate, and runtime strategy for a model."""

    model: ModelSpec
    status: CompatibilityStatus
    est_tok_s: float = Field(ge=0)
    recommended_backend: str
    recommended_offload: str
    recommended_ctx: int
    est_total_ram_gb: float = Field(ge=0)
    reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
