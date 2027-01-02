"""Model caching and resumable Hugging Face download helper (single file or snapshot)."""

from __future__ import annotations

import os
import re
from pathlib import Path

import psutil

from nadia.catalog.schema import ModelSpec

_SPLIT_GGUF_RE = re.compile(
    r"^(?P<prefix>.+)-(?P<idx>\d{5})-of-(?P<total>\d{5})\.gguf$",
    re.IGNORECASE,
)


def expand_split_gguf_filenames(hf_filename: str) -> list[str]:
    """Expand a multi-shard GGUF filename into all ordered shard paths."""
    match = _SPLIT_GGUF_RE.match(hf_filename)
    if not match:
        return [hf_filename]
    total = int(match.group("total"))
    if total <= 1:
        return [hf_filename]
    prefix = match.group("prefix")
    return [f"{prefix}-{i:05d}-of-{total:05d}.gguf" for i in range(1, total + 1)]


def _model_root_dir(model: ModelSpec, models_dir: Path | None = None) -> Path:
    base = models_dir if models_dir is not None else (get_nadia_home() / "models")
    return base / model.id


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


def resolve_mmproj_path(
    model: ModelSpec,
    models_dir: Path | None = None,
    override: Path | str | None = None,
) -> Path | None:
    """Resolve an optional vision projector (--mmproj) GGUF path if present locally."""
    if override:
        cand = Path(override).expanduser()
        return cand if cand.is_file() else None
    model_path = resolve_model_path(model, models_dir)
    model_dir = model_path if model_path.is_dir() else model_path.parent
    model_root = _model_root_dir(model, models_dir)
    search_dirs = [model_dir]
    if model_root != model_dir:
        search_dirs.append(model_root)
    if model.mmproj_hf_filename:
        for d in search_dirs:
            cand = d / model.mmproj_hf_filename
            if cand.is_file():
                return cand
    for d in search_dirs:
        if d.is_dir():
            matches = sorted(d.glob("*mmproj*.gguf"))
            if matches:
                return matches[0]
    return None


def resolve_lora_path(
    model: ModelSpec,
    models_dir: Path | None = None,
    override: Path | str | None = None,
) -> Path | None:
    """Resolve a companion LoRA adapter (--lora) GGUF path if present locally."""
    if override:
        cand = Path(override).expanduser()
        return cand if cand.is_file() else None
    model_path = resolve_model_path(model, models_dir)
    model_dir = model_path if model_path.is_dir() else model_path.parent
    if model.lora_hf_filename:
        cand = model_dir / model.lora_hf_filename
        if cand.is_file():
            return cand
    return None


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
        if model.local_path:
            raise FileNotFoundError(f"Configured local model path does not exist: {target}")
        if not model.hf_repo or not model.hf_filename:
            raise ValueError(
                f"Model '{model.id}' does not define a Hugging Face repo/filename. "
                "Download it manually and register its local path via 'nadia models add'."
            )
        target.mkdir(parents=True, exist_ok=True)
        free_gb = psutil.disk_usage(str(target)).free / (1024**3)
        if free_gb < model.disk_gb + 0.5:
            raise RuntimeError(
                f"Insufficient disk space to download '{model.id}' "
                f"(requires ~{model.disk_gb:.2f} GB + 0.5 GB buffer, only {free_gb:.2f} GB free)."
            )
        from huggingface_hub import snapshot_download

        snapshot_download(repo_id=model.hf_repo, local_dir=str(target))
        return target

    model_root = _model_root_dir(model, models_dir)
    lora_target = model_root / model.lora_hf_filename if model.lora_hf_filename else None
    lora_missing = lora_target is not None and not lora_target.exists()

    if model.local_path:
        missing_shards: list[str] = []
        if not target.exists():
            raise FileNotFoundError(f"Configured local model path does not exist: {target}")
    else:
        shard_names = (
            expand_split_gguf_filenames(model.hf_filename)
            if model.hf_filename
            else [target.name]
        )
        missing_shards = [s for s in shard_names if not (model_root / s).exists()]

    if not missing_shards and not lora_missing:
        return target

    if missing_shards:
        if not model.hf_repo or not model.hf_filename:
            raise ValueError(
                f"Model '{model.id}' does not define a Hugging Face repo/filename. "
                "Download it manually and register its local path via 'nadia models add'."
            )

        model_root.mkdir(parents=True, exist_ok=True)
        free_gb = psutil.disk_usage(str(model_root)).free / (1024**3)
        if free_gb < model.disk_gb + 0.5:
            raise RuntimeError(
                f"Insufficient disk space to download '{model.id}' "
                f"(requires ~{model.disk_gb:.2f} GB + 0.5 GB buffer, only {free_gb:.2f} GB free)."
            )

        from huggingface_hub import hf_hub_download

        for shard in missing_shards:
            hf_hub_download(
                repo_id=model.hf_repo,
                filename=shard,
                local_dir=str(model_root),
            )

    if lora_missing and model.lora_hf_filename:
        lora_repo = model.lora_hf_repo or model.hf_repo
        if not lora_repo:
            raise ValueError(
                f"Model '{model.id}' requires LoRA '{model.lora_hf_filename}' "
                "but defines no Hugging Face repo."
            )
        model_root.mkdir(parents=True, exist_ok=True)
        from huggingface_hub import hf_hub_download

        hf_hub_download(
            repo_id=lora_repo,
            filename=model.lora_hf_filename,
            local_dir=str(model_root),
        )

    return target
