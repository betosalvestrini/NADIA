"""Phase 2 controlled 5-run benchmark suite: speculation, lossless KV slot store & KVTC codec.

Schema v1.0 output saved to:
  docs/benchmarks/results/snapdragon_x_plus_phase2.json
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
from nadia_memory import KvSessionStore, compress_kv_tensor

REPO_ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
CPU_BIN = HOME / "bin" / "ik_llama" / "llama-server.exe"
MODEL_3B = HOME / "models" / "llama-3.2-3b-q4" / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
MODEL_1B = HOME / "models" / "llama-3.2-1b-q4" / "Llama-3.2-1B-Instruct-Q4_K_M.gguf"
MODEL_8B = HOME / "models" / "qwen3-8b-q4" / "Qwen3-8B-Q4_K_M.gguf"
OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase2.json"

PROMPT_FRESH = (
    "Explain why memory bandwidth limits autoregressive token generation on local CPUs, "
    "and list three practical mitigations for 4 to 16 GB RAM laptops."
)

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


def bench_spec_case(
    name: str,
    model: Path,
    args: list[str],
    prompt: str,
    port: int,
    max_tokens: int = 128,
) -> dict[str, Any]:
    cmd = [str(CPU_BIN), "-m", str(model), "--host", "127.0.0.1", "--port", str(port), *args]
    t_load0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        if not wait_http(f"http://127.0.0.1:{port}/health", timeout_s=90.0):
            return {"case": name, "status": "TIMEOUT", "command": " ".join(cmd)}
        load_ms = round((time.perf_counter() - t_load0) * 1000, 1)
        rss_peak_b = proc_rss_bytes(proc.pid)

        for idx in range(6):  # 1 warm-up + 5 measured
            is_warmup = idx == 0
            p_text = f"[run:{name}-{idx}]\n{prompt}"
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
                    timeout=120.0,
                ) as resp:
                    if resp.status_code != 200:
                        errors.append(f"iter {idx}: HTTP {resp.status_code} {resp.read()[:120]!r}")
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
                            "iter": idx,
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
            "case": name,
            "command": " ".join(cmd),
            "status": "PASS" if len(runs) == 5 else "PARTIAL",
            "load_ms": load_ms,
            "rss_peak_gib": bytes_to_gib(rss_peak_b),
            "ttft_ms": summarize([r["ttft_ms"] for r in runs if r["ttft_ms"] is not None]),
            "pp_tok_s": summarize([r["pp_tok_s"] for r in runs]),
            "tg_tok_s": summarize([r["tg_tok_s"] for r in runs]),
            "runs": runs,
            "errors": errors,
        }
        print(
            f"[spec] {name}: load={load_ms}ms rss={out['rss_peak_gib']}GiB "
            f"tg={out['tg_tok_s']['median']} ({out['tg_tok_s']['min']}-{out['tg_tok_s']['max']})"
        )
        return out
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def bench_kv_slot_persistence() -> dict[str, Any]:
    doc_text = build_haystack(repeats_per_section=10)
    with tempfile.TemporaryDirectory() as td:
        slot_dir = Path(td) / "slots"
        store_s1 = KvSessionStore(Path(td) / "store_s1")
        store_s2 = KvSessionStore(Path(td) / "store_s2")
        slot_dir.mkdir()
        base_args = [
            "-m", str(MODEL_3B),
            "-t", "6", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
            "-np", "1", "--no-repack", "--slots", "--slot-save-path", str(slot_dir),
            "--host", "127.0.0.1",
        ]

        # Server 1: cold 4K prefill + save slot 0
        p1 = subprocess.Popen(
            [str(CPU_BIN), *base_args, "--port", "18410"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            if not wait_http("http://127.0.0.1:18410/health", timeout_s=90.0):
                return {"error": "server1_start_timeout"}
            t0 = time.perf_counter()
            r_cold = httpx.post(
                "http://127.0.0.1:18410/v1/chat/completions",
                json={
                    "model": "local",
                    "messages": [{"role": "user", "content": doc_text}],
                    "max_tokens": 8,
                    "temperature": 0.0,
                    "cache_prompt": True,
                },
                timeout=180.0,
            ).json()
            cold_wall_ms = round((time.perf_counter() - t0) * 1000, 1)
            cold_pp = round(float(r_cold.get("timings", {}).get("prompt_per_second", 0.0)), 2)

            r_save = httpx.post(
                "http://127.0.0.1:18410/slots/0?action=save",
                json={"filename": "haystack.bin"},
                timeout=60.0,
            )
            if r_save.status_code != 200:
                return {"error": f"slot_save_failed: {r_save.status_code} {r_save.text[:200]}"}
            raw_slot = slot_dir / "haystack.bin"
            s1_stats = store_s1.save_slot_file("haystack", raw_slot, shuffle_stride=1)
            s2_stats = store_s2.save_slot_file(
                "haystack", raw_slot, shuffle_stride=2, remove_raw=True
            )
        finally:
            p1.terminate()
            try:
                p1.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p1.kill()

        # Server 2: brand new cold process -> decompress & restore slot 0 -> query needles
        p2 = subprocess.Popen(
            [str(CPU_BIN), *base_args, "--port", "18411"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            if not wait_http("http://127.0.0.1:18411/health", timeout_s=90.0):
                return {"error": "server2_start_timeout"}
            restored_file, dec_ms = store_s2.restore_slot_file(
                "haystack", slot_dir / "haystack.bin"
            )
            t_rest = time.perf_counter()
            r_rest = httpx.post(
                "http://127.0.0.1:18411/slots/0?action=restore",
                json={"filename": "haystack.bin"},
                timeout=60.0,
            )
            restore_api_ms = round((time.perf_counter() - t_rest) * 1000, 1)
            restored_file.unlink(missing_ok=True)
            if r_rest.status_code != 200:
                return {"error": f"slot_restore_failed: {r_rest.status_code} {r_rest.text[:200]}"}

            t_q = time.perf_counter()
            cold_reply = r_cold["choices"][0]["message"]["content"]
            r_warm = httpx.post(
                "http://127.0.0.1:18411/v1/chat/completions",
                json={
                    "model": "local",
                    "messages": [
                        {"role": "user", "content": doc_text},
                        {"role": "assistant", "content": cold_reply},
                        {"role": "user", "content": RECALL_QUESTION},
                    ],
                    "max_tokens": 96,
                    "temperature": 0.0,
                    "cache_prompt": True,
                },
                timeout=120.0,
            ).json()
            warm_wall_ms = round((time.perf_counter() - t_q) * 1000, 1)
            ans = r_warm["choices"][0]["message"]["content"]
            hits = {name: (tok.lower() in ans.lower()) for name, _, tok in NEEDLES}
            out = {
                "cold_prefill_wall_ms": cold_wall_ms,
                "cold_pp_tok_s": cold_pp,
                "raw_slot_bytes": s2_stats.raw_bytes,
                "raw_slot_mib": round(s2_stats.raw_bytes / (1024**2), 2),
                "zlib_stride1": s1_stats.model_dump(mode="json"),
                "zlib_shuffled_stride2": s2_stats.model_dump(mode="json"),
                "decompress_ms": dec_ms,
                "restore_api_ms": restore_api_ms,
                "warm_restored_wall_ms": warm_wall_ms,
                "speedup_ratio": round(cold_wall_ms / max(warm_wall_ms, 1.0), 2),
                "recall_score": sum(hits.values()),
                "recall_hits": hits,
                "answer": ans[:300],
            }
            print(
                f"[kv-slot] raw={out['raw_slot_mib']}MiB | "
                f"s1={s1_stats.compression_ratio}x s2={s2_stats.compression_ratio}x | "
                f"cold={cold_wall_ms}ms vs restored={warm_wall_ms}ms ({out['speedup_ratio']}x) | "
                f"recall={out['recall_score']}/3"
            )
            return out
        finally:
            p2.terminate()
            try:
                p2.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p2.kill()


def bench_kvtc_synthetic_tensor() -> list[dict[str, Any]]:
    rng = np.random.default_rng(2026)
    # Realistic low-rank float32 attention KV matrix (2048 tokens x 128 head dim, rank 12)
    latent = rng.normal(0, 1, size=(2048, 12)).astype(np.float32)
    proj = rng.normal(0, 1, size=(12, 128)).astype(np.float32)
    kv = latent @ proj
    out = []
    for rank_ratio, bits in [(0.25, 8), (0.25, 4), (0.125, 4)]:
        _, stats = compress_kv_tensor(kv, rank_ratio=rank_ratio, bits=bits)
        print(
            f"[kvtc-synth] rank={rank_ratio} bits={bits}: "
            f"ratio={stats['compression_ratio']}x cos={stats['cosine_similarity']}"
        )
        out.append({"rank_ratio": rank_ratio, "bits": bits, **stats})
    return out


def main() -> None:
    vm = psutil.virtual_memory()
    base_3b = [
        "-t", "6", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
        "-np", "1", "--no-repack",
    ]
    draft_3b_1b = [
        *base_3b,
        "--spec-type", "draft-simple",
        "--spec-draft-model", str(MODEL_1B),
        "--spec-draft-n-max", "8",
        "--spec-draft-n-min", "1",
        "--spec-draft-p-min", "0.5",
        "--spec-draft-type-k", "q8_0",
        "--spec-draft-type-v", "q8_0",
        "--spec-draft-ngl", "0",
    ]
    ngram_3b = [*base_3b, "--spec-type", "ngram-cache"]
    base_8b = [
        "-t", "6", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
        "-np", "1", "--no-repack", "--reasoning-budget", "0",
    ]
    ngram_8b = [*base_8b, "--spec-type", "ngram-cache"]

    spec_results = [
        bench_spec_case("3B_fresh_baseline", MODEL_3B, base_3b, PROMPT_FRESH, 18401, 128),
        bench_spec_case("3B_fresh_draft_1B", MODEL_3B, draft_3b_1b, PROMPT_FRESH, 18402, 128),
        bench_spec_case("3B_fresh_ngram", MODEL_3B, ngram_3b, PROMPT_FRESH, 18403, 128),
        bench_spec_case("3B_code_baseline", MODEL_3B, base_3b, CONTEXT_CODE, 18404, 128),
        bench_spec_case("3B_code_draft_1B", MODEL_3B, draft_3b_1b, CONTEXT_CODE, 18405, 128),
        bench_spec_case("3B_code_ngram", MODEL_3B, ngram_3b, CONTEXT_CODE, 18406, 128),
        bench_spec_case("8B_code_baseline", MODEL_8B, base_8b, CONTEXT_CODE, 18407, 64),
        bench_spec_case("8B_code_ngram", MODEL_8B, ngram_8b, CONTEXT_CODE, 18408, 64),
    ]

    kv_slot_result = bench_kv_slot_persistence()
    kvtc_result = bench_kvtc_synthetic_tensor()

    record = {
        "schema_version": "1.0",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "device": {
            "os": platform.platform(),
            "machine": platform.machine(),
            "ram_total_gib": bytes_to_gib(vm.total),
            "ram_available_start_gib": bytes_to_gib(vm.available),
            "temperature_c": None,
        },
        "models": {
            "llama_3_2_3b_q4": sha256_file(MODEL_3B),
            "llama_3_2_1b_q4": sha256_file(MODEL_1B),
            "qwen3_8b_q4": sha256_file(MODEL_8B),
        },
        "speculative_5run": spec_results,
        "kv_slot_lossless_persistence": kv_slot_result,
        "kvtc_synthetic_tensor_eval": kvtc_result,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"SAVED: {OUT_JSON}")


if __name__ == "__main__":
    main()
