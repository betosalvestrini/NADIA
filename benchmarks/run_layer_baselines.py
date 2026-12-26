"""Six-layer baseline & Phase 1.5 vs Phase 2 parity benchmark suite (schema v1.0).

Output saved to:
  docs/benchmarks/results/snapdragon_x_plus_layer_baselines.json

Measures every N.A.D.I.A. layer independently plus apples-to-apples Phase 1.5 vs. Phase 2
vs. Raw llama.cpp vs. Portable Ollama v0.40.26 parity on identical prompts and GGUF weights.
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
import numpy as np
import psutil
from nadia_compute import inspect_qnn_model_providers, verify_qnn_htp_ep
from nadia_memory import compress_kv_tensor, plan_residency
from nadia_profiler import StorageClass, compute_memory_budget, probe_hardware, simulate_profile
from nadia_router import plan_dispatch
from nadia_vision import OpticalMemoryIndex
from nadia_voice import evaluate_voice_loop_gate

from nadia.catalog.sidecars import recommend_full_stack

REPO_ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
CPU_BIN = HOME / "bin" / "ik_llama" / "llama-server.exe"
OLLAMA_EXE = HOME / "tools" / "ollama" / "ollama.exe"
OLLAMA_MODELS = HOME / "tools" / "ollama_models"
OLLAMA_PORT = 11438
OLLAMA_URL = f"http://127.0.0.1:{OLLAMA_PORT}"

MODEL_3B = HOME / "models" / "llama-3.2-3b-q4" / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
MODEL_15B_QNN = HOME / "models" / "qwen2.5-1.5b-qnn"
OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_layer_baselines.json"

# Exact Phase 1.5 prompt (from benchmarks/run_suite.py)
FIXED_PROMPT = (
    "Explain why memory bandwidth limits autoregressive token generation on local CPUs, "
    "and list three practical mitigations for 4 to 16 GB RAM laptops."
)

# Exact Phase 2 code-editing prompt (from benchmarks/run_phase2.py)
CONTEXT_CODE = (
    "Given the following Python function, rewrite it cleanly adding type annotations, "
    "a docstring, and handling size <= 0 by raising ValueError. Keep the exact variable names "
    "items, size, start_index, and batch_result:\n\n"
    "```python\n"
    "def chunk_items(items, size):\n"
    "    batch_result = []\n"
    "    for start_index in range(0, len(items), size):\n"
    "        batch_result.append(items[start_index:start_index + size])\n"
    "    return batch_result\n"
    "```\n"
)

NEEDLES = [
    ("BUILD_CODE", "Build verification code is ZEBRA-7491-DELTA.", "ZEBRA-7491-DELTA"),
    ("TELEMETRY_PORT", "The internal telemetry collector listens on TCP port 49283.", "49283"),
    ("LATENCY_TARGET", "The thermal soak p95 latency target is 142.7 ms.", "142.7"),
]
HAYSTACK_FILLER = (
    "System architecture notes: Modular inference orchestration separates hardware probing, "
    "capability-aware chipset dispatch, storage-aware mmap residency, and zero-residency optical "
    "context recall into standalone packages. Operators should record host available RAM before "
    "launching local runtimes, verify flash attention and quantized KV cache settings, and monitor "
    "swap usage during sustained generation windows. "
)
RECALL_QUESTION = (
    "From the technical document above, state exactly: "
    "(1) the build verification code, "
    "(2) the internal telemetry collector TCP port, and "
    "(3) the thermal soak p95 latency target in ms. "
    "Answer in one concise sentence."
)

MAX_NEW_TOKENS = 128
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


def wait_http(url: str, timeout_s: float = 90.0) -> bool:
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


def build_haystack(repeats_per_section: int = 10) -> str:
    filler = HAYSTACK_FILLER * repeats_per_section
    s1 = f"Section 1 (Build Metadata): {filler} {NEEDLES[0][1]} {filler}"
    s2 = f"Section 2 (Telemetry Config): {filler} {NEEDLES[1][1]} {filler}"
    s3 = f"Section 3 (Thermal Soak): {filler} {NEEDLES[2][1]} {filler}"
    return f"{s1}\n\n{s2}\n\n{s3}"


def bench_layer1_profiler() -> dict[str, Any]:
    probe_ms: list[float] = []
    budget_ms: list[float] = []
    profile = None
    budget = None
    for _ in range(3):
        t0 = time.perf_counter()
        profile = probe_hardware()
        probe_ms.append(round((time.perf_counter() - t0) * 1000, 2))
        t1 = time.perf_counter()
        budget = compute_memory_budget(profile)
        budget_ms.append(round((time.perf_counter() - t1) * 1000, 3))
    assert profile is not None and budget is not None
    out = {
        "probe_latency_ms": summarize(probe_ms),
        "budget_latency_ms": summarize(budget_ms),
        "ram_tier": profile.ram_tier.value,
        "total_ram_gb": profile.total_ram_gb,
        "available_ram_gb": profile.available_ram_gb,
        "physical_cores": profile.physical_cores,
        "storage_class": profile.storage_class.value,
        "accelerators": [a.model_dump(mode="json") for a in profile.accelerators],
        "budget": budget.model_dump(mode="json"),
    }
    print(
        f"[L1] probe_med={out['probe_latency_ms']['median']}ms "
        f"budget_med={out['budget_latency_ms']['median']}ms tier={out['ram_tier']}"
    )
    return out


def bench_layer2_router() -> dict[str, Any]:
    live_profile = probe_hardware()
    profiles = {
        "sim_4gb": simulate_profile(4.0, StorageClass.HDD, channels=1),
        "sim_8gb": simulate_profile(8.0, StorageClass.SATA_SSD, channels=2),
        "sim_16gb": simulate_profile(16.0, StorageClass.NVME, channels=2),
        "live_host": live_profile,
    }
    workloads = [
        ("llama-3.2-3b-q4", "ik_llama", False, False, "auto"),
        ("qwen2.5-1.5b-qnn", "qnn", False, False, "npu"),
        ("qwen3-30b-a3b-q4", "ik_llama", False, True, "auto"),
    ]
    timings_ms: list[float] = []
    decisions: list[dict[str, Any]] = []
    for pname, prof in profiles.items():
        for model_id, backend, is_ternary, is_moe, offload in workloads:
            t0 = time.perf_counter()
            dec = plan_dispatch(
                profile=prof,
                backend_name=backend,
                is_ternary=is_ternary,
                is_moe=is_moe,
                requested_offload=offload,
            )
            dt_ms = round((time.perf_counter() - t0) * 1000, 3)
            timings_ms.append(dt_ms)
            decisions.append(
                {
                    "profile": pname,
                    "model_id": model_id,
                    "backend": backend,
                    "requested_offload": offload,
                    "device": dec.device,
                    "reason": dec.reason,
                    "latency_ms": dt_ms,
                }
            )
    htp_info = verify_qnn_htp_ep()
    providers = inspect_qnn_model_providers(MODEL_15B_QNN) if MODEL_15B_QNN.exists() else []
    out = {
        "dispatch_latency_ms": summarize(timings_ms),
        "decisions": decisions,
        "verify_qnn_htp_ep": htp_info,
        "qnn_1_5b_providers": providers,
    }
    print(
        f"[L2] dispatch_med={out['dispatch_latency_ms']['median']}ms "
        f"htp_ready={htp_info.get('htp_ready')} providers={providers}"
    )
    return out


def bench_llama_variant(
    name: str,
    workload: str,
    args: list[str],
    prompt: str,
    port: int,
) -> dict[str, Any]:
    cmd = [
        str(CPU_BIN),
        "-m",
        str(MODEL_3B),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        *args,
    ]
    t_load0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        if not wait_http(f"http://127.0.0.1:{port}/health", timeout_s=90.0):
            return {"case": f"{name}_{workload}", "status": "TIMEOUT", "command": " ".join(cmd)}
        load_ms = round((time.perf_counter() - t_load0) * 1000, 1)
        rss_peak_b = proc_rss_bytes(proc.pid)

        for idx in range(WARMUP_RUNS + MEASURED_RUNS):
            is_warmup = idx < WARMUP_RUNS
            p_text = f"[run-id:{name}-{workload}-{idx}] {prompt}"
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
                        "max_tokens": MAX_NEW_TOKENS,
                        "temperature": 0.0,
                        "stream": True,
                        "cache_prompt": False,
                    },
                    timeout=120.0,
                ) as resp:
                    if resp.status_code != 200:
                        errors.append(f"iter {idx}: HTTP {resp.status_code} {resp.read()[:140]!r}")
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
                            "draft_n": timings.get("draft_n"),
                            "draft_n_accepted": timings.get("draft_n_accepted"),
                            "rss_gib": bytes_to_gib(rss_now),
                        }
                    )
            except Exception as exc:
                errors.append(f"iter {idx}: {exc}")

        out = {
            "case": f"{name}_{workload}",
            "config": name,
            "workload": workload,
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
            f"[L3] {out['case']}: load={load_ms}ms rss={out['rss_peak_gib']}GiB "
            f"pp={out['pp_tok_s']['median']} tg={out['tg_tok_s']['median']} "
            f"({out['tg_tok_s']['min']}-{out['tg_tok_s']['max']})"
        )
        return out
    finally:
        kill_proc_tree(proc.pid)


def _ensure_ollama_model(env: dict[str, str]) -> str | None:
    with tempfile.NamedTemporaryFile("w", suffix=".Modelfile", delete=False) as tf:
        tf.write(f"FROM {MODEL_3B}\nPARAMETER num_ctx 4096\n")
        mf = Path(tf.name)
    try:
        cp = subprocess.run(
            [str(OLLAMA_EXE), "create", "llama32-3b-local", "-f", str(mf)],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if cp.returncode != 0:
            return cp.stderr[-300:]
        return None
    finally:
        mf.unlink(missing_ok=True)


def bench_ollama_parity() -> dict[str, Any]:
    if not OLLAMA_EXE.exists():
        return {"status": "SKIPPED", "errors": ["ollama.exe missing"]}
    env = dict(os.environ)
    env["OLLAMA_HOST"] = f"127.0.0.1:{OLLAMA_PORT}"
    env["OLLAMA_MODELS"] = str(OLLAMA_MODELS)
    proc = subprocess.Popen(
        [str(OLLAMA_EXE), "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        if not wait_http(f"{OLLAMA_URL}/api/tags", timeout_s=30.0):
            return {"status": "TIMEOUT", "errors": ["serve_timeout"]}
        ver = httpx.get(f"{OLLAMA_URL}/api/version", timeout=5.0).json().get("version")
        err = _ensure_ollama_model(env)
        if err:
            return {"status": "FAIL", "errors": [err]}

        results: dict[str, Any] = {"version": ver}
        for workload, prompt in [("fresh", FIXED_PROMPT), ("code", CONTEXT_CODE)]:
            runs: list[dict[str, Any]] = []
            errors: list[str] = []
            load_ms: float | None = None
            peak_rss_b = 0
            for idx in range(WARMUP_RUNS + MEASURED_RUNS):
                is_warmup = idx < WARMUP_RUNS
                p_text = f"[run-id:ollama-{workload}-{idx}] {prompt}"
                t0 = time.perf_counter()
                ttft_ms: float | None = None
                final_meta: dict[str, Any] = {}
                try:
                    with httpx.stream(
                        "POST",
                        f"{OLLAMA_URL}/api/chat",
                        json={
                            "model": "llama32-3b-local",
                            "messages": [{"role": "user", "content": p_text}],
                            "stream": True,
                            "options": {
                                "temperature": 0.0,
                                "num_predict": MAX_NEW_TOKENS,
                                "num_ctx": 4096,
                            },
                        },
                        timeout=180.0,
                    ) as resp:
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
                                "tg_tok_s": round(
                                    final_meta.get("eval_count", 0) / (ev_ns / 1e9), 2
                                ),
                                "rss_gib": bytes_to_gib(rss_now),
                            }
                        )
                except Exception as exc:
                    errors.append(f"iter {idx}: {exc}")

            entry = {
                "case": f"ollama_v{ver}_{workload}",
                "config": f"ollama_v{ver}",
                "workload": workload,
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
                f"[L3] {entry['case']}: load={load_ms}ms rss={entry['rss_peak_gib']}GiB "
                f"pp={entry['pp_tok_s']['median']} tg={entry['tg_tok_s']['median']} "
                f"({entry['tg_tok_s']['min']}-{entry['tg_tok_s']['max']})"
            )
            results[workload] = entry
        return results
    finally:
        kill_proc_tree(proc.pid)


def bench_ollama_4k_restart() -> dict[str, Any]:
    """Compare Ollama v0.40.26 behavior on the exact same 4K 3-needle cold-restart recall."""
    if not OLLAMA_EXE.exists():
        return {"status": "SKIPPED", "errors": ["ollama.exe missing"]}
    env = dict(os.environ)
    env["OLLAMA_HOST"] = f"127.0.0.1:{OLLAMA_PORT}"
    env["OLLAMA_MODELS"] = str(OLLAMA_MODELS)
    doc_text = build_haystack(repeats_per_section=10)

    p1: subprocess.Popen[bytes] | None = None
    p2: subprocess.Popen[bytes] | None = None
    try:
        # Server 1: cold 4K prefill
        p1 = subprocess.Popen(
            [str(OLLAMA_EXE), "serve"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if not wait_http(f"{OLLAMA_URL}/api/tags", timeout_s=30.0):
            return {"status": "TIMEOUT_SERVER1"}
        t0 = time.perf_counter()
        r1 = httpx.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": "llama32-3b-local",
                "messages": [{"role": "user", "content": doc_text}],
                "stream": False,
                "options": {"temperature": 0.0, "num_predict": 8, "num_ctx": 4096},
            },
            timeout=240.0,
        )
        cold_wall_ms = round((time.perf_counter() - t0) * 1000, 1)
        rss_s1_gib = bytes_to_gib(proc_rss_bytes(p1.pid))
        if r1.status_code != 200:
            return {"status": "ERROR_COLD", "http_status": r1.status_code, "detail": r1.text[:250]}
        d1 = r1.json()
        cold_reply = d1.get("message", {}).get("content", "")
        pe_ns = max(d1.get("prompt_eval_duration", 1), 1)
        cold_pp = round(d1.get("prompt_eval_count", 0) / (pe_ns / 1e9), 2)

        # Full cold restart of Ollama server
        kill_proc_tree(p1.pid)
        p1 = None
        time.sleep(2.0)

        p2 = subprocess.Popen(
            [str(OLLAMA_EXE), "serve"],
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if not wait_http(f"{OLLAMA_URL}/api/tags", timeout_s=30.0):
            return {"status": "TIMEOUT_SERVER2"}
        t1 = time.perf_counter()
        r2 = httpx.post(
            f"{OLLAMA_URL}/api/chat",
            json={
                "model": "llama32-3b-local",
                "messages": [
                    {"role": "user", "content": doc_text},
                    {"role": "assistant", "content": cold_reply},
                    {"role": "user", "content": RECALL_QUESTION},
                ],
                "stream": False,
                "options": {"temperature": 0.0, "num_predict": 96, "num_ctx": 4096},
            },
            timeout=240.0,
        )
        restart_wall_ms = round((time.perf_counter() - t1) * 1000, 1)
        rss_s2_gib = bytes_to_gib(proc_rss_bytes(p2.pid))
        if r2.status_code != 200:
            return {
                "status": "ERROR_RESTART",
                "http_status": r2.status_code,
                "detail": r2.text[:250],
            }
        d2 = r2.json()
        ans = d2.get("message", {}).get("content", "")
        hits = {name: (tok.lower() in ans.lower()) for name, _, tok in NEEDLES}
        out = {
            "status": "PASS",
            "cold_prefill_wall_ms": cold_wall_ms,
            "cold_prompt_tokens": d1.get("prompt_eval_count"),
            "cold_pp_tok_s": cold_pp,
            "rss_s1_gib": rss_s1_gib,
            "after_restart_wall_ms": restart_wall_ms,
            "after_restart_prompt_tokens": d2.get("prompt_eval_count"),
            "rss_s2_gib": rss_s2_gib,
            "rss_peak_gib": max(rss_s1_gib, rss_s2_gib),
            "speedup_ratio": round(cold_wall_ms / max(restart_wall_ms, 1.0), 2),
            "recall_score": sum(hits.values()),
            "recall_hits": hits,
            "answer": ans[:300],
        }
        print(
            f"[L4-ollama-4k] cold={cold_wall_ms}ms after_restart={restart_wall_ms}ms "
            f"({out['speedup_ratio']}x) rss={out['rss_peak_gib']}GiB recall={out['recall_score']}/3"
        )
        return out
    finally:
        if p1 is not None:
            kill_proc_tree(p1.pid)
        if p2 is not None:
            kill_proc_tree(p2.pid)


def bench_layer4_memory() -> dict[str, Any]:
    cases = [
        ("sim_4gb_hdd", simulate_profile(4.0, StorageClass.HDD, channels=1), 1.88, 2.5, False),
        ("sim_8gb_sata", simulate_profile(8.0, StorageClass.SATA_SSD, channels=2), 2.5, 3.2, False),
        (
            "sim_16gb_nvme_moe",
            simulate_profile(16.0, StorageClass.NVME, channels=2),
            18.0,
            6.0,
            True,
        ),
    ]
    residency_ms: list[float] = []
    policies: list[dict[str, Any]] = []
    for label, prof, disk_gb, active_gb, is_moe in cases:
        budget = compute_memory_budget(prof)
        t0 = time.perf_counter()
        pol = plan_residency(prof, budget, disk_gb=disk_gb, active_ram_gb=active_gb, is_moe=is_moe)
        dt_ms = round((time.perf_counter() - t0) * 1000, 3)
        residency_ms.append(dt_ms)
        policies.append({"case": label, "latency_ms": dt_ms, **pol.model_dump(mode="json")})

    # Synthetic KVTC baseline
    rng = np.random.default_rng(2026)
    kv = (
        rng.normal(0, 1, size=(2048, 12)).astype(np.float32)
        @ rng.normal(0, 1, size=(12, 128)).astype(np.float32)
    )
    kvtc_synth = []
    for rank_ratio, bits in [(0.25, 8), (0.125, 4)]:
        _, stats = compress_kv_tensor(kv, rank_ratio=rank_ratio, bits=bits)
        kvtc_synth.append({"rank_ratio": rank_ratio, "bits": bits, **stats})

    ollama_4k = bench_ollama_4k_restart()
    out = {
        "residency_policy_latency_ms": summarize(residency_ms),
        "residency_policies": policies,
        "kvtc_synthetic_baseline": kvtc_synth,
        "ollama_4k_cold_restart": ollama_4k,
    }
    print(f"[L4] residency_med={out['residency_policy_latency_ms']['median']}ms")
    return out


def bench_layer5_vision() -> dict[str, Any]:
    """Exact 20-question text-index retrieval & abstention benchmark (NO image OCR)."""
    corpus = [
        ("p01", ["build", "code", "zebra"], "Build verification code is ZEBRA-7491-DELTA."),
        ("p02", ["telemetry", "port", "tcp"], "Telemetry collector listens on TCP port 49283."),
        ("p03", ["thermal", "latency", "p95"], "Thermal soak p95 latency target is 142.7 ms."),
        ("p04", ["swappiness", "linux", "sysctl"], "Linux vm.swappiness setting is 10."),
        ("p05", ["kv", "quant", "default"], "Default KV cache quantization is q8_0."),
        ("p06", ["qnn", "dll", "provider"], "ORT EP registers onnxruntime_providers_qnn.dll."),
        ("p07", ["adreno", "opencl", "vulkan"], "Adreno X1-45 uses OpenCL; Vulkan hung on init."),
        ("p08", ["gemma", "ple", "dense"], "Gemma 4 E4B is dense with Per-Layer Embeddings."),
        ("p09", ["slots", "llama-server", "np"], "Single-slot default passes -np 1 to server."),
        ("p10", ["repack", "ram", "threshold"], "Adaptive --no-repack activates on tight RAM."),
        ("p11", ["cram", "cache", "prompt"], "Prompt cache RAM cap defaults to 512 MiB."),
        ("p12", ["mascot", "shiba", "ui"], "Phase 4.5 mascot UI budget ceiling is 80 MB."),
        ("p13", ["voice", "vad", "silero"], "Layer 6 pairs silero-vad with on-demand STT."),
        ("p14", ["license", "mit", "repo"], "All seven N.A.D.I.A. repos use the MIT License."),
        ("p15", ["macos", "roadmap", "metal"], "macOS support is planned for a later milestone."),
    ]
    queries = [
        ("zebra verification code", "p01"),
        ("telemetry collector port", "p02"),
        ("thermal soak latency", "p03"),
        ("linux swappiness setting", "p04"),
        ("default kv quantization", "p05"),
        ("onnxruntime_providers_qnn dll", "p06"),
        ("adreno opencl vulkan", "p07"),
        ("gemma ple dense", "p08"),
        ("single slot np 1", "p09"),
        ("adaptive no-repack threshold", "p10"),
        ("prompt cache cram 512", "p11"),
        ("mascot shiba 80", "p12"),
        ("silero vad voice", "p13"),
        ("mit license repositories", "p14"),
        ("macos metal milestone", "p15"),
        ("kubernetes ingress tls certificate", None),
        ("sourdough starter hydration ratio", None),
        ("postgresql vacuum freeze tuning", None),
        ("terraform aws vpc peering", None),
        ("quantum entanglement bell inequality", None),
    ]
    with tempfile.TemporaryDirectory() as td:
        idx = OpticalMemoryIndex(Path(td))
        for pid, tags, summary in corpus:
            idx.archive_page(
                page_id=pid,
                session_id="eval20",
                turn_range="1-2",
                image_path=Path(td) / f"{pid}.png",
                tags=tags,
                summary=summary,
            )
        latencies_ms: list[float] = []
        ans_total = ans_hits = prec_hits = ret_total = abs_total = abs_ok = 0
        for q, expected in queries:
            t0 = time.perf_counter()
            hits = idx.search(q, limit=3)
            latencies_ms.append(round((time.perf_counter() - t0) * 1000, 3))
            hit_ids = [h.page_id for h in hits]
            if expected is None:
                abs_total += 1
                if len(hit_ids) == 0:
                    abs_ok += 1
            else:
                ans_total += 1
                if expected in hit_ids:
                    ans_hits += 1
                    prec_hits += 1
                ret_total += len(hit_ids)

    out = {
        "eval_type": "text_index_retrieval_eval (summary/tag match only; NO image OCR)",
        "corpus_pages": len(corpus),
        "queries_total": len(queries),
        "recall_at_3": round(ans_hits / max(ans_total, 1), 3),
        "precision_at_3": round(prec_hits / max(ret_total, 1), 3),
        "abstention_accuracy": round(abs_ok / max(abs_total, 1), 3),
        "latency_ms": summarize(latencies_ms),
    }
    print(
        f"[L5] recall@3={out['recall_at_3']} prec@3={out['precision_at_3']} "
        f"abstain={out['abstention_accuracy']} med_lat={out['latency_ms']['median']}ms"
    )
    return out


def bench_layer6_voice() -> dict[str, Any]:
    tiers = []
    latencies_ms: list[float] = []
    for ram in (4.0, 8.0, 16.0):
        prof = simulate_profile(ram, StorageClass.NVME, channels=2 if ram >= 8 else 1)
        budget = compute_memory_budget(prof)
        t0 = time.perf_counter()
        stack = recommend_full_stack(prof)
        dt_ms = round((time.perf_counter() - t0) * 1000, 3)
        latencies_ms.append(dt_ms)
        gate_eval = evaluate_voice_loop_gate(
            stt_id="tstt",
            tts_id="chotu-tts",
            first_audio_ms=820.0,
            stt_rtf=0.35,
            tts_rtf=0.22,
            peak_total_ram_gb=min(budget.total_model_budget_gb, 2.2),
            budget_gb=budget.total_model_budget_gb,
        )
        tiers.append(
            {
                "ram_gb": ram,
                "stack_latency_ms": dt_ms,
                "vad": stack.vad.sidecar.id if stack.vad else None,
                "stt": stack.stt.sidecar.id if stack.stt else None,
                "tts": stack.tts.sidecar.id if stack.tts else None,
                "ocr": stack.ocr.sidecar.id if stack.ocr else None,
                "llm": stack.llm.model.id if stack.llm else None,
                "contract_gate_overall_pass": gate_eval.overall_pass,
            }
        )
    out = {
        "eval_type": "contracts_and_sidecar_selection (no live STT/TTS audio yet)",
        "stack_selection_latency_ms": summarize(latencies_ms),
        "tiers": tiers,
    }
    print(f"[L6] stack_med={out['stack_selection_latency_ms']['median']}ms tiers={len(tiers)}")
    return out


def export_per_layer_json(record: dict[str, Any]) -> list[Path]:
    """Split aggregate baseline JSON (+ Phase 2 E2E if present) into per-layer raw snapshots."""
    layers_dir = REPO_ROOT / "docs" / "benchmarks" / "results" / "layers"
    layers_dir.mkdir(parents=True, exist_ok=True)
    p2_e2e_path = (
        REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase2_e2e.json"
    )
    p2_e2e = json.loads(p2_e2e_path.read_text(encoding="utf-8")) if p2_e2e_path.exists() else {}
    p2_cl_path = (
        REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase2_closure.json"
    )
    p2_cl = json.loads(p2_cl_path.read_text(encoding="utf-8")) if p2_cl_path.exists() else {}
    p12_path = (
        REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase1_2_final.json"
    )
    p12 = json.loads(p12_path.read_text(encoding="utf-8")) if p12_path.exists() else {}
    p3_path = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase3.json"
    p3 = json.loads(p3_path.read_text(encoding="utf-8")) if p3_path.exists() else {}
    p3c_path = (
        REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase3_compare.json"
    )
    p3c = json.loads(p3c_path.read_text(encoding="utf-8")) if p3c_path.exists() else {}

    meta = {
        "schema_version": record.get("schema_version", "1.0"),
        "timestamp_utc": record.get("timestamp_utc"),
        "git_commit": record.get("git_commit"),
        "power_scheme": record.get("power_scheme"),
        "device": record.get("device"),
        "models": record.get("models"),
    }
    payloads: dict[str, dict[str, Any]] = {
        "layer1_profiler.json": {
            **meta,
            "layer": "layer1_profiler",
            "repo": "nadia-profiler",
            "data": record.get("layer1_profiler"),
        },
        "layer2_router.json": {
            **meta,
            "layer": "layer2_router",
            "repo": "nadia-router",
            "data": {
                **(record.get("layer2_router") or {}),
                "phase3_opencl_moe_checks": [
                    c
                    for c in (p3.get("olmoe_1b_7b_sweep") or [])
                    + (p3.get("qwen3_30b_a3b_sweep") or [])
                    if "opencl" in str(c.get("case", ""))
                ],
            },
        },
        "layer3_compute.json": {
            **meta,
            "layer": "layer3_compute",
            "repo": "nadia-compute",
            "data": {
                **(record.get("layer3_compute_parity") or {}),
                "phase2_ngram_sweep_3b_code": p2_e2e.get("ngram_sweep_3b_code"),
                "phase2_native_mtp_qwen3_5_2b": p2_cl.get("native_mtp_qwen3_5_2b"),
                "phase1_bitnet_2b4t_tq2_5run": p12.get("bitnet_2b4t_tq2_5run"),
                "phase2_qwen3_8b_speculation_sweep": p12.get("qwen3_8b_speculation_sweep"),
                "phase3_olmoe_1b_7b_sweep": p3.get("olmoe_1b_7b_sweep"),
                "phase3_qwen3_30b_a3b_sweep": p3.get("qwen3_30b_a3b_sweep"),
                "phase3_olmoe_compare": p3c.get("olmoe_comparison"),
                "phase3_qwen3_30b_compare": p3c.get("qwen3_30b_comparison"),
            },
        },
        "layer4_memory.json": {
            **meta,
            "layer": "layer4_memory",
            "repo": "nadia-memory",
            "data": {
                **(record.get("layer4_memory") or {}),
                "phase2_gateway_e2e_q8_ngram_cache": p2_e2e.get("gateway_e2e_kv_session"),
                "phase2_gateway_e2e_q4_ngram_mod": p2_e2e.get(
                    "gateway_e2e_kv_session_q4_ngram_mod"
                ),
                "phase2_kv_quant_slot_comparison": p2_e2e.get("kv_quant_slot_comparison"),
                "phase2_real_f16_kvtc_slots": p2_cl.get("real_f16_kvtc_slots"),
                "phase2_gateway_e2e_kvtc": p2_cl.get("gateway_e2e_kvtc"),
                "phase2_asymmetric_sink_kvtc_f16": p12.get("asymmetric_sink_kvtc_f16"),
                "phase3_gateway_moe_telemetry_e2e": p3.get("gateway_moe_telemetry_e2e"),
            },
        },
        "layer5_vision.json": {
            **meta,
            "layer": "layer5_vision",
            "repo": "nadia-vision",
            "data": record.get("layer5_vision"),
        },
        "layer6_voice.json": {
            **meta,
            "layer": "layer6_voice",
            "repo": "nadia-voice",
            "data": record.get("layer6_voice"),
        },
    }
    written: list[Path] = []
    for fname, body in payloads.items():
        target = layers_dir / fname
        target.write_text(json.dumps(body, indent=2), encoding="utf-8")
        written.append(target)
    return written


def main() -> None:
    import sys

    if "--export-layers-only" in sys.argv:
        if not OUT_JSON.exists():
            raise FileNotFoundError(f"Baseline JSON not found: {OUT_JSON}")
        record = json.loads(OUT_JSON.read_text(encoding="utf-8"))
        for p in export_per_layer_json(record):
            print(f"EXPORTED: {p}")
        return

    vm = psutil.virtual_memory()
    print("=== Layers 1, 2, 5, 6 Baselines ===")
    l1 = bench_layer1_profiler()
    l2 = bench_layer2_router()
    l5 = bench_layer5_vision()
    l6 = bench_layer6_voice()

    print("=== Layer 3: Phase 1.5 vs Phase 2 vs Raw llama.cpp vs Ollama v0.40.26 ===")
    variants = [
        (
            "raw_llama_default",
            ["-t", "8", "-c", "4096", "-fa", "off", "-ctk", "f16", "-ctv", "f16", "-np", "4"],
            18501,
        ),
        (
            "nadia_p15_norepack",
            [
                "-t",
                "6",
                "-c",
                "4096",
                "-fa",
                "on",
                "-ctk",
                "q8_0",
                "-ctv",
                "q8_0",
                "-np",
                "1",
                "--no-repack",
            ],
            18502,
        ),
        (
            "nadia_p2_ngram_mod_q8",
            [
                "-t",
                "6",
                "-c",
                "4096",
                "-fa",
                "on",
                "-ctk",
                "q8_0",
                "-ctv",
                "q8_0",
                "-np",
                "1",
                "--no-repack",
                "--spec-type",
                "ngram-mod",
            ],
            18503,
        ),
        (
            "nadia_p2_ngram_mod_q4",
            [
                "-t",
                "6",
                "-c",
                "4096",
                "-fa",
                "on",
                "-ctk",
                "q4_0",
                "-ctv",
                "q4_0",
                "-np",
                "1",
                "--no-repack",
                "--spec-type",
                "ngram-mod",
            ],
            18504,
        ),
    ]
    l3_llama: list[dict[str, Any]] = []
    for name, args, base_port in variants:
        l3_llama.append(bench_llama_variant(name, "fresh", args, FIXED_PROMPT, base_port))
        l3_llama.append(bench_llama_variant(name, "code", args, CONTEXT_CODE, base_port + 10))

    l3_ollama = bench_ollama_parity()

    print("=== Layer 4: Residency, Synthetic KVTC & Ollama 4K Cold-Restart ===")
    l4 = bench_layer4_memory()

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
            "llama_3_2_3b_q4": sha256_file(MODEL_3B),
        },
        "layer1_profiler": l1,
        "layer2_router": l2,
        "layer3_compute_parity": {
            "llama_variants": l3_llama,
            "ollama": l3_ollama,
        },
        "layer4_memory": l4,
        "layer5_vision": l5,
        "layer6_voice": l6,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    for p in export_per_layer_json(record):
        print(f"EXPORTED: {p}")
    print(f"SAVED: {OUT_JSON}")


if __name__ == "__main__":
    main()
