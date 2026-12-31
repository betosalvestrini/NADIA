"""Reproducible Linux x86_64 exact-timing benchmark: Raw llama.cpp vs all 4 N.A.D.I.A. modes.

Uses `llama-server`'s exact `timings.predicted_per_second` and `timings.prompt_per_second`
(NO `len(text)/4` estimates!) across all 5 conditions for every runnable GGUF model:
  1. raw_llama_cpp  — default `llama-server -m <gguf>` (plus `--reasoning-budget 0` when thinking)
  2. headless       — `nadia serve --web-search-mode off --no-assistant-tools --no-default-prompt`
  3. serve_only     — `nadia serve --serve-only`
  4. lite_ui        — `nadia serve` with `ui_tier=lite` and 10s `/nadia/ui/widgets` polling
  5. full_ui        — `nadia serve` with `ui_tier=full` and 3s `/nadia/ui/widgets` polling

Usage:
  python benchmarks/run_linux_exact_compare.py \
      --out docs/benchmarks/results/linux_ryzen5_8600g_v191_exact_all_modes.json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import psutil

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from nadia.catalog.recommender import load_catalog  # noqa: E402
from nadia.deploy.downloader import resolve_model_path  # noqa: E402

NADIA_BIN = str(
    REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
    if os.name == "nt"
    else REPO_ROOT / ".venv" / "bin" / "nadia"
)
LLAMA_BIN = str(
    Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    / "bin"
    / "ik_llama"
    / ("llama-server.exe" if os.name == "nt" else "llama-server")
)

PORT = 18098
BACKEND_PORT = 18099

MODELS = [
    "llama-3.2-1b-q4",
    "qwen2.5-1.5b-q4",
    "deepseek-r1-1.5b-q4",
    "qwen3.5-2b-mtp-q4",
    "llama-3.2-3b-q4",
    "gemma-3-4b-q4",
    "qwen3-4b-q4",
    "gemma-4-e2b",
    "olmoe-1b-7b-q4",
    "gemma-4-e4b",
    "qwen3-8b-q4",
]

SKIPPED_MODELS = {
    "qwen2.5-1.5b-qnn": "Requires Qualcomm Hexagon NPU (Windows ARM64)",
    "gemma-4-26b-a4b-q2": "Exceeds 13.25 GiB host RAM budget with Docker services running",
    "qwen3-30b-a3b-q2": "Exceeds 13.25 GiB host RAM budget with Docker services running",
}

THINKING_MODELS = {
    "deepseek-r1-1.5b-q4",
    "qwen3.5-2b-mtp-q4",
    "qwen3-4b-q4",
    "gemma-4-e2b",
    "gemma-4-e4b",
    "qwen3-8b-q4",
}

PROMPT = (
    "Explain in three concise sentences why memory bandwidth limits local LLM "
    "token generation speed on laptops."
)


def kill_tree(proc: subprocess.Popen[Any]) -> None:
    try:
        parent = psutil.Process(proc.pid)
        for child in parent.children(recursive=True):
            try:
                child.terminate()
            except psutil.Error:
                pass
        parent.terminate()
        try:
            parent.wait(timeout=5)
        except psutil.TimeoutExpired:
            for child in parent.children(recursive=True):
                try:
                    child.kill()
                except psutil.Error:
                    pass
            parent.kill()
    except psutil.Error:
        pass


def wait_ready(url: str, timeout_s: float = 45.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=2.0).status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.35)
    return False


def tree_rss_gib(pid: int) -> float:
    total = 0
    try:
        p = psutil.Process(pid)
        total += p.memory_info().rss
        for c in p.children(recursive=True):
            try:
                total += c.memory_info().rss
            except psutil.Error:
                pass
    except psutil.Error:
        pass
    return round(total / (1024**3), 3)


def measure_exact(url: str, model_id: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """1 warmup + 2 measured runs using exact `llama-server` timings."""
    tg_runs: list[float] = []
    pp_runs: list[float] = []
    ms_runs: list[float] = []
    last_pt = 0
    last_ct = 0
    last_content = 0
    last_reasoning = 0
    for i in range(3):
        payload = {
            "model": model_id,
            "messages": [{"role": "user", "content": PROMPT}],
            "temperature": 0.0,
            "max_tokens": 80,
            "stream": False,
            **(extra or {}),
        }
        t0 = time.monotonic()
        r = httpx.post(url, json=payload, timeout=120.0)
        elapsed_ms = (time.monotonic() - t0) * 1000.0
        r.raise_for_status()
        data = r.json()
        timings = data.get("timings") or {}
        usage = data.get("usage") or {}
        msg = data["choices"][0]["message"]
        last_pt = int(usage.get("prompt_tokens") or timings.get("prompt_n") or 0)
        last_ct = int(usage.get("completion_tokens") or timings.get("predicted_n") or 0)
        last_content = len(msg.get("content") or "")
        last_reasoning = len(msg.get("reasoning_content") or "")
        if i > 0:
            if "predicted_per_second" in timings:
                tg_runs.append(round(float(timings["predicted_per_second"]), 2))
            if "prompt_per_second" in timings:
                pp_runs.append(round(float(timings["prompt_per_second"]), 2))
            ms_runs.append(round(elapsed_ms, 1))
    return {
        "status": "ok",
        "tg_tok_s": round(statistics.median(tg_runs), 2) if tg_runs else None,
        "pp_tok_s": round(statistics.median(pp_runs), 2) if pp_runs else None,
        "elapsed_ms": round(statistics.median(ms_runs), 1) if ms_runs else None,
        "prompt_tokens": last_pt,
        "completion_tokens": last_ct,
        "content_chars": last_content,
        "reasoning_chars": last_reasoning,
    }


def poll_loop(stop_ev: threading.Event, interval_s: float) -> None:
    while not stop_ev.is_set():
        try:
            httpx.get(f"http://127.0.0.1:{PORT}/nadia/ui/widgets", timeout=3.0)
        except Exception:
            pass
        stop_ev.wait(interval_s)


def bench_raw(spec: Any, extra_flags: list[str], timeout_s: float = 45.0) -> dict[str, Any]:
    mpath = resolve_model_path(spec)
    if not mpath.is_file():
        return {"status": "missing"}
    proc = subprocess.Popen(
        [LLAMA_BIN, "-m", str(mpath), "--host", "127.0.0.1", "--port", str(BACKEND_PORT),
         *extra_flags],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not wait_ready(f"http://127.0.0.1:{BACKEND_PORT}/health", timeout_s=timeout_s):
            return {"status": "timeout", "reason": f"load_model exceeded {timeout_s}s"}
        res = measure_exact(f"http://127.0.0.1:{BACKEND_PORT}/v1/chat/completions", spec.id)
        res["rss_gib"] = tree_rss_gib(proc.pid)
        return res
    finally:
        kill_tree(proc)
        time.sleep(0.8)


def bench_nadia_mode(
    mid: str,
    cli_flags: list[str],
    extra_body: dict[str, Any],
    env: dict[str, str],
    *,
    poll_interval_s: float | None = None,
    ui_tier: str | None = None,
) -> dict[str, Any]:
    proc = subprocess.Popen(
        [NADIA_BIN, "serve", mid, "--host", "127.0.0.1", "--port", str(PORT),
         "--backend-port", str(BACKEND_PORT), *cli_flags],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
    )
    stop_ev = threading.Event()
    t: threading.Thread | None = None
    try:
        if not wait_ready(f"http://127.0.0.1:{PORT}/v1/models", timeout_s=60.0):
            return {"status": "timeout"}
        if ui_tier:
            try:
                httpx.post(
                    f"http://127.0.0.1:{PORT}/nadia/ui/prefs",
                    json={"ui_tier": ui_tier},
                    timeout=3.0,
                )
            except Exception:
                pass
        if poll_interval_s is not None:
            t = threading.Thread(target=poll_loop, args=(stop_ev, poll_interval_s), daemon=True)
            t.start()
        res = measure_exact(f"http://127.0.0.1:{PORT}/v1/chat/completions", mid, extra_body)
        res["rss_gib"] = tree_rss_gib(proc.pid)
        return res
    finally:
        stop_ev.set()
        if t is not None:
            t.join(timeout=2.0)
        kill_tree(proc)
        time.sleep(0.8)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--release",
        default="v1.9.2-linux-exact",
        help="Release label written into the output JSON payload.",
    )
    parser.add_argument(
        "--out",
        default=str(
            REPO_ROOT / "docs" / "benchmarks" / "results"
            / "linux_ryzen5_8600g_v192_exact_all_modes.json"
        ),
    )
    args = parser.parse_args()

    cat = {m.id: m for m in load_catalog()}
    tmp_state = tempfile.mkdtemp(prefix="nadia_exact_cmp_")
    env = dict(os.environ)
    env["NADIA_STATE_DIR"] = tmp_state
    rows: list[dict[str, Any]] = []

    try:
        for mid in MODELS:
            spec = cat.get(mid)
            if spec is None:
                continue
            print(f"=== {mid} ===", flush=True)
            raw_flags = ["--reasoning-budget", "0"] if mid in THINKING_MODELS else []
            raw = bench_raw(spec, raw_flags)
            headless = bench_nadia_mode(
                mid,
                ["--web-search-mode", "off", "--no-assistant-tools", "--no-default-prompt"],
                {"web_search": False, "assistant_tools": False},
                env,
            )
            serve_only = bench_nadia_mode(
                mid, ["--serve-only", "--web-search-mode", "off"], {"web_search": False}, env
            )
            lite_ui = bench_nadia_mode(
                mid, ["--web-search-mode", "off"], {"web_search": False}, env,
                poll_interval_s=10.0, ui_tier="lite",
            )
            full_ui = bench_nadia_mode(
                mid, ["--web-search-mode", "off"], {"web_search": False}, env,
                poll_interval_s=3.0, ui_tier="full",
            )
            raw_tg = raw.get("tg_tok_s")
            h_tg = headless.get("tg_tok_s")
            delta_h = round(((h_tg - raw_tg) / raw_tg) * 100.0, 1) if raw_tg and h_tg else None
            row = {
                "model_id": mid,
                "raw_flags": raw_flags,
                "raw_llama_cpp": raw,
                "headless": headless,
                "serve_only": serve_only,
                "lite_ui": lite_ui,
                "full_ui": full_ui,
                "headless_vs_raw_pct": delta_h,
            }
            rows.append(row)
            print(
                f"  raw={raw_tg} ({raw.get('rss_gib')} GiB) | "
                f"H={h_tg} | SO={serve_only.get('tg_tok_s')} | "
                f"L={lite_ui.get('tg_tok_s')} | F={full_ui.get('tg_tok_s')} "
                f"(H vs raw: {delta_h}%)",
                flush=True,
            )
        for mid, reason in SKIPPED_MODELS.items():
            rows.append({"model_id": mid, "status": "skipped", "reason": reason})
    finally:
        shutil.rmtree(tmp_state, ignore_errors=True)

    payload = {
        "release": args.release,
        "metric": "llama-server exact timings.predicted_per_second (1 warmup + 2 measured)",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "host": {
            "hostname": platform.node(),
            "os": platform.platform(),
            "arch": platform.machine(),
            "cpu": "AMD Ryzen 5 8600G w/ Radeon 760M Graphics (6c/12t, AVX-512)",
            "total_ram_gb": round(psutil.virtual_memory().total / (1024**3), 2),
            "ollama_installed": False,
        },
        "models": rows,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"WROTE {out_path}", flush=True)


if __name__ == "__main__":
    main()
