"""Phase 6C (Model Forge): Reproducible imatrix, quantization, QAT hooks & quality gate."""

from nadia.forge.imatrix import build_calibration_corpus, build_imatrix_cmd, find_forge_binary
from nadia.forge.qat_hooks import QatHookSpec, build_qat_hook_command, run_external_qat_hook
from nadia.forge.quantize import QUANT_RECIPES, build_quantize_cmd, run_quantize
from nadia.forge.verify import (
    ForgeVerifyResult,
    detect_repetition_collapse,
    verify_forged_model,
)

__all__ = [
    "QUANT_RECIPES",
    "ForgeVerifyResult",
    "QatHookSpec",
    "build_calibration_corpus",
    "build_imatrix_cmd",
    "build_qat_hook_command",
    "build_quantize_cmd",
    "detect_repetition_collapse",
    "find_forge_binary",
    "run_external_qat_hook",
    "run_quantize",
    "verify_forged_model",
]
