"""Phase 3 real-hardware benchmark suite: MoE streaming, ClassLRU telemetry & chipset offload.

Output saved to:
  docs/benchmarks/results/snapdragon_x_plus_phase3.json
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import statistics
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import psutil
from huggingface_hub import hf_hub_download
from nadia_memory import ClassLruTracker
from nadia_profiler import StorageClass

REPO_ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
NADIA_EXE = REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
CPU_BIN = HOME / "bin" / "ik_llama" / "llama-server.exe"
OCL_BIN = HOME / "bin" / "ik_llama_opencl_adreno" / "llama-server.exe"

OLMOE_DIR = HOME / "models" / "olmoe-1b-7b-q4"
OLMOE_REPO = "allenai/OLMoE-1B-7B-0125-Instruct-GGUF"
OLMOE_FILE = "OLMoE-1B-7B-0125-Instruct-Q4_K_M.gguf"
MODEL_OLMOE = OLMOE_DIR / OLMOE_FILE

QWEN30_DIR = HOME / "models" / "qwen3-30b-a3b-q2"
QWEN30_REPO = "unsloth/Qwen3-30B-A3B-GGUF"
QWEN30_FILE = "Qwen3-30B-A3B-Q2_K.gguf"
MODEL_QWEN30 = QWEN30_DIR / QWEN30_FILE

OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase3.json"

FIXED_PROMPT = (
    "Explain why memory bandwidth limits autoregressive token generation on local CPUs, "
    "and list three practical mitigations for 4 to 16 GB RAM laptops."
)


def sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def bytes_to_gib(n: int) -> float:
    return round(n / (1024**3), 3)


def summarize(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"median": None, "min": None, "max": None, "stdev": None}
    return {
        "median": round(statistics.median(values), 2),
        "min": round(min(values), 2),
        "max": round(max(values), 2),
        "stdev": round(statistics.stdev(values), 2) if len(values) > 1 else 0.0,
    }


def get_git_commit() -> str | None:
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return res.stdout.strip() or None if res.returncode == 0 else None
    except Exception:
        return None


def get_power_scheme() -> str | None:
    try:
        res = subprocess.run(
            ["powercfg", "/getactivescheme"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        return res.stdout.strip() or None if res.returncode == 0 else None
    except Exception:
        return None


def wait_http(url: str, timeout_s: float = 180.0) -> bool:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        try:
            if httpx.get(url, timeout=2.0).status_code < 500:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def proc_rss_bytes(pid: int) -> int:
    total = 0
    try:
        par = psutil.Process(pid)
        total += par.memory_info().rss
        for child in par.children(recursive=True):
            try:
                total += child.memory_info().rss
            except psutil.Error:
                pass
    except psutil.Error:
        pass
    return total


def kill_proc_tree(pid: int, timeout_s: float = 5.0) -> None:
    try:
        parent = psutil.Process(pid)
    except psutil.Error:
        return
    procs = [*parent.children(recursive=True), parent]
    for p in procs:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(procs, timeout=timeout_s)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass


def ensure_download(repo_id: str, filename: str, dest_dir: Path, min_bytes: int) -> Path:
    target = dest_dir / filename
    if target.is_file() and target.stat().st_size >= min_bytes:
        print(f"[download] Already present: {target}")
        return target
    dest_dir.mkdir(parents=True, exist_ok=True)
    print(f"[download] Fetching {repo_id} :: {filename} ...")
    path = hf_hub_download(repo_id=repo_id, filename=filename, local_dir=str(dest_dir))
    print(f"[download] Saved: {path}")
    return Path(path)


def bench_moe_case(
    name: str,
    binary: Path,
    model: Path,
    args: list[str],
    port: int,
    max_tokens: int = 128,
    measured_runs: int = 5,
    health_timeout_s: float = 180.0,
) -> dict[str, Any]:
    cmd = [str(binary), "-m", str(model), "--host", "127.0.0.1", "--port", str(port), *args]
    t_load0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    tracker = ClassLruTracker(storage_class=StorageClass.SATA_SSD)
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    sample_text = ""
    try:
        if not wait_http(f"http://127.0.0.1:{port}/health", timeout_s=health_timeout_s):
            stderr_tail = ""
            if proc.stderr:
                try:
                    stderr_tail = proc.stderr.read().decode("utf-8", errors="replace")[-800:]
                except Exception:
                    pass
            return {
                "case": name,
                "status": "TIMEOUT_OR_START_FAIL",
                "command": " ".join(cmd),
                "stderr_tail": stderr_tail,
            }
        load_ms = round((time.perf_counter() - t_load0) * 1000, 1)
        rss_peak_b = proc_rss_bytes(proc.pid)
        tracker.sample_process(proc.pid)  # baseline IO timestamp

        for idx in range(1 + measured_runs):  # 1 warm-up + N measured
            is_warmup = idx == 0
            p_text = f"[run:{name}-{idx}]\n{FIXED_PROMPT}"
            t0 = time.perf_counter()
            ttft_ms: float | None = None
            timings: dict[str, Any] = {}
            chunks: list[str] = []
            try:
                with httpx.stream(
                    "POST",
                    f"http://127.0.0.1:{port}/v1/chat/completions",
                    json={
                        "model": "local",
                        "messages": [{"role": "user", "content": p_text}],
                        "max_tokens": max_tokens,
                        "temperature": 0.0,
                        "stream": True,
                        "cache_prompt": False,
                    },
                    timeout=240.0,
                ) as resp:
                    if resp.status_code != 200:
                        errors.append(f"iter {idx}: HTTP {resp.status_code} {resp.read()[:160]!r}")
                        continue
                    for line in resp.iter_lines():
                        if not line.startswith("data: "):
                            continue
                        raw = line[6:].strip()
                        if raw == "[DONE]":
                            break
                        obj = json.loads(raw)
                        delta = (obj.get("choices") or [{}])[0].get("delta", {}).get("content")
                        if delta:
                            if ttft_ms is None:
                                ttft_ms = round((time.perf_counter() - t0) * 1000, 1)
                            if idx == 1:
                                chunks.append(delta)
                        if "timings" in obj:
                            timings = obj["timings"]
                if idx == 1:
                    sample_text = "".join(chunks)[:260]
                rss_now = proc_rss_bytes(proc.pid)
                rss_peak_b = max(rss_peak_b, rss_now)
                moe_tel = tracker.sample_process(proc.pid)
                if not is_warmup:
                    runs.append(
                        {
                            "iter": idx,
                            "ttft_ms": ttft_ms,
                            "pp_tok_s": round(float(timings.get("prompt_per_second", 0.0)), 2),
                            "tg_tok_s": round(float(timings.get("predicted_per_second", 0.0)), 2),
                            "rss_gib": bytes_to_gib(rss_now),
                            "disk_read_mb_s": moe_tel.disk_read_mb_s,
                            "storage_pressure": moe_tel.storage_pressure,
                        }
                    )
            except Exception as exc:
                errors.append(f"iter {idx}: {exc}")

        out = {
            "case": name,
            "command": " ".join(cmd),
            "status": "PASS" if len(runs) == measured_runs else "PARTIAL",
            "load_ms": load_ms,
            "rss_peak_gib": bytes_to_gib(rss_peak_b),
            "ttft_ms": summarize([r["ttft_ms"] for r in runs if r["ttft_ms"] is not None]),
            "pp_tok_s": summarize([r["pp_tok_s"] for r in runs]),
            "tg_tok_s": summarize([r["tg_tok_s"] for r in runs]),
            "disk_read_mb_s": summarize([r["disk_read_mb_s"] for r in runs]),
            "sample_text": sample_text,
            "runs": runs,
            "errors": errors,
        }
        print(
            f"[moe] {name}: load={load_ms}ms rss={out['rss_peak_gib']}GiB "
            f"pp={out['pp_tok_s']['median']} tg={out['tg_tok_s']['median']} "
            f"({out['tg_tok_s']['min']}-{out['tg_tok_s']['max']}) "
            f"disk={out['disk_read_mb_s']['median']}MB/s"
        )
        return out
    finally:
        kill_proc_tree(proc.pid)


def bench_gateway_moe_telemetry() -> dict[str, Any]:
    gw_base = "http://127.0.0.1:18088"
    cmd = [
        str(NADIA_EXE),
        "serve",
        "olmoe-1b-7b-q4",
        "--repack",
        "off",
        "--host",
        "127.0.0.1",
        "--port",
        "18088",
        "--backend-port",
        "18188",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_http(f"{gw_base}/health", timeout_s=120.0):
            return {"status": "TIMEOUT", "command": " ".join(cmd)}
        r_chat = httpx.post(
            f"{gw_base}/v1/chat/completions",
            json={
                "model": "olmoe-1b-7b-q4",
                "messages": [{"role": "user", "content": FIXED_PROMPT}],
                "max_tokens": 64,
                "temperature": 0.0,
            },
            timeout=120.0,
        )
        r_moe = httpx.get(f"{gw_base}/nadia/moe-telemetry", timeout=10.0)
        r_tel = httpx.get(f"{gw_base}/nadia/telemetry", timeout=10.0)
        moe_json = r_moe.json() if r_moe.status_code == 200 else {}
        tel_json = r_tel.json() if r_tel.status_code == 200 else {}
        ok = (
            r_chat.status_code == 200
            and moe_json.get("is_moe") is True
            and "moe_telemetry" in tel_json
        )
        print(
            f"[gw-moe] status={'PASS' if ok else 'PARTIAL'} "
            f"last_tok_s={tel_json.get('last_tok_s')} "
            f"rss={moe_json.get('rss_gib')}GiB "
            f"pressure={moe_json.get('storage_pressure')}"
        )
        return {
            "status": "PASS" if ok else "PARTIAL",
            "command": " ".join(cmd),
            "chat_http_status": r_chat.status_code,
            "moe_telemetry": moe_json,
            "telemetry": tel_json,
        }
    finally:
        kill_proc_tree(proc.pid)


def main() -> None:
    vm = psutil.virtual_memory()
    print("=== Step 1: Ensure OLMoE-1B-7B (3.92 GiB) & Qwen3-30B-A3B-Q2_K (10.49 GiB) ===")
    ensure_download(OLMOE_REPO, OLMOE_FILE, OLMOE_DIR, 3_500_000_000)
    ensure_download(QWEN30_REPO, QWEN30_FILE, QWEN30_DIR, 9_000_000_000)

    print("=== Step 2: OLMoE-1B-7B (6.9B / 1.3B active) 5-Run Sweep ===")
    olmoe_base = ["-t", "6", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-np", "1"]
    olmoe_results = [
        bench_moe_case("olmoe_cpu_mmap", CPU_BIN, MODEL_OLMOE, [*olmoe_base, "--no-repack"], 18801),
        bench_moe_case(
            "olmoe_cpu_sata_ub256",
            CPU_BIN,
            MODEL_OLMOE,
            [*olmoe_base, "--no-repack", "-ub", "256"],
            18802,
        ),
        bench_moe_case(
            "olmoe_opencl_hybrid",
            OCL_BIN,
            MODEL_OLMOE,
            [
                "-t",
                "6",
                "-c",
                "4096",
                "-fa",
                "on",
                "-ctk",
                "f16",
                "-ctv",
                "f16",
                "-np",
                "1",
                "--no-repack",
                "-ub",
                "256",
                "-ngl",
                "99",
                "--cpu-moe",
            ],
            18803,
        ),
    ]

    print("=== Step 3: Qwen3-30B-A3B-Q2_K (30.5B / 3.3B active, 10.49 GiB) 5-Run Sweep ===")
    q30_base = [
        "-t",
        "6",
        "-c",
        "2048",
        "-fa",
        "on",
        "-ctk",
        "q8_0",
        "-ctv",
        "q8_0",
        "-np",
        "1",
        "--no-repack",
        "--reasoning-budget",
        "0",
    ]
    q30_results = [
        bench_moe_case("qwen30b_cpu_mmap", CPU_BIN, MODEL_QWEN30, q30_base, 18811, max_tokens=64),
        bench_moe_case(
            "qwen30b_cpu_sata_ub256",
            CPU_BIN,
            MODEL_QWEN30,
            [*q30_base, "-ub", "256"],
            18812,
            max_tokens=64,
        ),
        bench_moe_case(
            "qwen30b_opencl_hybrid",
            OCL_BIN,
            MODEL_QWEN30,
            [
                *q30_base,
                "-ub",
                "256",
                "-ngl",
                "8",
                "--cpu-moe",
            ],
            18813,
            max_tokens=64,
        ),
    ]

    print("=== Step 4: Live Gateway /nadia/moe-telemetry E2E ===")
    gw_moe = bench_gateway_moe_telemetry()

    record = {
        "schema_version": "1.0",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(),
        "power_scheme": get_power_scheme(),
        "device": {
            "os": platform.platform(),
            "machine": platform.machine(),
            "ram_total_gib": bytes_to_gib(vm.total),
            "ram_available_start_gib": bytes_to_gib(vm.available),
            "temperature_c": None,
        },
        "models": {
            "olmoe_1b_7b_q4": sha256_file(MODEL_OLMOE),
            "qwen3_30b_a3b_q2": sha256_file(MODEL_QWEN30),
        },
        "olmoe_1b_7b_sweep": olmoe_results,
        "qwen3_30b_a3b_sweep": q30_results,
        "gateway_moe_telemetry_e2e": gw_moe,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"SAVED: {OUT_JSON}")


if __name__ == "__main__":
    main()
