"""Phase 2 closure benchmark suite: native draft-mtp (Qwen3.5-2B-MTP) & real NKV2 kvtc-slot.

Output saved to:
  docs/benchmarks/results/snapdragon_x_plus_phase2_closure.json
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
NADIA_EXE = REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
CPU_BIN = HOME / "bin" / "ik_llama" / "llama-server.exe"
MODEL_3B = HOME / "models" / "llama-3.2-3b-q4" / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
MTP_DIR = HOME / "models" / "qwen3.5-2b-mtp-q4"
MTP_FILENAME = "Qwen3.5-2B-Q4_K_M.gguf"
MTP_REPO = "unsloth/Qwen3.5-2B-MTP-GGUF"
MODEL_MTP = MTP_DIR / MTP_FILENAME
OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase2_closure.json"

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


def ensure_mtp_model() -> Path:
    if MODEL_MTP.is_file() and MODEL_MTP.stat().st_size > 1_000_000_000:
        print(f"[download] Qwen3.5-2B-MTP already present: {MODEL_MTP}")
        return MODEL_MTP
    MTP_DIR.mkdir(parents=True, exist_ok=True)
    print(f"[download] Fetching {MTP_REPO} :: {MTP_FILENAME} (~1.24 GiB) ...")
    path = hf_hub_download(
        repo_id=MTP_REPO,
        filename=MTP_FILENAME,
        local_dir=str(MTP_DIR),
    )
    print(f"[download] Saved: {path}")
    return Path(path)


def bench_mtp_case(
    name: str,
    workload: str,
    args: list[str],
    prompt: str,
    port: int,
    max_tokens: int = 128,
) -> dict[str, Any]:
    cmd = [str(CPU_BIN), "-m", str(MODEL_MTP), "--host", "127.0.0.1", "--port", str(port), *args]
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
                "case": f"{name}_{workload}",
                "status": "TIMEOUT_OR_START_FAIL",
                "command": " ".join(cmd),
                "stderr_tail": stderr_tail,
            }
        load_ms = round((time.perf_counter() - t_load0) * 1000, 1)
        rss_peak_b = proc_rss_bytes(proc.pid)

        for idx in range(6):  # 1 warm-up + 5 measured
            is_warmup = idx == 0
            p_text = f"[run:{name}-{workload}-{idx}]\n{prompt}"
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
            "case": f"{name}_{workload}",
            "workload": workload,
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
            f"[mtp] {out['case']}: load={load_ms}ms rss={out['rss_peak_gib']}GiB "
            f"tg={out['tg_tok_s']['median']} ({out['tg_tok_s']['min']}-{out['tg_tok_s']['max']})"
        )
        return out
    finally:
        kill_proc_tree(proc.pid)


def bench_real_f16_kvtc_slots() -> dict[str, Any]:
    doc_text = build_haystack(repeats_per_section=10)
    with tempfile.TemporaryDirectory() as td:
        slot_dir = Path(td) / "slots"
        store_dir = Path(td) / "stores"
        slot_dir.mkdir()
        store = KvSessionStore(store_dir)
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
            [str(CPU_BIN), *base_args, "--port", "18601"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            if not wait_http("http://127.0.0.1:18601/health", timeout_s=90.0):
                return {"status": "TIMEOUT_SERVER1"}
            t0 = time.perf_counter()
            r_cold = httpx.post(
                "http://127.0.0.1:18601/v1/chat/completions",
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
            cold_json = r_cold.json()
            cold_reply = cold_json["choices"][0]["message"]["content"]
            r_save = httpx.post(
                "http://127.0.0.1:18601/slots/0?action=save",
                json={"filename": "haystack_f16.bin"},
                timeout=60.0,
            )
            if r_save.status_code != 200:
                return {"status": "ERROR_SAVE", "detail": r_save.text[:250]}
            raw_slot = slot_dir / "haystack_f16.bin"
            raw_mib = round(raw_slot.stat().st_size / (1024**2), 2)
        finally:
            kill_proc_tree(p1.pid)

        # Fast NKV1 lossless timings (stride=1 L1 vs vectorized stride=2 L1)
        s1 = store.save_slot_file("lossless_s1", raw_slot, shuffle_stride=1, level=1)
        s2 = store.save_slot_file("lossless_s2", raw_slot, shuffle_stride=2, level=1)
        print(
            f"[nkv1-f16] raw={raw_mib}MiB | s1={s1.compression_ratio}x ({s1.compress_ms}ms) | "
            f"s2={s2.compression_ratio}x ({s2.compress_ms}ms)"
        )

        # Real NKV2 (kvtc-slot) sweep + real llama-server cold-restart 3-needle recall
        kvtc_configs = [(0.50, 8), (0.25, 8), (0.25, 4), (0.125, 4)]
        kvtc_results: list[dict[str, Any]] = []
        for idx, (rank_ratio, bits) in enumerate(kvtc_configs):
            sid = f"kvtc_r{rank_ratio}_b{bits}"
            try:
                stats = store.save_kvtc_slot_file(
                    sid, raw_slot, rank_ratio=rank_ratio, bits=bits, level=1
                )
            except Exception as exc:
                kvtc_results.append(
                    {"session_id": sid, "status": "COMPRESS_FAIL", "error": str(exc)}
                )
                continue

            port = 18610 + idx
            p2 = subprocess.Popen(
                [str(CPU_BIN), *base_args, "--port", str(port)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                if not wait_http(f"http://127.0.0.1:{port}/health", timeout_s=90.0):
                    kvtc_results.append({"session_id": sid, "status": "TIMEOUT_SERVER2"})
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
                    kvtc_results.append(
                        {
                            "session_id": sid,
                            "status": "RESTORE_FAIL",
                            "detail": r_rest.text[:250],
                        }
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
                    "status": "PASS",
                    "rank_ratio": rank_ratio,
                    "bits": bits,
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
                    "answer": ans[:250],
                }
                print(
                    f"[kvtc-real] {sid}: {raw_mib}->{nkv_mib}MiB ({stats.compression_ratio}x) "
                    f"comp={stats.compress_ms}ms dec={dec_ms}ms warm={warm_wall_ms}ms "
                    f"({entry['speedup_ratio']}x) recall={entry['recall_score']}/3"
                )
                kvtc_results.append(entry)
            finally:
                kill_proc_tree(p2.pid)

        return {
            "raw_f16_slot_mib": raw_mib,
            "cold_prefill_wall_ms": cold_wall_ms,
            "nkv1_lossless_s1_l1": s1.model_dump(mode="json"),
            "nkv1_lossless_s2_vec_l1": s2.model_dump(mode="json"),
            "nkv2_kvtc_real_slots": kvtc_results,
        }


def bench_gateway_kvtc(rank_ratio: float, bits: int) -> dict[str, Any]:
    session_id = "p2-kvtc"
    gw_base = "http://127.0.0.1:18087"
    doc_text = build_haystack(repeats_per_section=10)
    cmd = [
        str(NADIA_EXE),
        "serve",
        "llama-3.2-3b-q4",
        "--kv-quant",
        "f16",
        "--repack",
        "off",
        "--host",
        "127.0.0.1",
        "--port",
        "18087",
        "--backend-port",
        "18187",
    ]
    store = KvSessionStore(HOME / "kv_sessions")
    raw_bin = HOME / "kv_slots" / f"{session_id}.bin"
    p1: subprocess.Popen[bytes] | None = None
    p2: subprocess.Popen[bytes] | None = None
    try:
        store.delete_session(session_id)
        raw_bin.unlink(missing_ok=True)
        p1 = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_http(f"{gw_base}/health", timeout_s=120.0):
            return {"status": "TIMEOUT_SERVER1"}
        t0 = time.perf_counter()
        r_cold = httpx.post(
            f"{gw_base}/v1/chat/completions",
            json={
                "model": "llama-3.2-3b-q4",
                "messages": [{"role": "user", "content": doc_text}],
                "max_tokens": 8,
                "temperature": 0.0,
                "cache_prompt": True,
            },
            timeout=180.0,
        )
        cold_wall_ms = round((time.perf_counter() - t0) * 1000, 1)
        cold_reply = r_cold.json()["choices"][0]["message"]["content"]

        t_save = time.perf_counter()
        r_save = httpx.post(
            f"{gw_base}/nadia/sessions/{session_id}/save",
            params={"codec": "kvtc", "rank_ratio": rank_ratio, "bits": bits, "level": 1},
            timeout=180.0,
        )
        save_wall_ms = round((time.perf_counter() - t_save) * 1000, 1)
        if r_save.status_code != 200:
            return {"status": "ERROR_SAVE", "detail": r_save.text[:250]}
        save_stats = r_save.json()["stats"]
        raw_removed = not raw_bin.exists()

        kill_proc_tree(p1.pid)
        p1 = None
        time.sleep(2.0)

        p2 = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_http(f"{gw_base}/health", timeout_s=120.0):
            return {"status": "TIMEOUT_SERVER2"}
        t_rest = time.perf_counter()
        r_rest = httpx.post(f"{gw_base}/nadia/sessions/{session_id}/restore", timeout=180.0)
        restore_wall_ms = round((time.perf_counter() - t_rest) * 1000, 1)
        if r_rest.status_code != 200:
            return {"status": "ERROR_RESTORE", "detail": r_rest.text[:250]}

        t_q = time.perf_counter()
        r_warm = httpx.post(
            f"{gw_base}/v1/chat/completions",
            json={
                "model": "llama-3.2-3b-q4",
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
        r_del = httpx.delete(f"{gw_base}/nadia/sessions/{session_id}", timeout=10.0)
        ok = sum(hits.values()) == 3 and raw_removed and r_del.status_code == 200
        out = {
            "status": "PASS" if ok else "PARTIAL",
            "command": " ".join(cmd),
            "rank_ratio": rank_ratio,
            "bits": bits,
            "raw_slot_mib": round(save_stats["raw_bytes"] / (1024**2), 2),
            "nkv_mib": round(save_stats["compressed_bytes"] / (1024**2), 2),
            "compression_ratio": save_stats["compression_ratio"],
            "save_api_wall_ms": save_wall_ms,
            "restore_api_wall_ms": restore_wall_ms,
            "cold_prefill_wall_ms": cold_wall_ms,
            "warm_restored_wall_ms": warm_wall_ms,
            "speedup_ratio": round(cold_wall_ms / max(warm_wall_ms, 1.0), 2),
            "recall_score": sum(hits.values()),
            "recall_hits": hits,
            "session_deleted": r_del.status_code == 200,
            "answer": ans[:250],
        }
        print(
            f"[gw-kvtc] {out['raw_slot_mib']}->{out['nkv_mib']}MiB ({out['compression_ratio']}x) "
            f"warm={warm_wall_ms}ms ({out['speedup_ratio']}x) recall={out['recall_score']}/3"
        )
        return out
    finally:
        if p1 is not None:
            kill_proc_tree(p1.pid)
        if p2 is not None:
            kill_proc_tree(p2.pid)
        raw_bin.unlink(missing_ok=True)
        store.delete_session(session_id)


def main() -> None:
    vm = psutil.virtual_memory()
    print("=== Step 1: Ensure Qwen3.5-2B-MTP GGUF ===")
    ensure_mtp_model()

    print("=== Step 2: Native draft-mtp 5-Run Sweep (Qwen3.5-2B-MTP) ===")
    base = [
        "-t", "6", "-c", "4096", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
        "-np", "1", "--no-repack", "--reasoning-budget", "0",
    ]
    mtp_cases = [
        ("2B_mtp_none", base, 18621),
        ("2B_mtp_n2", [*base, "--spec-type", "draft-mtp", "--spec-draft-n-max", "2"], 18622),
        ("2B_mtp_n4", [*base, "--spec-type", "draft-mtp", "--spec-draft-n-max", "4"], 18623),
        ("2B_mtp_ngram_mod", [*base, "--spec-type", "ngram-mod"], 18624),
    ]
    mtp_results = []
    for name, args, port in mtp_cases:
        mtp_results.append(bench_mtp_case(name, "fresh", args, FIXED_PROMPT, port))
        mtp_results.append(bench_mtp_case(name, "code", args, CONTEXT_CODE, port + 10))

    print("=== Step 3: Real f16 KV Slot NKV2 (kvtc-slot) & Fast NKV1 ===")
    kvtc_real = bench_real_f16_kvtc_slots()

    # Pick highest-compression KVTC config achieving 3/3 recall (fallback 0.50, 8)
    passing_3 = [
        r for r in kvtc_real.get("nkv2_kvtc_real_slots", [])
        if r.get("status") == "PASS" and r.get("recall_score") == 3
    ]
    if passing_3:
        best = max(passing_3, key=lambda r: r.get("compression_ratio", 0.0))
        best_r, best_b = float(best["rank_ratio"]), int(best["bits"])
    else:
        best_r, best_b = 0.50, 8

    print(f"=== Step 4: Live Gateway codec=kvtc E2E (r={best_r}, b={best_b}) ===")
    gw_kvtc = bench_gateway_kvtc(best_r, best_b)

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
            "qwen3_5_2b_mtp_q4": sha256_file(MODEL_MTP),
            "llama_3_2_3b_q4": sha256_file(MODEL_3B),
        },
        "native_mtp_qwen3_5_2b": mtp_results,
        "real_f16_kvtc_slots": kvtc_real,
        "gateway_e2e_kvtc": gw_kvtc,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"SAVED: {OUT_JSON}")


if __name__ == "__main__":
    main()
