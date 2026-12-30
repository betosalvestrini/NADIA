"""Phase 6C (Model Forge): Validated mixed-bit quantization recipes for llama-quantize."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from nadia.forge.imatrix import find_forge_binary

QUANT_RECIPES: dict[str, dict[str, Any]] = {
    "iq2_xs_safe": {
        "base_type": "IQ2_XS",
        "description": "Ultra-compact 2-bit imatrix quant protecting embeddings & output head.",
        "extra_flags": ["--token-embedding-type", "q6_K", "--output-tensor-type", "q6_K"],
    },
    "iq3_xxs_safe": {
        "base_type": "IQ3_XXS",
        "description": "Balanced 3-bit imatrix quant for 4-8 GB laptops.",
        "extra_flags": ["--token-embedding-type", "q6_K", "--output-tensor-type", "q6_K"],
    },
    "q4_k_m_attn_q8": {
        "base_type": "Q4_K_M",
        "description": "Quality-focused 4-bit quant keeping embeddings/output at Q8_0.",
        "extra_flags": ["--token-embedding-type", "q8_0", "--output-tensor-type", "q8_0"],
    },
    "q4_k_m_standard": {
        "base_type": "Q4_K_M",
        "description": "Standard balanced Q4_K_M quant.",
        "extra_flags": [],
    },
}


def build_quantize_cmd(
    *,
    model_path: Path,
    out_path: Path,
    recipe: str = "q4_k_m_standard",
    imatrix_path: Path | None = None,
    binary: str | None = None,
) -> list[str]:
    """Build validated `llama-quantize` command from a named recipe."""
    key = recipe.strip().lower()
    if key not in QUANT_RECIPES:
        valid = ", ".join(sorted(QUANT_RECIPES))
        raise ValueError(f"Unknown forge recipe '{recipe}'. Valid: {valid}.")
    spec = QUANT_RECIPES[key]
    exe = binary or find_forge_binary("llama-quantize") or "llama-quantize"
    cmd = [exe]
    if imatrix_path is not None:
        cmd.extend(["--imatrix", str(imatrix_path)])
    cmd.extend(spec["extra_flags"])
    cmd.extend([str(model_path), str(out_path), str(spec["base_type"])])
    return cmd


def run_quantize(cmd: list[str], timeout_s: float = 1800.0) -> subprocess.CompletedProcess[str]:
    """Execute `llama-quantize` command with bounded timeout."""
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
