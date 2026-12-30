"""Phase 6C (Model Forge): Calibration corpus builder & llama-imatrix wrapper."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from nadia.deploy.downloader import get_nadia_home

_ALLOWED_CORPUS_EXTS = {".txt", ".md", ".py", ".js", ".ts", ".json", ".yaml", ".yml"}


def find_forge_binary(name: str) -> str | None:
    """Locate `llama-imatrix` or `llama-quantize` under ~/.nadia/bin/ or PATH."""
    bin_dir = get_nadia_home() / "bin"
    for cand_dir in (bin_dir / "ik_llama", bin_dir / "ik_llama_opencl_adreno", bin_dir):
        for suffix in ("", ".exe"):
            cand = cand_dir / f"{name}{suffix}"
            if cand.is_file():
                return str(cand)
    return shutil.which(name)


def build_calibration_corpus(
    corpus_dir: Path,
    out_file: Path,
    *,
    max_bytes: int = 2_000_000,
) -> tuple[Path, int]:
    """Concatenate opt-in text/code files into a bounded calibration corpus file."""
    src = Path(corpus_dir)
    if not src.is_dir():
        raise FileNotFoundError(f"Corpus directory not found: {src}")
    out = Path(out_file)
    out.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    files_used = 0
    with out.open("w", encoding="utf-8") as fh:
        for fp in sorted(src.rglob("*")):
            if not fp.is_file() or fp.suffix.lower() not in _ALLOWED_CORPUS_EXTS:
                continue
            chunk = fp.read_text(encoding="utf-8", errors="ignore")
            enc_len = len(chunk.encode("utf-8"))
            if written + enc_len > max_bytes:
                remain = max(max_bytes - written, 0)
                if remain > 0:
                    fh.write(chunk[:remain])
                    written += remain
                    files_used += 1
                break
            fh.write(chunk + "\n\n")
            written += enc_len + 2
            files_used += 1
    return out, files_used


def build_imatrix_cmd(
    *,
    model_path: Path,
    corpus_file: Path,
    out_path: Path,
    binary: str | None = None,
    ctx_size: int = 512,
    chunks: int = 32,
    threads: int = 4,
) -> list[str]:
    """Build reproducible `llama-imatrix` CLI command."""
    exe = binary or find_forge_binary("llama-imatrix") or "llama-imatrix"
    return [
        exe,
        "-m",
        str(model_path),
        "-f",
        str(corpus_file),
        "-o",
        str(out_path),
        "-c",
        str(ctx_size),
        "--chunks",
        str(chunks),
        "-t",
        str(max(threads, 1)),
    ]


def run_imatrix(cmd: list[str], timeout_s: float = 1800.0) -> subprocess.CompletedProcess[str]:
    """Execute `llama-imatrix` command with bounded timeout."""
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_s, check=False)
