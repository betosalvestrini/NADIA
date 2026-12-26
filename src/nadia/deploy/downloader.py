"""Model caching and resumable Hugging Face download helper (single file or snapshot)."""

from __future__ import annotations

import os
from pathlib import Path

import psutil

from nadia.catalog.schema import ModelSpec


def get_nadia_home() -> Path:
    return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))


def resolve_model_path(model: ModelSpec, models_dir: Path | None = None) -> Path:
    if model.local_path:
        return Path(model.local_path).expanduser()
    base = models_dir if models_dir is not None else (get_nadia_home() / "models")
    if model.hf_filename == "*":
        return base / model.id
    filename = model.hf_filename or f"{model.id}.gguf"
    return base / model.id / filename


def ensure_model_downloaded(
    model: ModelSpec,
    models_dir: Path | None = None,
    dry_run: bool = False,
) -> Path:
    target = resolve_model_path(model, models_dir)
    if dry_run:
        return target
    if model.hf_filename == "*":
        if target.exists() and any(target.iterdir()):
            return target
    elif target.exists():
        return target

    if model.local_path:
        raise FileNotFoundError(f"Configured local model path does not exist: {target}")

    if not model.hf_repo or not model.hf_filename:
        raise ValueError(
            f"Model '{model.id}' does not define a Hugging Face repo/filename. "
            "Download it manually and register its local path via 'nadia models add'."
        )

    parent_dir = target if model.hf_filename == "*" else target.parent
    parent_dir.mkdir(parents=True, exist_ok=True)
    free_gb = psutil.disk_usage(str(parent_dir)).free / (1024**3)
    if free_gb < model.disk_gb + 0.5:
        raise RuntimeError(
            f"Insufficient disk space to download '{model.id}' "
            f"(requires ~{model.disk_gb:.2f} GB + 0.5 GB buffer, only {free_gb:.2f} GB free)."
        )

    if model.hf_filename == "*":
        from huggingface_hub import snapshot_download

        snapshot_download(repo_id=model.hf_repo, local_dir=str(target))
        return target

    from huggingface_hub import hf_hub_download

    downloaded = hf_hub_download(
        repo_id=model.hf_repo,
        filename=model.hf_filename,
        local_dir=str(target.parent),
    )
    return Path(downloaded)
