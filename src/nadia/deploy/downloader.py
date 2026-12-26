"""Model caching and resumable Hugging Face download helper."""

from __future__ import annotations

import os
from pathlib import Path

import psutil

from nadia.catalog.schema import ModelSpec


def get_nadia_home() -> Path:
    """Return N.A.D.I.A. state root directory."""
    return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))


def resolve_model_path(model: ModelSpec, models_dir: Path | None = None) -> Path:
    """Compute the expected local filesystem path for a model without downloading."""
    if model.local_path:
        return Path(model.local_path).expanduser()
    base = models_dir if models_dir is not None else (get_nadia_home() / "models")
    filename = model.hf_filename or f"{model.id}.gguf"
    return base / model.id / filename


def ensure_model_downloaded(
    model: ModelSpec,
    models_dir: Path | None = None,
    dry_run: bool = False,
) -> Path:
    """Verify disk headroom and fetch a model GGUF from Hugging Face if needed."""
    target = resolve_model_path(model, models_dir)
    if target.exists() or dry_run:
        return target

    if model.local_path:
        raise FileNotFoundError(f"Configured local model path does not exist: {target}")

    if not model.hf_repo or not model.hf_filename:
        raise ValueError(
            f"Model '{model.id}' does not define a Hugging Face repo/filename. "
            "Download it manually and register its local path via 'nadia models add'."
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    free_gb = psutil.disk_usage(str(target.parent)).free / (1024**3)
    if free_gb < model.disk_gb + 0.5:
        raise RuntimeError(
            f"Insufficient disk space to download '{model.id}' "
            f"(requires ~{model.disk_gb:.2f} GB + 0.5 GB buffer, only {free_gb:.2f} GB free)."
        )

    from huggingface_hub import hf_hub_download

    downloaded = hf_hub_download(
        repo_id=model.hf_repo,
        filename=model.hf_filename,
        local_dir=str(target.parent),
    )
    return Path(downloaded)
