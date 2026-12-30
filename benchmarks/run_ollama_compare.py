"""Apples-to-apples Ollama benchmark merged into v0.7.1 full comparison JSON.

Uses each model's exact local GGUF file via a temporary Modelfile inside an isolated
OLLAMA_MODELS directory, removes each imported model immediately after measuring so
free disk space is preserved, and records exact tok/s, TTFT, and process-tree RSS.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks._common import bytes_to_gib, kill_proc_tree, proc_rss_bytes, wait_http  # noqa: E402
from nadia.catalog.recommender import find_model  # noqa: E402
from nadia.deploy.downloader import resolve_model_path  # noqa: E402

COMP_JSON = (
    REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_v071_full_comparison.json"
)
OLLAMA_PORT = 11435
OLLAMA_URL = f"http://127.0.0.1:{OLLAMA_PORT}"
TMP_TAG = "nadia-bench-tmp"
BENCH_PROMPT = (
    "Explain in three concise sentences why memory bandwidth limits local LLM "
    "token generation speed on laptops."
)


def _find_ollama() -> Path | None:
    which = shutil.which("ollama")
    if which:
        return Path(which)
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
        Path.home() / ".nadia" / "bin" / "ollama" / "ollama.exe",
    ]
    for c in candidates:
        if c.is_file():
            return c
    return None


def _pct_delta(new: float, base: float) -> float:
    return round(((new - base) / base) * 100.0, 2) if base > 0 else 0.0


def _ollama_chat(client: httpx.Client, prompt: str, max_tokens: int) -> dict[str, Any]:
    r = client.post(
        "/api/chat",
        json={
            "model": TMP_TAG,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"temperature": 0.0, "num_predict": max_tokens},
        },
        timeout=240.0,
    )
    r.raise_for_status()
    d = r.json()
    eval_count = float(d.get("eval_count") or 0)
    eval_dur_s = float(d.get("eval_duration") or 0) / 1e9
    prompt_ms = float(d.get("prompt_eval_duration") or 0) / 1e6
    tok_s = (eval_count / eval_dur_s) if eval_dur_s > 0 else 0.0
    return {"tok_s": round(tok_s, 2), "ttft_ms": round(prompt_ms, 1)}


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge Ollama benchmark into comparison JSON.")
    parser.add_argument(
        "--json",
        dest="json_path",
        type=Path,
        default=COMP_JSON,
        help="Target comparison JSON file to read and update in place.",
    )
    args = parser.parse_args()
    comp_json: Path = args.json_path

    ollama_exe = _find_ollama()
    if ollama_exe is None:
        print("ERROR: ollama.exe not found", flush=True)
        sys.exit(1)

    ver_out = subprocess.run(
        [str(ollama_exe), "--version"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    version_str = (ver_out.stdout or ver_out.stderr).strip()
    print(f"Using Ollama: {ollama_exe} ({version_str})", flush=True)

    payload = json.loads(comp_json.read_text(encoding="utf-8"))
    payload["ollama_version"] = version_str

    with tempfile.TemporaryDirectory(prefix="nadia_ollama_bench_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        env = dict(os.environ)
        env["OLLAMA_HOST"] = f"127.0.0.1:{OLLAMA_PORT}"
        env["OLLAMA_MODELS"] = str(tmp_path / "models")
        env["OLLAMA_KEEP_ALIVE"] = "2m"

        srv = subprocess.Popen(
            [str(ollama_exe), "serve"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            if not wait_http(f"{OLLAMA_URL}/api/tags", timeout_s=30.0):
                print("ERROR: ollama serve failed to become ready", flush=True)
                sys.exit(1)

            with httpx.Client(base_url=OLLAMA_URL, timeout=240.0) as client:
                for row in payload["models"]:
                    mid = row["model"]
                    spec = find_model(mid)
                    if spec is None or spec.preferred_backend == "qnn":
                        row["ollama"] = {"status": "skipped", "reason": "not_gguf"}
                        continue
                    gguf = resolve_model_path(spec)
                    if not gguf.is_file():
                        row["ollama"] = {"status": "skipped", "reason": "missing_gguf"}
                        continue

                    free_gb = shutil.disk_usage(tmp_path).free / (1024**3)
                    file_gb = gguf.stat().st_size / (1024**3)
                    if file_gb + 1.0 > free_gb:
                        row["ollama"] = {
                            "status": "skipped_disk_space",
                            "needed_gb": round(file_gb + 1.0, 2),
                            "free_gb": round(free_gb, 2),
                        }
                        print(
                            f"[{mid}] SKIPPED (disk: need {file_gb + 1.0:.2f} GB, "
                            f"free {free_gb:.2f} GB)",
                            flush=True,
                        )
                        comp_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
                        continue

                    print(f"\n=== Ollama: {mid} ({file_gb:.2f} GiB) ===", flush=True)
                    mf = tmp_path / "Modelfile"
                    mf.write_text(f"FROM {gguf}\n", encoding="utf-8")
                    try:
                        cr = subprocess.run(
                            [str(ollama_exe), "create", TMP_TAG, "-f", str(mf)],
                            env=env,
                            capture_output=True,
                            text=True,
                            timeout=180,
                        )
                        if cr.returncode != 0:
                            err = (cr.stderr or cr.stdout).strip()[:200]
                            row["ollama"] = {"status": "import_error", "error": err}
                            print(f"  IMPORT ERROR: {err}", flush=True)
                            continue

                        # 1 warmup discarded
                        _ollama_chat(client, "Say ready.", max_tokens=12)
                        runs = [_ollama_chat(client, BENCH_PROMPT, max_tokens=80) for _ in range(2)]
                        rss_gib = round(bytes_to_gib(proc_rss_bytes(srv.pid)), 3)
                        tok_med = round(statistics.median(r["tok_s"] for r in runs), 2)
                        ttft_med = round(statistics.median(r["ttft_ms"] for r in runs), 1)
                        row["ollama"] = {
                            "status": "ok",
                            "tok_s_med": tok_med,
                            "ttft_ms_med": ttft_med,
                            "rss_gib": rss_gib,
                        }
                        if row.get("status") == "ok":
                            row["delta_tok_s_vs_ollama_pct"] = _pct_delta(
                                row["headless"]["tok_s_med"], tok_med
                            )
                            row["delta_rss_vs_ollama_gib"] = round(
                                row["full_ui_tools"]["backend_rss_gib"] - rss_gib, 3
                            )
                            print(
                                f"  ollama={tok_med} tok/s / {rss_gib} GiB "
                                f"(NADIA headless {row['delta_tok_s_vs_ollama_pct']:+.1f}%, "
                                f"RSS {row['delta_rss_vs_ollama_gib']:+.3f} GiB)",
                                flush=True,
                            )
                    except Exception as exc:
                        row["ollama"] = {"status": "error", "error": str(exc)[:200]}
                        print(f"  ERROR: {exc}", flush=True)
                    finally:
                        subprocess.run(
                            [str(ollama_exe), "rm", TMP_TAG],
                            env=env,
                            capture_output=True,
                            timeout=30,
                        )
                        # Ensure blobs folder is emptied between models
                        blobs = tmp_path / "models" / "blobs"
                        if blobs.is_dir():
                            shutil.rmtree(blobs, ignore_errors=True)
                        time.sleep(0.5)
                        comp_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        finally:
            kill_proc_tree(srv.pid)
            time.sleep(1.0)

    print(f"\nMerged Ollama results into {comp_json}", flush=True)


if __name__ == "__main__":
    main()
