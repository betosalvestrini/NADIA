"""Phase 1 & 2 final hardware benchmark suite (schema v1.0).

Output saved to:
  docs/benchmarks/results/snapdragon_x_plus_phase1_2_final.json

Covers:
  1. Phase 1 Tier A ternary: BitNet b1.58 2B4T (TQ2_0) 5-run fresh + code
  2. Phase 2 asymmetric sink-protected NKV2 (kvtc-slot) + randomized SVD on real 432 MiB f16 slot
  3. Phase 2 Qwen3-8B speculation sweep: none, draft-eagle3, ngram-mod, ngram-map-k, ngram-map-k4v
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
from huggingface_hub import hf_hub_download
from nadia_memory import KvSessionStore

REPO_ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
CPU_BIN = HOME / "bin" / "ik_llama" / "llama-server.exe"
MODEL_3B = HOME / "models" / "llama-3.2-3b-q4" / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
MODEL_8B = HOME / "models" / "qwen3-8b-q4" / "Qwen3-8B-Q4_K_M.gguf"

BITNET_DIR = HOME / "models" / "bitnet-b1.58-2b4t-tq2"
BITNET_REPO = "Synapticode/bitnet-b1.58-2B-4T-tq2_0-gguf"
BITNET_FILE = "bitnet-2b4t-tq2_0.gguf"
MODEL_BITNET = BITNET_DIR / BITNET_FILE

EAGLE_DIR = HOME / "models" / "qwen3-8b-eagle3"
EAGLE_REPO = "williamliao/Qwen3-8B-EAGLE3-Speculator-GGUF"
EAGLE_FILE = "Qwen3-8B-speculator.eagle3-F16.gguf"
MODEL_EAGLE = EAGLE_DIR / EAGLE_FILE

OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase1_2_final.json"

FIXED_PROMPT = (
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


def build_haystack(repeats_per_section: int = 10) -> str:
    filler = HAYSTACK_FILLER * repeats_per_section
    s1 = f"Section 1 (Build Metadata): {filler} {NEEDLES[0][1]} {filler}"
    s2 = f"Section 2 (Telemetry Config): {filler} {NEEDLES[1][1]} {filler}"
    s3 = f"Section 3 (Thermal Soak): {filler} {NEEDLES[2][1]} {filler}"
    return f"{s1}\n\n{s2}\n\n{s3}"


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


def bench_5run(
    name: str,
    model: Path,
    args: list[str],
    prompt: str,
    port: int,
    max_tokens: int = 128,
) -> dict[str, Any]:
    cmd = [str(CPU_BIN), "-m", str(model), "--host", "127.0.0.1", "--port", str(port), *args]
    t_load0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    runs: list[dict[str, Any]] = []
    errors: list[str] = []
    sample_text = ""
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

        for idx in range(6):  # 1 warm-up + 5 measured
            is_warmup = idx == 0
            p_text = f"[run:{name}-{idx}]\n{prompt}"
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
            "sample_text": sample_text,
            "runs": runs,
            "errors": errors,
        }
        print(
            f"[bench] {name}: load={load_ms}ms rss={out['rss_peak_gib']}GiB "
            f"pp={out['pp_tok_s']['median']} tg={out['tg_tok_s']['median']} "
            f"({out['tg_tok_s']['min']}-{out['tg_tok_s']['max']})"
        )
        return out
    finally:
        kill_proc_tree(proc.pid)


def bench_asymmetric_kvtc_f16() -> dict[str, Any]:
    doc_text = build_haystack(repeats_per_section=10)
    with tempfile.TemporaryDirectory() as td:
        slot_dir = Path(td) / "slots"
        store = KvSessionStore(Path(td) / "stores")
        slot_dir.mkdir()
        base_args = [
            "-m",
            str(MODEL_3B),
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
            "--slots",
            "--slot-save-path",
            str(slot_dir),
            "--host",
            "127.0.0.1",
        ]
        p1 = subprocess.Popen(
            [str(CPU_BIN), *base_args, "--port", "18701"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            if not wait_http("http://127.0.0.1:18701/health", timeout_s=90.0):
                return {"status": "TIMEOUT_SERVER1"}
            t0 = time.perf_counter()
            r_cold = httpx.post(
                "http://127.0.0.1:18701/v1/chat/completions",
                json={
                    "model": "local",
                    "messages": [{"role": "user", "content": doc_text}],
                    "max_tokens": 8,
                    "temperature": 0.0,
                    "cache_prompt": True,
                },
                timeout=180.0,
            )
            cold_wall_ms = round((time.perf_counter() - t0) * 1000, 1)
            cold_reply = r_cold.json()["choices"][0]["message"]["content"]
            r_save = httpx.post(
                "http://127.0.0.1:18701/slots/0?action=save",
                json={"filename": "haystack_f16.bin"},
                timeout=60.0,
            )
            if r_save.status_code != 200:
                return {"status": "ERROR_SAVE", "detail": r_save.text[:250]}
            raw_slot = slot_dir / "haystack_f16.bin"
            raw_mib = round(raw_slot.stat().st_size / (1024**2), 2)
        finally:
            kill_proc_tree(p1.pid)

        configs = [
            ("asym_k0.50b8_v0.25b4", 0.50, 8, 0.25, 4),
            ("asym_k0.35b8_v0.20b4", 0.35, 8, 0.20, 4),
            ("asym_k0.50b4_v0.25b4", 0.50, 4, 0.25, 4),
            ("asym_k0.25b8_v0.125b4", 0.25, 8, 0.125, 4),
        ]
        results: list[dict[str, Any]] = []
        for idx, (sid, kr, kb, vr, vb) in enumerate(configs):
            try:
                stats = store.save_kvtc_slot_file(
                    sid,
                    raw_slot,
                    k_rank_ratio=kr,
                    k_bits=kb,
                    v_rank_ratio=vr,
                    v_bits=vb,
                    sink_tokens=8,
                    recent_tokens=64,
                    use_randomized_svd=True,
                    level=1,
                )
            except Exception as exc:
                results.append({"session_id": sid, "status": "COMPRESS_FAIL", "error": str(exc)})
                continue

            port = 18710 + idx
            p2 = subprocess.Popen(
                [str(CPU_BIN), *base_args, "--port", str(port)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                if not wait_http(f"http://127.0.0.1:{port}/health", timeout_s=90.0):
                    results.append({"session_id": sid, "status": "TIMEOUT_SERVER2"})
                    continue
                recon_file, dec_ms = store.restore_slot_file(sid, slot_dir / f"{sid}.bin")
                t_rest = time.perf_counter()
                r_rest = httpx.post(
                    f"http://127.0.0.1:{port}/slots/0?action=restore",
                    json={"filename": f"{sid}.bin"},
                    timeout=60.0,
                )
                restore_api_ms = round((time.perf_counter() - t_rest) * 1000, 1)
                recon_file.unlink(missing_ok=True)
                if r_rest.status_code != 200:
                    results.append(
                        {"session_id": sid, "status": "RESTORE_FAIL", "detail": r_rest.text[:250]}
                    )
                    continue

                t_q = time.perf_counter()
                r_warm = httpx.post(
                    f"http://127.0.0.1:{port}/v1/chat/completions",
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
                )
                warm_wall_ms = round((time.perf_counter() - t_q) * 1000, 1)
                ans = r_warm.json()["choices"][0]["message"]["content"]
                hits = {name: (tok.lower() in ans.lower()) for name, _, tok in NEEDLES}
                nkv_mib = round(stats.compressed_bytes / (1024**2), 2)
                entry = {
                    "session_id": sid,
                    "method": stats.method,
                    "status": "PASS",
                    "raw_slot_mib": raw_mib,
                    "nkv_mib": nkv_mib,
                    "compression_ratio": stats.compression_ratio,
                    "compress_ms": stats.compress_ms,
                    "decompress_ms": dec_ms,
                    "restore_api_ms": restore_api_ms,
                    "cold_prefill_wall_ms": cold_wall_ms,
                    "warm_restored_wall_ms": warm_wall_ms,
                    "speedup_ratio": round(cold_wall_ms / max(warm_wall_ms, 1.0), 2),
                    "recall_score": sum(hits.values()),
                    "recall_hits": hits,
                    "answer": ans[:260],
                }
                print(
                    f"[asym-kvtc] {sid}: {raw_mib}->{nkv_mib}MiB ({stats.compression_ratio}x) "
                    f"comp={stats.compress_ms}ms dec={dec_ms}ms recall={entry['recall_score']}/3"
                )
                results.append(entry)
            finally:
                kill_proc_tree(p2.pid)

        return {
            "raw_f16_slot_mib": raw_mib,
            "cold_prefill_wall_ms": cold_wall_ms,
            "results": results,
        }


def main() -> None:
    vm = psutil.virtual_memory()
    print("=== Step 1: Download BitNet b1.58 2B4T TQ2_0 & Qwen3-8B EAGLE-3 ===")
    ensure_download(BITNET_REPO, BITNET_FILE, BITNET_DIR, 900_000_000)
    ensure_download(EAGLE_REPO, EAGLE_FILE, EAGLE_DIR, 1_500_000_000)

    print("=== Step 2: Phase 1 Tier A Ternary (BitNet b1.58 2B4T TQ2_0) ===")
    bn_args = ["-t", "6", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-np", "1"]
    bitnet_results = [
        bench_5run("bitnet_2b4t_tq2_fresh", MODEL_BITNET, bn_args, FIXED_PROMPT, 18721, 128),
        bench_5run("bitnet_2b4t_tq2_code", MODEL_BITNET, bn_args, CONTEXT_CODE, 18722, 128),
    ]

    print("=== Step 3: Phase 2 Fast Asymmetric Sink-Protected NKV2 (kvtc-slot) ===")
    asym_kvtc = bench_asymmetric_kvtc_f16()

    print("=== Step 4: Phase 2 Qwen3-8B Speculation Sweep (EAGLE-3 & ngram-map) ===")
    base_8b = [
        "-t", "6", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
        "-np", "1", "--no-repack", "--reasoning-budget", "0",
    ]
    eagle_8b = [
        *base_8b,
        "--spec-type", "draft-eagle3",
        "--spec-draft-model", str(MODEL_EAGLE),
        "--spec-draft-n-max", "4",
        "--spec-draft-p-min", "0.5",
        "--spec-draft-ngl", "0",
    ]
    q8b_specs = [
        ("8B_none", base_8b, 18731),
        ("8B_eagle3", eagle_8b, 18732),
        ("8B_ngram_mod", [*base_8b, "--spec-type", "ngram-mod"], 18733),
        ("8B_ngram_map_k", [*base_8b, "--spec-type", "ngram-map-k"], 18734),
    ]
    q8b_results = []
    for name, args, port in q8b_specs:
        q8b_results.append(bench_5run(f"{name}_fresh", MODEL_8B, args, FIXED_PROMPT, port, 64))
        q8b_results.append(bench_5run(f"{name}_code", MODEL_8B, args, CONTEXT_CODE, port + 10, 64))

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
            "bitnet_2b4t_tq2": sha256_file(MODEL_BITNET),
            "qwen3_8b_q4": sha256_file(MODEL_8B),
            "qwen3_8b_eagle3_f16": sha256_file(MODEL_EAGLE),
            "llama_3_2_3b_q4": sha256_file(MODEL_3B),
        },
        "bitnet_2b4t_tq2_5run": bitnet_results,
        "asymmetric_sink_kvtc_f16": asym_kvtc,
        "qwen3_8b_speculation_sweep": q8b_results,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"SAVED: {OUT_JSON}")


if __name__ == "__main__":
    main()
