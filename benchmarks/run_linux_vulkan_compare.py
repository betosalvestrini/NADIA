"""Reproducible Linux x86_64 evaluation: Raw llama.cpp vs. smart `auto` / `igpu` / `mixed`.

Uses `llama-server`'s exact `timings.predicted_per_second` and `timings.prompt_per_second`
across all downloaded GGUF models on the host, and records the resolved binary path for
every mode so CPU (`ik_llama/llama-server`) and Vulkan GPU (`ik_llama_vulkan/llama-server`)
separation is explicitly verifiable from the JSON output.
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
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import psutil

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from nadia_compute import BackendManager  # noqa: E402

from nadia.catalog.recommender import load_catalog  # noqa: E402
from nadia.deploy.downloader import resolve_model_path  # noqa: E402

NADIA_BIN = str(
    REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
    if os.name == "nt"
    else REPO_ROOT / ".venv" / "bin" / "nadia"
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
        p = psutil.Process(proc.pid)
        for c in p.children(recursive=True):
            try:
                c.terminate()
            except psutil.Error:
                pass
        p.terminate()
        try:
            p.wait(timeout=5)
        except psutil.TimeoutExpired:
            for c in p.children(recursive=True):
                try:
                    c.kill()
                except psutil.Error:
                    pass
            p.kill()
    except psutil.Error:
        pass


def wait_ready(url: str, timeout_s: float = 60.0) -> bool:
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


def measure_exact(url: str, mid: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    tg_runs: list[float] = []
    pp_runs: list[float] = []
    for i in range(3):
        r = httpx.post(
            url,
            json={
                "model": mid,
                "messages": [{"role": "user", "content": PROMPT}],
                "temperature": 0.0,
                "max_tokens": 80,
                "stream": False,
                **(extra or {}),
            },
            timeout=120.0,
        )
        r.raise_for_status()
        timings = r.json().get("timings") or {}
        if i > 0:
            if "predicted_per_second" in timings:
                tg_runs.append(round(float(timings["predicted_per_second"]), 2))
            if "prompt_per_second" in timings:
                pp_runs.append(round(float(timings["prompt_per_second"]), 2))
    return {
        "status": "ok",
        "tg_tok_s": round(statistics.median(tg_runs), 2) if tg_runs else None,
        "pp_tok_s": round(statistics.median(pp_runs), 2) if pp_runs else None,
    }


def resolve_dry_run_binary(mid: str, offload: str) -> str:
    try:
        proc = subprocess.run(
            [NADIA_BIN, "serve", mid, "--offload", offload, "--dry-run"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        out = " ".join((proc.stdout + "\n" + proc.stderr).split())
        marker = "Upstream backend cmd: "
        if marker in out:
            return out.split(marker, 1)[1].split(" ", 1)[0].strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


def bench_raw(spec: Any, cpu_bin: str) -> dict[str, Any]:
    mid = spec.id
    mpath = resolve_model_path(spec)
    extra_flags = ["--reasoning-budget", "0"] if mid in THINKING_MODELS else []
    t0 = time.monotonic()
    proc = subprocess.Popen(
        [
            cpu_bin,
            "-m",
            str(mpath),
            "--host",
            "127.0.0.1",
            "--port",
            str(BACKEND_PORT),
            *extra_flags,
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not wait_ready(f"http://127.0.0.1:{BACKEND_PORT}/health", timeout_s=45.0):
            return {
                "status": "timeout",
                "binary": cpu_bin,
                "extra_flags": extra_flags,
            }
        load_s = round(time.monotonic() - t0, 2)
        res = measure_exact(f"http://127.0.0.1:{BACKEND_PORT}/v1/chat/completions", mid)
        res["load_s"] = load_s
        res["rss_gib"] = tree_rss_gib(proc.pid)
        res["binary"] = cpu_bin
        res["extra_flags"] = extra_flags
        return res
    except Exception as exc:
        return {
            "status": "error",
            "reason": str(exc),
            "binary": cpu_bin,
            "extra_flags": extra_flags,
        }
    finally:
        kill_tree(proc)
        time.sleep(0.8)


def bench_offload(mid: str, offload: str, env: dict[str, str]) -> dict[str, Any]:
    binary = resolve_dry_run_binary(mid, offload)
    t0 = time.monotonic()
    proc = subprocess.Popen(
        [
            NADIA_BIN,
            "serve",
            mid,
            "--offload",
            offload,
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
            "--backend-port",
            str(BACKEND_PORT),
            "--web-search-mode",
            "off",
            "--no-assistant-tools",
            "--no-default-prompt",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
    )
    try:
        if not wait_ready(f"http://127.0.0.1:{PORT}/v1/models", timeout_s=60.0):
            return {"status": "timeout", "binary": binary}
        load_s = round(time.monotonic() - t0, 2)
        res = measure_exact(
            f"http://127.0.0.1:{PORT}/v1/chat/completions",
            mid,
            {"web_search": False, "assistant_tools": False},
        )
        res["load_s"] = load_s
        res["rss_gib"] = tree_rss_gib(proc.pid)
        res["binary"] = binary
        return res
    except Exception as exc:
        return {"status": "error", "reason": str(exc), "binary": binary}
    finally:
        kill_tree(proc)
        time.sleep(0.8)


def _pct(new: float | None, base: float | None) -> float | None:
    if not new or not base:
        return None
    return round(((new - base) / base) * 100.0, 1)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--out",
        default=str(
            REPO_ROOT / "docs" / "benchmarks" / "results"
            / "linux_ryzen5_8600g_v191_cpu_vs_vulkan.json"
        ),
    )
    args = parser.parse_args()

    mgr = BackendManager()
    cpu_bin = mgr.resolve_binary("ik_llama", mode="serve", prefer_gpu=False) or ""
    gpu_bin = mgr.resolve_binary("ik_llama", mode="serve", prefer_gpu=True) or ""
    if not cpu_bin or "vulkan" in cpu_bin.lower():
        raise RuntimeError(f"Expected pure CPU ik_llama binary, got: {cpu_bin!r}")

    cat = {m.id: m for m in load_catalog()}
    tmp_state = tempfile.mkdtemp(prefix="nadia_vk_cmp_")
    env = dict(os.environ)
    env["NADIA_STATE_DIR"] = tmp_state
    rows: list[dict[str, Any]] = []
    try:
        for mid in MODELS:
            spec = cat.get(mid)
            if spec is None or not resolve_model_path(spec).is_file():
                continue
            print(f"=== {mid} ===", flush=True)
            raw = bench_raw(spec, cpu_bin)
            auto = bench_offload(mid, "auto", env)
            igpu = bench_offload(mid, "igpu", env)
            mixed = bench_offload(mid, "mixed", env)
            delta_igpu_vs_auto = _pct(igpu.get("tg_tok_s"), auto.get("tg_tok_s"))
            delta_auto_vs_raw = _pct(auto.get("tg_tok_s"), raw.get("tg_tok_s"))
            row = {
                "model_id": mid,
                "raw": raw,
                "auto": auto,
                "igpu": igpu,
                "mixed": mixed,
                "auto_vs_raw_pct": delta_auto_vs_raw,
                "igpu_vs_auto_pct": delta_igpu_vs_auto,
            }
            rows.append(row)
            print(
                f"  raw={raw.get('tg_tok_s')} (pp={raw.get('pp_tok_s')},"
                f" rss={raw.get('rss_gib')}) | "
                f"auto={auto.get('tg_tok_s')} (pp={auto.get('pp_tok_s')},"
                f" rss={auto.get('rss_gib')}, bin={Path(auto.get('binary', '')).parent.name}) | "
                f"igpu={igpu.get('tg_tok_s')} (pp={igpu.get('pp_tok_s')},"
                f" rss={igpu.get('rss_gib')}, bin={Path(igpu.get('binary', '')).parent.name}) | "
                f"mixed={mixed.get('tg_tok_s')} (igpu vs auto: {delta_igpu_vs_auto}%)",
                flush=True,
            )
    finally:
        shutil.rmtree(tmp_state, ignore_errors=True)

    payload = {
        "release": "v1.9.1-linux-vulkan-post-v054",
        "metric": "llama-server exact timings.predicted_per_second / prompt_per_second",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "host": {
            "hostname": platform.node(),
            "os": platform.platform(),
            "arch": platform.machine(),
            "cpu": "AMD Ryzen 5 8600G w/ Radeon 760M Graphics (6c/12t, AVX-512)",
            "gpu": "Vulkan0: AMD Radeon 760M Graphics (RADV PHOENIX)",
            "total_ram_gb": round(psutil.virtual_memory().total / (1024**3), 2),
            "cpu_binary": cpu_bin,
            "gpu_binary": gpu_bin,
        },
        "models": rows,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"WROTE {out_path}", flush=True)


if __name__ == "__main__":
    main()
