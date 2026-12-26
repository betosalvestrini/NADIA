"""Phase 3 apples-to-apples comparison: NADIA vs Raw llama.cpp vs Portable Ollama v0.40.26.

Output saved to:
  docs/benchmarks/results/snapdragon_x_plus_phase3_compare.json

Tests identical MoE GGUF files (OLMoE-1B-7B Q4_K_M and Qwen3-30B-A3B Q2_K),
identical FIXED_PROMPT, 1 warm-up + 5 measured runs, and removes temporary Ollama
tags cleanly after benchmarking so user disk space is not duplicated.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import statistics
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import psutil

REPO_ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
CPU_BIN = HOME / "bin" / "ik_llama" / "llama-server.exe"
OLLAMA_EXE = HOME / "tools" / "ollama" / "ollama.exe"
OLLAMA_MODELS = HOME / "tools" / "ollama_models"
OLLAMA_PORT = 11439
OLLAMA_URL = f"http://127.0.0.1:{OLLAMA_PORT}"

MODEL_OLMOE = HOME / "models" / "olmoe-1b-7b-q4" / "OLMoE-1B-7B-0125-Instruct-Q4_K_M.gguf"
MODEL_QWEN30 = HOME / "models" / "qwen3-30b-a3b-q2" / "Qwen3-30B-A3B-Q2_K.gguf"
OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase3_compare.json"

FIXED_PROMPT = (
    "Explain why memory bandwidth limits autoregressive token generation on local CPUs, "
    "and list three practical mitigations for 4 to 16 GB RAM laptops."
)
WARMUP_RUNS = 1
MEASURED_RUNS = 5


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


def wait_http(url: str, timeout_s: float = 120.0) -> bool:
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


def bench_llama_case(
    name: str,
    model: Path,
    args: list[str],
    port: int,
    max_tokens: int,
) -> dict[str, Any]:
    cmd = [str(CPU_BIN), "-m", str(model), "--host", "127.0.0.1", "--port", str(port), *args]
    t_load0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        if not wait_http(f"http://127.0.0.1:{port}/health", timeout_s=120.0):
            stderr_tail = ""
            if proc.stderr:
                try:
                    stderr_tail = proc.stderr.read().decode("utf-8", errors="replace")[-600:]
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

        for idx in range(WARMUP_RUNS + MEASURED_RUNS):
            is_warmup = idx < WARMUP_RUNS
            p_text = f"[run:{name}-{idx}]\n{FIXED_PROMPT}"
            t0 = time.perf_counter()
            ttft_ms: float | None = None
            timings: dict[str, Any] = {}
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
                    timeout=180.0,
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
                        if delta and ttft_ms is None:
                            ttft_ms = round((time.perf_counter() - t0) * 1000, 1)
                        if "timings" in obj:
                            timings = obj["timings"]
                rss_now = proc_rss_bytes(proc.pid)
                rss_peak_b = max(rss_peak_b, rss_now)
                if not is_warmup:
                    runs.append(
                        {
                            "iter": idx - WARMUP_RUNS + 1,
                            "ttft_ms": ttft_ms,
                            "pp_tok_s": round(float(timings.get("prompt_per_second", 0.0)), 2),
                            "tg_tok_s": round(float(timings.get("predicted_per_second", 0.0)), 2),
                            "rss_gib": bytes_to_gib(rss_now),
                        }
                    )
            except Exception as exc:
                errors.append(f"iter {idx}: {exc}")

        out = {
            "case": name,
            "command": " ".join(cmd),
            "status": "PASS" if len(runs) == MEASURED_RUNS else "PARTIAL",
            "load_ms": load_ms,
            "rss_peak_gib": bytes_to_gib(rss_peak_b),
            "ttft_ms": summarize([r["ttft_ms"] for r in runs if r["ttft_ms"] is not None]),
            "pp_tok_s": summarize([r["pp_tok_s"] for r in runs]),
            "tg_tok_s": summarize([r["tg_tok_s"] for r in runs]),
            "runs": runs,
            "errors": errors,
        }
        print(
            f"[cmp] {name}: load={load_ms}ms rss={out['rss_peak_gib']}GiB "
            f"pp={out['pp_tok_s']['median']} tg={out['tg_tok_s']['median']} "
            f"({out['tg_tok_s']['min']}-{out['tg_tok_s']['max']})"
        )
        return out
    finally:
        kill_proc_tree(proc.pid)


def bench_ollama_model(
    name: str,
    tag: str,
    model: Path,
    num_ctx: int,
    max_tokens: int,
    think_false: bool = False,
) -> dict[str, Any]:
    if not OLLAMA_EXE.exists():
        return {"case": name, "status": "SKIPPED", "errors": ["ollama.exe missing"]}
    env = dict(os.environ)
    env["OLLAMA_HOST"] = f"127.0.0.1:{OLLAMA_PORT}"
    env["OLLAMA_MODELS"] = str(OLLAMA_MODELS)
    proc = subprocess.Popen(
        [str(OLLAMA_EXE), "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        if not wait_http(f"{OLLAMA_URL}/api/tags", timeout_s=30.0):
            return {"case": name, "status": "TIMEOUT", "errors": ["ollama_serve_timeout"]}
        ver = httpx.get(f"{OLLAMA_URL}/api/version", timeout=5.0).json().get("version")

        with tempfile.NamedTemporaryFile("w", suffix=".Modelfile", delete=False) as tf:
            tf.write(f"FROM {model}\nPARAMETER num_ctx {num_ctx}\n")
            mf = Path(tf.name)
        try:
            cp = subprocess.run(
                [str(OLLAMA_EXE), "create", tag, "-f", str(mf)],
                env=env,
                capture_output=True,
                text=True,
                timeout=300,
                check=False,
            )
            if cp.returncode != 0:
                return {"case": name, "status": "CREATE_FAIL", "errors": [cp.stderr[-400:]]}
        finally:
            mf.unlink(missing_ok=True)

        load_ms: float | None = None
        peak_rss_b = 0
        for idx in range(WARMUP_RUNS + MEASURED_RUNS):
            is_warmup = idx < WARMUP_RUNS
            p_text = f"[run:{name}-{idx}]\n{FIXED_PROMPT}"
            t0 = time.perf_counter()
            ttft_ms: float | None = None
            final_meta: dict[str, Any] = {}
            payload: dict[str, Any] = {
                "model": tag,
                "messages": [{"role": "user", "content": p_text}],
                "stream": True,
                "options": {
                    "temperature": 0.0,
                    "num_predict": max_tokens,
                    "num_ctx": num_ctx,
                },
            }
            if think_false:
                payload["think"] = False
            try:
                with httpx.stream(
                    "POST",
                    f"{OLLAMA_URL}/api/chat",
                    json=payload,
                    timeout=180.0,
                ) as resp:
                    if resp.status_code != 200:
                        errors.append(f"iter {idx}: HTTP {resp.status_code} {resp.read()[:160]!r}")
                        continue
                    for line in resp.iter_lines():
                        if not line.strip():
                            continue
                        obj = json.loads(line)
                        if obj.get("message", {}).get("content") and ttft_ms is None:
                            ttft_ms = round((time.perf_counter() - t0) * 1000, 1)
                        if obj.get("done"):
                            final_meta = obj
                rss_now = proc_rss_bytes(proc.pid)
                peak_rss_b = max(peak_rss_b, rss_now)
                if is_warmup and final_meta.get("load_duration"):
                    load_ms = round(final_meta["load_duration"] / 1e6, 1)
                pe_ns = max(final_meta.get("prompt_eval_duration", 1), 1)
                ev_ns = max(final_meta.get("eval_duration", 1), 1)
                if not is_warmup:
                    runs.append(
                        {
                            "iter": idx - WARMUP_RUNS + 1,
                            "ttft_ms": ttft_ms,
                            "pp_tok_s": round(
                                final_meta.get("prompt_eval_count", 0) / (pe_ns / 1e9), 2
                            ),
                            "tg_tok_s": round(final_meta.get("eval_count", 0) / (ev_ns / 1e9), 2),
                            "rss_gib": bytes_to_gib(rss_now),
                        }
                    )
            except Exception as exc:
                errors.append(f"iter {idx}: {exc}")

        out = {
            "case": name,
            "ollama_version": ver,
            "status": "PASS" if len(runs) == MEASURED_RUNS else "PARTIAL",
            "load_ms": load_ms,
            "rss_peak_gib": bytes_to_gib(peak_rss_b),
            "ttft_ms": summarize([r["ttft_ms"] for r in runs if r["ttft_ms"] is not None]),
            "pp_tok_s": summarize([r["pp_tok_s"] for r in runs]),
            "tg_tok_s": summarize([r["tg_tok_s"] for r in runs]),
            "runs": runs,
            "errors": errors,
        }
        print(
            f"[cmp] {name} (ollama v{ver}): load={load_ms}ms rss={out['rss_peak_gib']}GiB "
            f"pp={out['pp_tok_s']['median']} tg={out['tg_tok_s']['median']} "
            f"({out['tg_tok_s']['min']}-{out['tg_tok_s']['max']})"
        )
        return out
    finally:
        # Remove temporary imported blob tag so disk isn't bloated by ~14.4 GiB duplicate blobs
        try:
            subprocess.run(
                [str(OLLAMA_EXE), "rm", tag],
                env=env,
                capture_output=True,
                timeout=30,
                check=False,
            )
        except Exception:
            pass
        kill_proc_tree(proc.pid)


def main() -> None:
    vm = psutil.virtual_memory()
    print("=== OLMoE-1B-7B (3.92 GiB): Raw llama.cpp vs NADIA P3 vs Ollama ===")
    olmoe_cmp = [
        bench_llama_case(
            "raw_llama_olmoe",
            MODEL_OLMOE,
            ["-t", "8", "-c", "4096", "-fa", "off", "-ctk", "f16", "-ctv", "f16", "-np", "4"],
            18901,
            128,
        ),
        bench_llama_case(
            "nadia_p3_olmoe",
            MODEL_OLMOE,
            [
                "-t", "6", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
                "-np", "1", "--no-repack", "-ub", "256",
            ],
            18902,
            128,
        ),
        bench_ollama_model("ollama_olmoe", "olmoe-cmp-tmp", MODEL_OLMOE, 4096, 128),
    ]

    print("=== Qwen3-30B-A3B-Q2_K (10.49 GiB): Raw llama.cpp vs NADIA P3 vs Ollama ===")
    q30_cmp = [
        bench_llama_case(
            "raw_llama_qwen30b",
            MODEL_QWEN30,
            [
                "-t", "8", "-c", "2048", "-fa", "off", "-ctk", "f16", "-ctv", "f16",
                "-np", "4", "--reasoning-budget", "0",
            ],
            18911,
            64,
        ),
        bench_llama_case(
            "nadia_p3_qwen30b",
            MODEL_QWEN30,
            [
                "-t", "6", "-c", "2048", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
                "-np", "1", "--no-repack", "-ub", "256", "--reasoning-budget", "0",
            ],
            18912,
            64,
        ),
        bench_ollama_model(
            "ollama_qwen30b", "qwen30-cmp-tmp", MODEL_QWEN30, 2048, 64, think_false=True
        ),
    ]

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
        "olmoe_comparison": olmoe_cmp,
        "qwen3_30b_comparison": q30_cmp,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"SAVED: {OUT_JSON}")


if __name__ == "__main__":
    main()
