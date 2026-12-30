"""Phase 6C (Model Forge): Regression & repetition-collapse gate before model promotion."""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel

from nadia.deploy.downloader import get_nadia_home
from nadia.state_io import atomic_write_json

_WORD_RE = re.compile(r"[a-z0-9]+")


class ForgeVerifyResult(BaseModel):
    """Verification outcome gating promotion of a custom quantized GGUF."""

    model_path: str
    pass_rate: float
    min_quality: float
    repetition_collapsed: bool
    passed: bool
    promoted_path: str | None = None
    notes: list[str] = []


def detect_repetition_collapse(text: str, *, min_repeat_ratio: float = 0.65) -> bool:
    """Detect degenerate looping outputs (like generic llama.cpp TQ2_0 BitNet loops)."""
    tokens = _WORD_RE.findall((text or "").lower())
    if len(tokens) < 18:
        return False
    unique_ratio = len(set(tokens)) / len(tokens)
    if (1.0 - unique_ratio) >= min_repeat_ratio:
        return True
    # Also flag 4-word n-gram repeated >= 4 times.
    ngrams: dict[tuple[str, ...], int] = {}
    for i in range(len(tokens) - 3):
        g = tuple(tokens[i : i + 4])
        ngrams[g] = ngrams.get(g, 0) + 1
        if ngrams[g] >= 4:
            return True
    return False


def _register_custom_model(model_id: str, dest_gguf: Path, home: Path) -> None:
    custom_yaml = home / "custom_models.yaml"
    existing: dict[str, Any] = {"models": []}
    if custom_yaml.is_file():
        loaded = yaml.safe_load(custom_yaml.read_text(encoding="utf-8"))
        if isinstance(loaded, dict) and isinstance(loaded.get("models"), list):
            existing = loaded
    disk_gb = round(dest_gguf.stat().st_size / (1024**3), 2)
    entry = {
        "id": model_id,
        "name": f"Forged {model_id}",
        "family": "custom",
        "arch": "dense",
        "total_params_b": 3.0,
        "active_params_b": 3.0,
        "disk_gb": max(disk_gb, 0.1),
        "active_ram_gb": max(round(disk_gb + 0.6, 2), 0.5),
        "preferred_backend": "ik_llama",
        "hf_repo": "local/forge",
        "hf_filename": dest_gguf.name,
        "notes": "Promoted via nadia forge verify.",
    }
    models = [m for m in existing["models"] if m.get("id") != model_id]
    models.append(entry)
    custom_yaml.parent.mkdir(parents=True, exist_ok=True)
    custom_yaml.write_text(yaml.safe_dump({"models": models}, sort_keys=False), encoding="utf-8")


def verify_forged_model(
    model_path: Path,
    *,
    pass_rate: float,
    sample_outputs: list[str],
    min_quality: float = 0.75,
    promote: bool = False,
    model_id: str | None = None,
    nadia_home: Path | None = None,
) -> ForgeVerifyResult:
    """Enforce quality floor & zero repetition collapse before optional promotion."""
    path = Path(model_path)
    collapsed = any(detect_repetition_collapse(txt) for txt in sample_outputs)
    notes: list[str] = []
    if pass_rate < min_quality:
        notes.append(f"Quality pass rate {pass_rate:.2f} below floor {min_quality:.2f}.")
    if collapsed:
        notes.append("Detected repetition-loop collapse in sample output(s).")
    passed = (pass_rate >= min_quality) and not collapsed
    promoted_path: str | None = None
    if passed and promote and path.is_file():
        home = nadia_home if nadia_home is not None else get_nadia_home()
        models_dir = home / "models"
        models_dir.mkdir(parents=True, exist_ok=True)
        dest = models_dir / path.name
        if path.resolve() != dest.resolve():
            shutil.copy2(path, dest)
        cid = (model_id or path.stem).strip().lower().replace("_", "-")
        _register_custom_model(cid, dest, home)
        atomic_write_json(
            home / "forge_last_verify.json",
            {"model_id": cid, "path": str(dest), "pass_rate": pass_rate, "passed": True},
        )
        promoted_path = str(dest)
    return ForgeVerifyResult(
        model_path=str(path),
        pass_rate=round(pass_rate, 3),
        min_quality=min_quality,
        repetition_collapsed=collapsed,
        passed=passed,
        promoted_path=promoted_path,
        notes=notes,
    )
