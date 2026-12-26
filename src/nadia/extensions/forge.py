"""Phase 4 extension contract: Model Forge (imatrix & QAT distillation)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class ForgeJob:
    """Offline quantization or QAT distillation job description."""

    source_model: str
    output_dir: Path
    recipe: str  # e.g. 'ik_imatrix_iq3', 'bitdistiller_ternary', 'efficientqat_2bit'
    keep_router_high_precision: bool = True


class ModelForge(Protocol):
    """Contract for optional offline imatrix/QAT/MoE model preparation."""

    def plan_job(self, job: ForgeJob) -> list[str]:
        """Return CLI commands required to execute the forge job."""
        ...
