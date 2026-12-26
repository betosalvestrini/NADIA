"""Phase 1.5 closure benchmark suite: 5-run 1B, fair 5-run 8B & live gateway reliability.

Schema v1.0:
  - Captures git commit, UTC timestamp, active power scheme, exact GiB, model SHA-256,
    exact commands, 1 warm-up + 5 measured runs (median, min, max, stdev), and raw runs.
  - Runs live end-to-end gateway tests against `nadia serve qwen2.5-1.5b-qnn`:
    SSE streaming, 2 concurrent HTTP requests, client disconnect/cancel recovery,
    and archived text-index recall (3/3 needle check).
"""

from __future__ import annotations

import asyncio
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

REPO_ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
NADIA_EXE = REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
CPU_BIN = HOME / "bin" / "ik_llama" / "llama-server.exe"
OCL_BIN = HOME / "bin" / "ik_llama_opencl_adreno" / "llama-server.exe"

MODEL_1B = HOME / "models" / "llama-3.2-1b-q4" / "Llama-3.2-1B-Instruct-Q4_K_M.gguf"
MODEL_8B = HOME / "models" / "qwen3-8b-q4" / "Qwen3-8B-Q4_K_M.gguf"
OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_1b_8b_gateway.json"

FIXED_PROMPT = (
    "Explain why memory bandwidth limits autoregressive token generation on local CPUs, "
    "and list three practical mitigations for 4 to 16 GB RAM laptops."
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


def score_recall(text: str) -> dict[str, Any]:
    hits = {name: (token.lower() in text.lower()) for name, _, token in NEEDLES}
    return {"score": sum(hits.values()), "total": len(NEEDLES), "hits": hits}


def git_commit() -> str:
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "rev-parse", "--short", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() or "unknown"


def get_power_scheme() -> str | None:
    if platform.system().lower() != "windows":
        return None
    proc = subprocess.run(
        ["powercfg", "/getactivescheme"], capture_output=True, text=True, check=False
    )
    return proc.stdout.strip() or None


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


def build_haystack(repeats_per_section: int = 10) -> str:
    filler = HAYSTACK_FILLER * repeats_per_section
    s1 = f"Section 1 (Build Metadata): {filler} {NEEDLES[0][1]} {filler}"
    s2 = f"Section 2 (Telemetry Config): {filler} {NEEDLES[1][1]} {filler}"
    s3 = f"Section 3 (Thermal Soak): {filler} {NEEDLES[2][1]} {filler}"
    return f"{s1}\n\n{s2}\n\n{s3}"


def bench_llama_5run(
    name: str,
    exe: Path,
    model: Path,
    args: list[str],
    port: int,
    max_tokens: int = 128,
    run_recall: bool = False,
    doc_text: str = "",
) -> dict[str, Any]:
    cmd = [str(exe), "-m", str(model), "--host", "127.0.0.1", "--port", str(port), *args]
    avail_before = psutil.virtual_memory().available
    t_load0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    recall_out: dict[str, Any] | None = None
    try:
        if not wait_http(f"http://127.0.0.1:{port}/health", timeout_s=90.0):
            return {"case": name, "command": " ".join(cmd), "status": "TIMEOUT", "errors": ["load"]}
        load_ms = round((time.perf_counter() - t_load0) * 1000, 1)
        rss_idle_b = proc_rss_bytes(proc.pid)
        peak_rss_b = rss_idle_b

        for idx in range(6):  # 1 warm-up + 5 measured
            is_warmup = idx == 0
            prompt = f"[run-id:{name}-{idx}] {FIXED_PROMPT}"
            t0 = time.perf_counter()
            ttft_ms: float | None = None
            timings: dict[str, Any] = {}
            usage: dict[str, Any] = {}
            try:
                with httpx.stream(
                    "POST",
                    f"http://127.0.0.1:{port}/v1/chat/completions",
                    json={
                        "model": "local",
                        "messages": [{"role": "user", "content": prompt}],
                        "max_tokens": max_tokens,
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
                        if delta and ttft_ms is None:
                            ttft_ms = round((time.perf_counter() - t0) * 1000, 1)
                        if "timings" in obj:
                            timings = obj["timings"]
                        if "usage" in obj:
                            usage = obj["usage"]
                wall_ms = round((time.perf_counter() - t0) * 1000, 1)
                rss_now = proc_rss_bytes(proc.pid)
                peak_rss_b = max(peak_rss_b, rss_now)
                if not is_warmup:
                    runs.append(
                        {
                            "iter": idx,
                            "ttft_ms": ttft_ms,
                            "wall_ms": wall_ms,
                            "prompt_tokens": usage.get("prompt_tokens"),
                            "completion_tokens": usage.get("completion_tokens"),
                            "pp_tok_s": round(float(timings.get("prompt_per_second", 0.0)), 2),
                            "tg_tok_s": round(float(timings.get("predicted_per_second", 0.0)), 2),
                            "rss_gib": bytes_to_gib(rss_now),
                        }
                    )
            except Exception as exc:
                errors.append(f"iter {idx}: {exc}")

        if run_recall and doc_text:
            try:
                t0 = time.perf_counter()
                r = httpx.post(
                    f"http://127.0.0.1:{port}/v1/chat/completions",
                    json={
                        "model": "local",
                        "messages": [
                            {"role": "user", "content": f"{doc_text}\n\n{RECALL_QUESTION}"}
                        ],
                        "max_tokens": 96,
                        "temperature": 0.0,
                    },
                    timeout=180.0,
                )
                d = r.json()
                txt = d["choices"][0]["message"]["content"]
                tm = d.get("timings", {})
                rss_now = proc_rss_bytes(proc.pid)
                peak_rss_b = max(peak_rss_b, rss_now)
                recall_out = {
                    "wall_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "prompt_tokens": d.get("usage", {}).get("prompt_tokens"),
                    "completion_tokens": d.get("usage", {}).get("completion_tokens"),
                    "pp_tok_s": round(float(tm.get("prompt_per_second", 0.0)), 2),
                    "tg_tok_s": round(float(tm.get("predicted_per_second", 0.0)), 2),
                    "rss_gib": bytes_to_gib(rss_now),
                    "recall": score_recall(txt),
                    "answer": txt[:300],
                }
            except Exception as exc:
                recall_out = {"error": str(exc)}

        out = {
            "case": name,
            "command": " ".join(cmd),
            "status": "PASS" if len(runs) == 5 else "PARTIAL",
            "load_ms": load_ms,
            "sys_avail_before_gib": bytes_to_gib(avail_before),
            "rss_idle_gib": bytes_to_gib(rss_idle_b),
            "rss_peak_gib": bytes_to_gib(peak_rss_b),
            "ttft_ms": summarize([r["ttft_ms"] for r in runs if r["ttft_ms"] is not None]),
            "pp_tok_s": summarize([r["pp_tok_s"] for r in runs]),
            "tg_tok_s": summarize([r["tg_tok_s"] for r in runs]),
            "recall_4k": recall_out,
            "runs": runs,
            "errors": errors,
        }
        rec_s = recall_out.get("recall", {}).get("score") if recall_out else None
        print(
            f"[5run] {name}: load={load_ms}ms rss={out['rss_peak_gib']}GiB "
            f"pp={out['pp_tok_s']['median']} tg={out['tg_tok_s']['median']} "
            f"({out['tg_tok_s']['min']}-{out['tg_tok_s']['max']}) recall={rec_s}"
        )
        return out
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_live_gateway_reliability() -> dict[str, Any]:
    port = 18084
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [
            str(NADIA_EXE),
            "serve",
            "qwen2.5-1.5b-qnn",
            "--optical-recall",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not wait_http(f"{base}/health", timeout_s=30.0):
            return {"status": "TIMEOUT"}

        # A. SSE Streaming check
        t0 = time.perf_counter()
        ttft_ms: float | None = None
        chunks = 0
        saw_done = False
        done_metrics: dict[str, Any] = {}
        with httpx.stream(
            "POST",
            f"{base}/v1/chat/completions",
            json={
                "model": "qwen2.5-1.5b-qnn",
                "messages": [{"role": "user", "content": FIXED_PROMPT}],
                "max_tokens": 48,
                "stream": True,
            },
            timeout=90.0,
        ) as resp:
            for line in resp.iter_lines():
                if not line.startswith("data: "):
                    continue
                raw = line[6:].strip()
                if raw == "[DONE]":
                    saw_done = True
                    break
                obj = json.loads(raw)
                if obj["choices"][0].get("delta", {}).get("content"):
                    if ttft_ms is None:
                        ttft_ms = round((time.perf_counter() - t0) * 1000, 1)
                    chunks += 1
                if "nadia_timings" in obj:
                    done_metrics = obj["nadia_timings"]

        # B. Two concurrent HTTP requests (verifies qnn_lock serializes cleanly on real NPU)
        async def _concurrent() -> list[dict[str, Any]]:
            async with httpx.AsyncClient(timeout=90.0) as client:
                r1, r2 = await asyncio.gather(
                    client.post(
                        f"{base}/v1/chat/completions",
                        json={
                            "model": "qwen2.5-1.5b-qnn",
                            "messages": [{"role": "user", "content": "Say hello in one sentence."}],
                            "max_tokens": 24,
                        },
                    ),
                    client.post(
                        f"{base}/v1/chat/completions",
                        json={
                            "model": "qwen2.5-1.5b-qnn",
                            "messages": [{"role": "user", "content": "Name one planet."}],
                            "max_tokens": 24,
                        },
                    ),
                )
                return [
                    {"status": r1.status_code, "ok": r1.status_code == 200},
                    {"status": r2.status_code, "ok": r2.status_code == 200},
                ]

        conc = asyncio.run(_concurrent())

        # C. Client cancellation mid-stream + immediate recovery check
        aborted_after = 0
        with httpx.stream(
            "POST",
            f"{base}/v1/chat/completions",
            json={
                "model": "qwen2.5-1.5b-qnn",
                "messages": [{"role": "user", "content": FIXED_PROMPT}],
                "max_tokens": 64,
                "stream": True,
            },
            timeout=60.0,
        ) as resp:
            for line in resp.iter_lines():
                if line.startswith("data: ") and '"content"' in line:
                    aborted_after += 1
                    if aborted_after >= 3:
                        break
        recovery_resp = httpx.post(
            f"{base}/v1/chat/completions",
            json={
                "model": "qwen2.5-1.5b-qnn",
                "messages": [{"role": "user", "content": "Reply OK."}],
                "max_tokens": 12,
            },
            timeout=60.0,
        )

        # D. End-to-end Gateway text-index recall check (archive -> query -> 3/3 verify)
        for i, (_, summary, _) in enumerate(NEEDLES):
            httpx.post(
                f"{base}/nadia/archive",
                json={
                    "page_id": f"gw-sec-{i+1}",
                    "session_id": "gw-verify",
                    "turn_range": f"{i*10+1}-{i*10+10}",
                    "image_path": f"gw-sec-{i+1}.png",
                    "tags": ["build", "verification", "telemetry", "port", "thermal", "latency"],
                    "summary": summary,
                },
                timeout=10.0,
            )
        rec_resp = httpx.post(
            f"{base}/v1/chat/completions",
            json={
                "model": "qwen2.5-1.5b-qnn",
                "messages": [{"role": "user", "content": RECALL_QUESTION}],
                "max_tokens": 96,
                "optical_recall": True,
            },
            timeout=60.0,
        ).json()
        rec_txt = rec_resp["choices"][0]["message"]["content"]
        rec_score = score_recall(rec_txt)

        out = {
            "sse": {
                "chunks": chunks,
                "client_ttft_ms": ttft_ms,
                "saw_done": saw_done,
                "timings": done_metrics,
            },
            "concurrency_2_requests": conc,
            "cancel_and_recovery": {
                "aborted_after_chunks": aborted_after,
                "recovery_status": recovery_resp.status_code,
                "recovery_ok": recovery_resp.status_code == 200,
            },
            "gateway_text_index_recall": {
                "recalled_pages_count": len(rec_resp.get("nadia_recalled_pages", [])),
                "recall": rec_score,
                "timings": rec_resp.get("nadia_timings"),
                "answer": rec_txt[:300],
            },
        }
        print(
            f"[gateway] sse_done={saw_done} chunks={chunks} | conc={[c['ok'] for c in conc]} "
            f"| cancel_recovery={out['cancel_and_recovery']['recovery_ok']} "
            f"| recall={rec_score['score']}/3"
        )
        return out
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def main() -> None:
    vm = psutil.virtual_memory()
    doc_text = build_haystack(repeats_per_section=10)
    print("Computing SHA-256 hashes for 1B and 8B models ...")
    sha_1b = sha256_file(MODEL_1B)
    sha_8b = sha256_file(MODEL_8B)

    results_1b = [
        bench_llama_5run(
            "1B_cpu_t8_q8_np1",
            CPU_BIN,
            MODEL_1B,
            ["-t", "8", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-np", "1"],
            port=18301,
            max_tokens=128,
        ),
        bench_llama_5run(
            "1B_opencl_adreno_ngl99",
            OCL_BIN,
            MODEL_1B,
            [
                "-ngl", "99", "-t", "4", "-c", "4096", "-fa", "on",
                "-ctk", "q8_0", "-ctv", "q8_0", "-np", "1",
            ],
            port=18302,
            max_tokens=128,
        ),
    ]

    results_8b = [
        bench_llama_5run(
            "8B_raw_nothink",
            CPU_BIN,
            MODEL_8B,
            [
                "-t", "8", "-c", "4096", "-fa", "off", "-ctk", "f16", "-ctv", "f16",
                "-np", "4", "--reasoning-budget", "0",
            ],
            port=18303,
            max_tokens=64,
            run_recall=True,
            doc_text=doc_text,
        ),
        bench_llama_5run(
            "8B_nadia_norepack_nothink",
            CPU_BIN,
            MODEL_8B,
            [
                "-t", "6", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
                "-np", "1", "--no-repack", "--reasoning-budget", "0",
            ],
            port=18304,
            max_tokens=64,
            run_recall=True,
            doc_text=doc_text,
        ),
    ]

    gateway = test_live_gateway_reliability()

    record = {
        "schema_version": "1.0",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": git_commit(),
        "device": {
            "os": platform.platform(),
            "machine": platform.machine(),
            "ram_total_bytes": vm.total,
            "ram_total_gib": bytes_to_gib(vm.total),
            "ram_available_start_gib": bytes_to_gib(vm.available),
            "power_scheme": get_power_scheme(),
            "temperature_c": None,
        },
        "models": {
            "llama_3_2_1b_q4": {"path": str(MODEL_1B), "sha256": sha_1b},
            "qwen3_8b_q4": {"path": str(MODEL_8B), "sha256": sha_8b},
        },
        "benchmarks_1b_5run": results_1b,
        "benchmarks_8b_fair_5run": results_8b,
        "gateway_reliability_qnn_1_5b": gateway,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"SAVED: {OUT_JSON}")


if __name__ == "__main__":
    main()
