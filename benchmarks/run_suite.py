"""Reproducible N.A.D.I.A. benchmark & ablation suite (schema v1.0).

Implements controlled single-variable ablations, 1 warm-up + 5 measured runs,
median/min/max/stdev statistics, model SHA-256 hashes, active power scheme,
exact command lines, single-client comparisons (raw llama-server vs. NADIA vs.
Ollama), QNN provider inspection, and a 20-question text-index retrieval eval.

Usage:
    python benchmarks/run_suite.py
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
from nadia_compute import (
    clear_qnn_cache,
    inspect_qnn_model_providers,
    run_qnn_prompt,
    verify_qnn_htp_ep,
)
from nadia_vision import OpticalMemoryIndex

REPO_ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
CPU_BIN = HOME / "bin" / "ik_llama" / "llama-server.exe"
OLLAMA_EXE = HOME / "tools" / "ollama" / "ollama.exe"
OLLAMA_MODELS = HOME / "tools" / "ollama_models"
OLLAMA_PORT = 11437
OLLAMA_URL = f"http://127.0.0.1:{OLLAMA_PORT}"

MODEL_3B_GGUF = HOME / "models" / "llama-3.2-3b-q4" / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
MODEL_15B_QNN = HOME / "models" / "qwen2.5-1.5b-qnn"

OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_controlled.json"

FIXED_PROMPT = (
    "Explain why memory bandwidth limits autoregressive token generation on local CPUs, "
    "and list three practical mitigations for 4 to 16 GB RAM laptops."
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


def git_commit() -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.stdout.strip() or "unknown"
    except OSError:
        return "unknown"


def get_power_scheme() -> str | None:
    if platform.system().lower() != "windows":
        return None
    try:
        proc = subprocess.run(
            ["powercfg", "/getactivescheme"], capture_output=True, text=True, check=False
        )
        return proc.stdout.strip() or None
    except OSError:
        return None


def summarize(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"median": None, "min": None, "max": None, "stdev": None}
    return {
        "median": round(statistics.median(values), 2),
        "min": round(min(values), 2),
        "max": round(max(values), 2),
        "stdev": round(statistics.stdev(values), 2) if len(values) > 1 else 0.0,
    }


def wait_http(url: str, timeout_s: float = 90.0) -> bool:
    deadline = time.perf_counter() + timeout_s
    while time.perf_counter() < deadline:
        try:
            r = httpx.get(url, timeout=2.0)
            if r.status_code < 500:
                return True
        except Exception:
            pass
        time.sleep(0.5)
    return False


def proc_tree_rss_bytes(pid: int) -> int:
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


def bytes_to_gib(n: int) -> float:
    return round(n / (1024**3), 3)


def bench_llama_case(
    name: str,
    note: str,
    args: list[str],
    port: int,
) -> dict[str, Any]:
    cmd = [
        str(CPU_BIN),
        "-m",
        str(MODEL_3B_GGUF),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        *args,
    ]
    avail_before = psutil.virtual_memory().available
    t_load0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        if not wait_http(f"http://127.0.0.1:{port}/health", timeout_s=90.0):
            return {
                "case": name,
                "command": " ".join(cmd),
                "status": "TIMEOUT",
                "errors": ["health_timeout"],
            }
        load_ms = round((time.perf_counter() - t_load0) * 1000, 1)
        rss_idle_b = proc_tree_rss_bytes(proc.pid)

        total_iters = WARMUP_RUNS + MEASURED_RUNS
        peak_rss_b = rss_idle_b
        min_avail_b = psutil.virtual_memory().available
        for idx in range(total_iters):
            is_warmup = idx < WARMUP_RUNS
            # Unique prefix prevents prefix caching from skewing fresh prompt_eval measurements.
            prompt = f"[run-id:{name}-{idx}] {FIXED_PROMPT}"
            t0 = time.perf_counter()
            ttft_ms: float | None = None
            chunks = 0
            text_parts: list[str] = []
            timings: dict[str, Any] = {}
            usage: dict[str, Any] = {}
            try:
                with httpx.stream(
                    "POST",
                    f"http://127.0.0.1:{port}/v1/chat/completions",
                    json={
                        "model": "local",
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": MAX_NEW_TOKENS,
                        "temperature": 0.0,
                        "stream": True,
                        "cache_prompt": False,
                    },
                    timeout=120.0,
                ) as resp:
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
                            chunks += 1
                            text_parts.append(delta)
                        if "timings" in obj:
                            timings = obj["timings"]
                        if "usage" in obj:
                            usage = obj["usage"]
                wall_ms = round((time.perf_counter() - t0) * 1000, 1)
                rss_now = proc_tree_rss_bytes(proc.pid)
                peak_rss_b = max(peak_rss_b, rss_now)
                min_avail_b = min(min_avail_b, psutil.virtual_memory().available)
                if not is_warmup:
                    runs.append(
                        {
                            "iter": idx - WARMUP_RUNS + 1,
                            "ttft_ms": ttft_ms,
                            "wall_ms": wall_ms,
                            "prompt_tokens": usage.get("prompt_tokens"),
                            "completion_tokens": usage.get("completion_tokens") or chunks,
                            "pp_tok_s": round(float(timings.get("prompt_per_second", 0.0)), 2),
                            "tg_tok_s": round(float(timings.get("predicted_per_second", 0.0)), 2),
                            "rss_gib": bytes_to_gib(rss_now),
                        }
                    )
            except Exception as exc:
                errors.append(f"iter {idx}: {exc}")

        res = {
            "case": name,
            "note": note,
            "command": " ".join(cmd),
            "status": "PASS" if len(runs) == MEASURED_RUNS else "PARTIAL",
            "load_ms": load_ms,
            "sys_avail_before_gib": bytes_to_gib(avail_before),
            "sys_avail_min_during_gib": bytes_to_gib(min_avail_b),
            "rss_idle_gib": bytes_to_gib(rss_idle_b),
            "rss_peak_gib": bytes_to_gib(peak_rss_b),
            "ttft_ms": summarize([r["ttft_ms"] for r in runs if r["ttft_ms"] is not None]),
            "pp_tok_s": summarize([r["pp_tok_s"] for r in runs]),
            "tg_tok_s": summarize([r["tg_tok_s"] for r in runs]),
            "runs": runs,
            "errors": errors,
        }
        print(
            f"[ablation] {name}: load={load_ms}ms rss={res['rss_peak_gib']}GiB "
            f"pp={res['pp_tok_s']['median']} tg={res['tg_tok_s']['median']} "
            f"({res['tg_tok_s']['min']}-{res['tg_tok_s']['max']})"
        )
        return res
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def bench_ollama_case() -> dict[str, Any]:
    if not OLLAMA_EXE.exists():
        return {"case": "ollama_v0.40.26", "status": "SKIPPED", "errors": ["ollama.exe missing"]}
    env = dict(os.environ)
    env["OLLAMA_HOST"] = f"127.0.0.1:{OLLAMA_PORT}"
    env["OLLAMA_MODELS"] = str(OLLAMA_MODELS)
    avail_before = psutil.virtual_memory().available
    proc = subprocess.Popen(
        [str(OLLAMA_EXE), "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        if not wait_http(f"{OLLAMA_URL}/api/tags", timeout_s=30.0):
            return {"case": "ollama", "status": "TIMEOUT", "errors": ["serve_timeout"]}
        ver = httpx.get(f"{OLLAMA_URL}/api/version", timeout=5.0).json().get("version")
        # Ensure identical model tag exists
        with tempfile.NamedTemporaryFile("w", suffix=".Modelfile", delete=False) as tf:
            tf.write(f"FROM {MODEL_3B_GGUF}\nPARAMETER num_ctx 4096\n")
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
                return {"case": "ollama", "status": "FAIL", "errors": [cp.stderr[-300:]]}
        finally:
            mf.unlink(missing_ok=True)

        load_ms: float | None = None
        peak_rss_b = 0
        min_avail_b = psutil.virtual_memory().available
        for idx in range(WARMUP_RUNS + MEASURED_RUNS):
            is_warmup = idx < WARMUP_RUNS
            prompt = f"[run-id:ollama-{idx}] {FIXED_PROMPT}"
            t0 = time.perf_counter()
            ttft_ms: float | None = None
            final_meta: dict[str, Any] = {}
            try:
                with httpx.stream(
                    "POST",
                    f"{OLLAMA_URL}/api/chat",
                    json={
                        "model": "llama32-3b-local",
                        "messages": [{"role": "user", "content": prompt}],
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
                wall_ms = round((time.perf_counter() - t0) * 1000, 1)
                if is_warmup and final_meta.get("load_duration"):
                    load_ms = round(final_meta["load_duration"] / 1e6, 1)
                rss_now = proc_tree_rss_bytes(proc.pid)
                peak_rss_b = max(peak_rss_b, rss_now)
                min_avail_b = min(min_avail_b, psutil.virtual_memory().available)
                pe_ns = max(final_meta.get("prompt_eval_duration", 1), 1)
                ev_ns = max(final_meta.get("eval_duration", 1), 1)
                if not is_warmup:
                    runs.append(
                        {
                            "iter": idx - WARMUP_RUNS + 1,
                            "ttft_ms": ttft_ms,
                            "wall_ms": wall_ms,
                            "prompt_tokens": final_meta.get("prompt_eval_count"),
                            "completion_tokens": final_meta.get("eval_count"),
                            "pp_tok_s": round(
                                final_meta.get("prompt_eval_count", 0) / (pe_ns / 1e9), 2
                            ),
                            "tg_tok_s": round(final_meta.get("eval_count", 0) / (ev_ns / 1e9), 2),
                            "rss_gib": bytes_to_gib(rss_now),
                        }
                    )
            except Exception as exc:
                errors.append(f"iter {idx}: {exc}")

        res = {
            "case": f"ollama_v{ver}",
            "note": "Identical GGUF imported via Modelfile with num_ctx=4096; streaming /api/chat",
            "command": f"{OLLAMA_EXE} serve (OLLAMA_HOST=127.0.0.1:{OLLAMA_PORT})",
            "status": "PASS" if len(runs) == MEASURED_RUNS else "PARTIAL",
            "load_ms": load_ms,
            "sys_avail_before_gib": bytes_to_gib(avail_before),
            "sys_avail_min_during_gib": bytes_to_gib(min_avail_b),
            "rss_peak_gib": bytes_to_gib(peak_rss_b),
            "ttft_ms": summarize([r["ttft_ms"] for r in runs if r["ttft_ms"] is not None]),
            "pp_tok_s": summarize([r["pp_tok_s"] for r in runs]),
            "tg_tok_s": summarize([r["tg_tok_s"] for r in runs]),
            "runs": runs,
            "errors": errors,
        }
        print(
            f"[ollama] v{ver}: load={load_ms}ms rss={res['rss_peak_gib']}GiB "
            f"pp={res['pp_tok_s']['median']} tg={res['tg_tok_s']['median']} "
            f"({res['tg_tok_s']['min']}-{res['tg_tok_s']['max']})"
        )
        return res
    finally:
        try:
            par = psutil.Process(proc.pid)
            for child in par.children(recursive=True):
                try:
                    child.terminate()
                except psutil.Error:
                    pass
        except psutil.Error:
            pass
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def bench_qnn_5run() -> dict[str, Any]:
    if not MODEL_15B_QNN.exists():
        return {"status": "SKIPPED"}
    clear_qnn_cache()
    htp_info = verify_qnn_htp_ep()
    providers = inspect_qnn_model_providers(MODEL_15B_QNN)
    try:
        cold = run_qnn_prompt(
            model_dir=MODEL_15B_QNN,
            prompt=f"[cold] {FIXED_PROMPT}",
            max_tokens=MAX_NEW_TOKENS,
            do_sample=False,
        )
        runs: list[dict[str, Any]] = []
        for idx in range(MEASURED_RUNS):
            r = run_qnn_prompt(
                model_dir=MODEL_15B_QNN,
                prompt=f"[run-id:qnn-{idx}] {FIXED_PROMPT}",
                max_tokens=MAX_NEW_TOKENS,
                do_sample=False,
            )
            runs.append(
                {
                    "iter": idx + 1,
                    "ttft_ms": r["ttft_ms"],
                    "prompt_tokens": r["prompt_tokens"],
                    "completion_tokens": r["completion_tokens"],
                    "pp_tok_s": r["prompt_tok_s"],
                    "tg_tok_s": r["decode_tok_s"],
                    "rss_gib": r["rss_gb"],
                }
            )
        out = {
            "model": "qwen2.5-1.5b-qnn",
            "verify_qnn_htp_ep": htp_info,
            "provider_configured": providers,
            "cold_run": {k: v for k, v in cold.items() if k != "text"},
            "warm_ttft_ms": summarize([r["ttft_ms"] for r in runs]),
            "warm_pp_tok_s": summarize([r["pp_tok_s"] for r in runs]),
            "warm_tg_tok_s": summarize([r["tg_tok_s"] for r in runs]),
            "warm_rss_gib": summarize([r["rss_gib"] for r in runs]),
            "runs": runs,
        }
        print(
            f"[qnn-5run] cold_load={cold['load_s']}s ({cold['decode_tok_s']} tg) | "
            f"warm_pp={out['warm_pp_tok_s']['median']} warm_tg={out['warm_tg_tok_s']['median']} "
            f"({out['warm_tg_tok_s']['min']}-{out['warm_tg_tok_s']['max']}) providers={providers}"
        )
        return out
    finally:
        clear_qnn_cache()


def eval_text_index_20q() -> dict[str, Any]:
    """20-question text-index retrieval & abstention evaluation (NO image OCR involved)."""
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
        # 5 unanswerable abstention queries (expected = None)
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
        answerable_total = 0
        answerable_hits = 0
        precision_hits = 0
        retrieved_total = 0
        abstain_total = 0
        abstain_correct = 0
        details: list[dict[str, Any]] = []

        for q, expected in queries:
            t0 = time.perf_counter()
            hits = idx.search(q, limit=3)
            latencies_ms.append(round((time.perf_counter() - t0) * 1000, 3))
            hit_ids = [h.page_id for h in hits]
            if expected is None:
                abstain_total += 1
                ok = len(hit_ids) == 0
                if ok:
                    abstain_correct += 1
            else:
                answerable_total += 1
                ok = expected in hit_ids
                if ok:
                    answerable_hits += 1
                    precision_hits += 1
                retrieved_total += len(hit_ids)
            details.append({"query": q, "expected": expected, "retrieved": hit_ids, "pass": ok})

    out = {
        "eval_type": "text_index_retrieval_eval (summary/tag match only; NO image OCR)",
        "corpus_pages": len(corpus),
        "queries_total": len(queries),
        "recall_at_3": round(answerable_hits / max(answerable_total, 1), 3),
        "precision_at_3": round(precision_hits / max(retrieved_total, 1), 3),
        "abstention_accuracy": round(abstain_correct / max(abstain_total, 1), 3),
        "latency_ms": summarize(latencies_ms),
        "details": details,
    }
    print(
        f"[text-index-20q] recall@3={out['recall_at_3']} precision@3={out['precision_at_3']} "
        f"abstention={out['abstention_accuracy']} med_lat={out['latency_ms']['median']}ms"
    )
    return out


def main() -> None:
    vm = psutil.virtual_memory()
    print("Computing SHA-256 hash of Llama-3.2-3B-Instruct-Q4_K_M.gguf ...")
    gguf_sha = sha256_file(MODEL_3B_GGUF)
    llama_ver = subprocess.run(
        [str(CPU_BIN), "--version"], capture_output=True, text=True, check=False
    ).stderr.strip() or subprocess.run(
        [str(CPU_BIN), "--version"], capture_output=True, text=True, check=False
    ).stdout.strip()

    ablation_cases = [
        (
            "A0_baseline_raw",
            "Raw baseline: -t 8, f16 KV, FA off, 4 slots, repack on",
            ["-t", "8", "-c", "4096", "-fa", "off", "-ctk", "f16", "-ctv", "f16", "-np", "4"],
            18201,
        ),
        (
            "A1_only_np1",
            "Single-variable delta vs A0: -np 1",
            ["-t", "8", "-c", "4096", "-fa", "off", "-ctk", "f16", "-ctv", "f16", "-np", "1"],
            18202,
        ),
        (
            "A2_add_q8_fa",
            "Single-variable delta vs A1: -fa on -ctk q8_0 -ctv q8_0",
            ["-t", "8", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-np", "1"],
            18203,
        ),
        (
            "A3_add_t6",
            "Single-variable delta vs A2: -t 6 (repack on)",
            ["-t", "6", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-np", "1"],
            18204,
        ),
        (
            "A4_add_norepack",
            "Single-variable delta vs A3: --no-repack",
            [
                "-t", "6", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
                "-np", "1", "--no-repack",
            ],
            18205,
        ),
    ]

    ablation_results = [bench_llama_case(*c) for c in ablation_cases]
    ollama_result = bench_ollama_case()
    qnn_result = bench_qnn_5run()
    text_index_result = eval_text_index_20q()

    record: dict[str, Any] = {
        "schema_version": "1.0",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": git_commit(),
        "device": {
            "os": platform.platform(),
            "machine": platform.machine(),
            "cpu_physical_cores": psutil.cpu_count(logical=False),
            "cpu_logical_cores": psutil.cpu_count(logical=True),
            "ram_total_bytes": vm.total,
            "ram_total_gib": bytes_to_gib(vm.total),
            "ram_available_start_gib": bytes_to_gib(vm.available),
            "power_scheme": get_power_scheme(),
            "temperature_c": None,
        },
        "runtime": {
            "llama_server_version": llama_ver[:160],
            "warmup_runs": WARMUP_RUNS,
            "measured_runs": MEASURED_RUNS,
            "max_new_tokens": MAX_NEW_TOKENS,
        },
        "model_3b": {
            "path": str(MODEL_3B_GGUF),
            "size_bytes": MODEL_3B_GGUF.stat().st_size if MODEL_3B_GGUF.exists() else None,
            "sha256": gguf_sha,
        },
        "ablation_3b_single_client": ablation_results,
        "ollama_3b_single_client": ollama_result,
        "qnn_1_5b_5run": qnn_result,
        "text_index_20q_eval": text_index_result,
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"SAVED: {OUT_JSON}")


if __name__ == "__main__":
    main()
