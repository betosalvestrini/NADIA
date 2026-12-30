"""Phase 6C (Model Forge): Optional external plugin hooks for BitDistiller / EfficientQAT."""

from __future__ import annotations

import subprocess
from pathlib import Path

from pydantic import BaseModel, Field


class QatHookSpec(BaseModel):
    """External QAT command contract (keeps heavy ML/PyTorch deps out of core NADIA)."""

    name: str
    executable: str
    args: list[str] = Field(default_factory=list)


def build_qat_hook_command(hook: QatHookSpec, *, model_path: Path, out_dir: Path) -> list[str]:
    """Validate hook target exists and assemble the subprocess command."""
    exe = Path(hook.executable)
    if not exe.exists():
        raise FileNotFoundError(f"QAT hook executable not found: {exe}")
    return [str(exe), *hook.args, "--model", str(model_path), "--out", str(out_dir)]


def run_external_qat_hook(
    hook: QatHookSpec,
    *,
    model_path: Path,
    out_dir: Path,
    timeout_s: float = 3600.0,
) -> subprocess.CompletedProcess[str]:
    """Run an opt-in external QAT pipeline subprocess."""
    cmd = build_qat_hook_command(hook, model_path=model_path, out_dir=out_dir)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
