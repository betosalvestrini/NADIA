"""Phase 2 end-to-end benchmark suite: live gateway KV sessions, n-gram sweep & q4_0 vs q8_0 KV.

Schema v1.0 output saved to:
  docs/benchmarks/results/snapdragon_x_plus_phase2_e2e.json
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
from nadia_memory import KvSessionStore

REPO_ROOT = Path(__file__).resolve().parent.parent
HOME = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
NADIA_EXE = REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
CPU_BIN = HOME / "bin" / "ik_llama" / "llama-server.exe"
MODEL_3B = HOME / "models" / "llama-3.2-3b-q4" / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase2_e2e.json"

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


def bench_gateway_e2e_kv_session(
    session_id: str = "p2-e2e",
    spec_type: str = "ngram-cache",
    kv_quant: str = "q8_0",
    gw_port: int = 18085,
    be_port: int = 18185,
) -> dict[str, Any]:
    """Live `nadia serve` Phase 2 save/list/restart/restore/recall/delete flow."""
    gw_base = f"http://127.0.0.1:{gw_port}"
    doc_text = build_haystack(repeats_per_section=10)
    cmd = [
        str(NADIA_EXE),
        "serve",
        "llama-3.2-3b-q4",
        "--spec-type",
        spec_type,
        "--kv-quant",
        kv_quant,
        "--repack",
        "off",
        "--host",
        "127.0.0.1",
        "--port",
        str(gw_port),
        "--backend-port",
        str(be_port),
    ]
    kv_store = KvSessionStore(HOME / "kv_sessions")
    raw_slot_path = HOME / "kv_slots" / f"{session_id}.bin"

    proc1: subprocess.Popen[bytes] | None = None
    proc2: subprocess.Popen[bytes] | None = None
    try:
        # Clean any leftover session before starting
        kv_store.delete_session(session_id)
        raw_slot_path.unlink(missing_ok=True)

        t_s1 = time.perf_counter()
        proc1 = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_http(f"{gw_base}/health", timeout_s=120.0):
            return {"status": "TIMEOUT_SERVER1", "command": " ".join(cmd)}
        server1_ready_ms = round((time.perf_counter() - t_s1) * 1000, 1)

        # Step 1: cold ~3,992-token prefill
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
        cold_prefill_wall_ms = round((time.perf_counter() - t0) * 1000, 1)
        if r_cold.status_code != 200:
            return {
                "status": "ERROR_COLD_PREFILL",
                "http_status": r_cold.status_code,
                "detail": r_cold.text[:300],
            }
        cold_json = r_cold.json()
        cold_reply = cold_json["choices"][0]["message"]["content"]
        cold_usage = cold_json.get("usage")
        cold_timings = cold_json.get("timings") or {}
        telemetry_cold = httpx.get(f"{gw_base}/nadia/telemetry", timeout=10.0).json()
        rss_s1_tree_gib = bytes_to_gib(proc_rss_bytes(proc1.pid))

        # Step 2: save KV slot via gateway
        t_save = time.perf_counter()
        r_save = httpx.post(f"{gw_base}/nadia/sessions/{session_id}/save", timeout=120.0)
        save_api_wall_ms = round((time.perf_counter() - t_save) * 1000, 1)
        if r_save.status_code != 200:
            return {
                "status": "ERROR_SESSION_SAVE",
                "http_status": r_save.status_code,
                "detail": r_save.text[:300],
            }
        save_payload = r_save.json()
        raw_bin_removed = not raw_slot_path.exists()

        # Step 3: verify GET /nadia/sessions lists session_id
        r_list = httpx.get(f"{gw_base}/nadia/sessions", timeout=10.0)
        list_payload = r_list.json() if r_list.status_code == 200 else {}
        listed_ids = [s.get("session_id") for s in list_payload.get("sessions", [])]
        session_listed = session_id in listed_ids

        # Step 4: stop server 1 cleanly & release ports
        kill_proc_tree(proc1.pid)
        proc1 = None
        time.sleep(2.0)

        # Step 5: cold restart server 2 on the exact same ports
        t_s2 = time.perf_counter()
        proc2 = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_http(f"{gw_base}/health", timeout_s=120.0):
            return {"status": "TIMEOUT_SERVER2", "command": " ".join(cmd)}
        server2_ready_ms = round((time.perf_counter() - t_s2) * 1000, 1)

        # Step 6: restore session via gateway
        t_rest = time.perf_counter()
        r_rest = httpx.post(f"{gw_base}/nadia/sessions/{session_id}/restore", timeout=120.0)
        restore_api_wall_ms = round((time.perf_counter() - t_rest) * 1000, 1)
        if r_rest.status_code != 200:
            return {
                "status": "ERROR_SESSION_RESTORE",
                "http_status": r_rest.status_code,
                "detail": r_rest.text[:300],
            }
        restore_payload = r_rest.json()

        # Step 7: warm 3-needle recall query after cold restart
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
        warm_restored_wall_ms = round((time.perf_counter() - t_q) * 1000, 1)
        if r_warm.status_code != 200:
            return {
                "status": "ERROR_WARM_RECALL",
                "http_status": r_warm.status_code,
                "detail": r_warm.text[:300],
            }
        warm_json = r_warm.json()
        warm_ans = warm_json["choices"][0]["message"]["content"]
        warm_timings = warm_json.get("timings") or {}
        telemetry_warm = httpx.get(f"{gw_base}/nadia/telemetry", timeout=10.0).json()
        rss_s2_tree_gib = bytes_to_gib(proc_rss_bytes(proc2.pid))

        hits = {name: (tok.lower() in warm_ans.lower()) for name, _, tok in NEEDLES}
        speedup = round(cold_prefill_wall_ms / max(warm_restored_wall_ms, 1.0), 2)
        stats = save_payload.get("stats") or {}

        # Step 8: verify DELETE /nadia/sessions/{session_id} cleans up cleanly
        r_del = httpx.delete(f"{gw_base}/nadia/sessions/{session_id}", timeout=10.0)
        r_after_del = httpx.get(f"{gw_base}/nadia/sessions", timeout=10.0)
        after_ids = [s.get("session_id") for s in r_after_del.json().get("sessions", [])]
        session_deleted = r_del.status_code == 200 and session_id not in after_ids

        passed = (
            sum(hits.values()) == 3
            and raw_bin_removed
            and session_listed
            and session_deleted
        )
        out = {
            "status": "PASS" if passed else "PARTIAL",
            "command": " ".join(cmd),
            "session_id": session_id,
            "spec_type": spec_type,
            "kv_quant": kv_quant,
            "session_deleted": session_deleted,
            "server1_ready_ms": server1_ready_ms,
            "server2_ready_ms": server2_ready_ms,
            "cold_prefill_wall_ms": cold_prefill_wall_ms,
            "cold_usage": cold_usage,
            "cold_pp_tok_s": round(float(cold_timings.get("prompt_per_second", 0.0)), 2)
            if cold_timings
            else None,
            "save_api_wall_ms": save_api_wall_ms,
            "save_stats": stats,
            "raw_slot_mib": round(stats.get("raw_bytes", 0) / (1024**2), 2),
            "nkv_mib": round(stats.get("compressed_bytes", 0) / (1024**2), 2),
            "raw_bin_removed": raw_bin_removed,
            "session_listed": session_listed,
            "listed_sessions_count": list_payload.get("count"),
            "restore_api_wall_ms": restore_api_wall_ms,
            "decompress_ms": restore_payload.get("decompress_ms"),
            "warm_restored_wall_ms": warm_restored_wall_ms,
            "warm_pp_tok_s": round(float(warm_timings.get("prompt_per_second", 0.0)), 2)
            if warm_timings
            else None,
            "warm_tg_tok_s": round(float(warm_timings.get("predicted_per_second", 0.0)), 2)
            if warm_timings
            else None,
            "speedup_ratio": speedup,
            "recall_score": sum(hits.values()),
            "recall_hits": hits,
            "answer": warm_ans[:300],
            "telemetry_cold": telemetry_cold,
            "telemetry_warm": telemetry_warm,
            "rss_s1_tree_gib": rss_s1_tree_gib,
            "rss_s2_tree_gib": rss_s2_tree_gib,
        }
        print(
            f"[gw-e2e] cold={cold_prefill_wall_ms}ms save={save_api_wall_ms}ms "
            f"ratio={stats.get('compression_ratio')}x raw_removed={raw_bin_removed} "
            f"listed={session_listed} restore={restore_api_wall_ms}ms "
            f"warm={warm_restored_wall_ms}ms ({speedup}x) recall={out['recall_score']}/3"
        )
        return out
    finally:
        if proc1 is not None:
            kill_proc_tree(proc1.pid)
        if proc2 is not None:
            kill_proc_tree(proc2.pid)
        raw_slot_path.unlink(missing_ok=True)
        kv_store.delete_session(session_id)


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
            f"[ngram] {name}: load={load_ms}ms rss={out['rss_peak_gib']}GiB "
            f"ttft={out['ttft_ms']['median']}ms "
            f"tg={out['tg_tok_s']['median']} ({out['tg_tok_s']['min']}-{out['tg_tok_s']['max']})"
        )
        return out
    finally:
        kill_proc_tree(proc.pid)


def bench_kv_quant_slot(kv_type: str, port_base: int) -> dict[str, Any]:
    """Benchmark C: Measure raw .bin, compressed .nkv, speedup & 3/3 recall for a KV type."""
    doc_text = build_haystack(repeats_per_section=10)
    with tempfile.TemporaryDirectory() as td:
        slot_dir = Path(td) / "slots"
        store = KvSessionStore(Path(td) / "store")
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
            kv_type,
            "-ctv",
            kv_type,
            "-np",
            "1",
            "--no-repack",
            "--slots",
            "--slot-save-path",
            str(slot_dir),
            "--host",
            "127.0.0.1",
        ]

        p1: subprocess.Popen[bytes] | None = None
        p2: subprocess.Popen[bytes] | None = None
        rss_peak_b = 0
        try:
            p1 = subprocess.Popen(
                [str(CPU_BIN), *base_args, "--port", str(port_base)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if not wait_http(f"http://127.0.0.1:{port_base}/health", timeout_s=90.0):
                return {"kv_type": kv_type, "status": "TIMEOUT_SERVER1"}
            t0 = time.perf_counter()
            r_cold = httpx.post(
                f"http://127.0.0.1:{port_base}/v1/chat/completions",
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
            rss_peak_b = max(rss_peak_b, proc_rss_bytes(p1.pid))
            if r_cold.status_code != 200:
                return {
                    "kv_type": kv_type,
                    "status": "ERROR_COLD_PREFILL",
                    "http_status": r_cold.status_code,
                    "detail": r_cold.text[:300],
                }
            cold_json = r_cold.json()
            cold_pp = round(float(cold_json.get("timings", {}).get("prompt_per_second", 0.0)), 2)
            cold_reply = cold_json["choices"][0]["message"]["content"]

            r_save = httpx.post(
                f"http://127.0.0.1:{port_base}/slots/0?action=save",
                json={"filename": f"haystack_{kv_type}.bin"},
                timeout=60.0,
            )
            if r_save.status_code != 200:
                return {
                    "kv_type": kv_type,
                    "status": "ERROR_SLOT_SAVE",
                    "http_status": r_save.status_code,
                    "detail": r_save.text[:300],
                }
            raw_slot = slot_dir / f"haystack_{kv_type}.bin"
            stats = store.save_slot_file(
                f"haystack_{kv_type}", raw_slot, shuffle_stride=2, level=1, remove_raw=True
            )
            kill_proc_tree(p1.pid)
            p1 = None
            time.sleep(1.5)

            p2 = subprocess.Popen(
                [str(CPU_BIN), *base_args, "--port", str(port_base + 1)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if not wait_http(f"http://127.0.0.1:{port_base + 1}/health", timeout_s=90.0):
                return {"kv_type": kv_type, "status": "TIMEOUT_SERVER2"}
            restored_file, dec_ms = store.restore_slot_file(
                f"haystack_{kv_type}", slot_dir / f"haystack_{kv_type}.bin"
            )
            t_rest = time.perf_counter()
            r_rest = httpx.post(
                f"http://127.0.0.1:{port_base + 1}/slots/0?action=restore",
                json={"filename": f"haystack_{kv_type}.bin"},
                timeout=60.0,
            )
            restore_api_ms = round((time.perf_counter() - t_rest) * 1000, 1)
            restored_file.unlink(missing_ok=True)
            if r_rest.status_code != 200:
                return {
                    "kv_type": kv_type,
                    "status": "ERROR_SLOT_RESTORE",
                    "http_status": r_rest.status_code,
                    "detail": r_rest.text[:300],
                }

            t_q = time.perf_counter()
            r_warm = httpx.post(
                f"http://127.0.0.1:{port_base + 1}/v1/chat/completions",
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
            rss_peak_b = max(rss_peak_b, proc_rss_bytes(p2.pid))
            if r_warm.status_code != 200:
                return {
                    "kv_type": kv_type,
                    "status": "ERROR_WARM_RECALL",
                    "http_status": r_warm.status_code,
                    "detail": r_warm.text[:300],
                }
            warm_json = r_warm.json()
            ans = warm_json["choices"][0]["message"]["content"]
            hits = {name: (tok.lower() in ans.lower()) for name, _, tok in NEEDLES}
            raw_mib = round(stats.raw_bytes / (1024**2), 2)
            nkv_mib = round(stats.compressed_bytes / (1024**2), 2)
            out = {
                "kv_type": kv_type,
                "status": "PASS",
                "command": " ".join([str(CPU_BIN), *base_args]),
                "raw_slot_bytes": stats.raw_bytes,
                "raw_slot_mib": raw_mib,
                "nkv_bytes": stats.compressed_bytes,
                "nkv_mib": nkv_mib,
                "compression_ratio": stats.compression_ratio,
                "compress_ms": stats.compress_ms,
                "decompress_ms": dec_ms,
                "restore_api_ms": restore_api_ms,
                "cold_prefill_wall_ms": cold_wall_ms,
                "cold_pp_tok_s": cold_pp,
                "warm_restored_wall_ms": warm_wall_ms,
                "speedup_ratio": round(cold_wall_ms / max(warm_wall_ms, 1.0), 2),
                "rss_peak_gib": bytes_to_gib(rss_peak_b),
                "recall_score": sum(hits.values()),
                "recall_hits": hits,
                "answer": ans[:300],
            }
            print(
                f"[kv-quant] {kv_type}: raw={raw_mib}MiB nkv={nkv_mib}MiB "
                f"ratio={stats.compression_ratio}x cold={cold_wall_ms}ms "
                f"warm={warm_wall_ms}ms ({out['speedup_ratio']}x) "
                f"rss={out['rss_peak_gib']}GiB recall={out['recall_score']}/3"
            )
            return out
        finally:
            if p1 is not None:
                kill_proc_tree(p1.pid)
            if p2 is not None:
                kill_proc_tree(p2.pid)


def main() -> None:
    vm = psutil.virtual_memory()
    print("=== Benchmark A1: Live NADIA Gateway Phase 2 E2E (q8_0 + ngram-cache) ===")
    gw_e2e = bench_gateway_e2e_kv_session(
        session_id="p2-e2e",
        spec_type="ngram-cache",
        kv_quant="q8_0",
        gw_port=18085,
        be_port=18185,
    )
    print("=== Benchmark A2: Live NADIA Gateway Phase 2 E2E (q4_0 + ngram-mod) ===")
    gw_e2e_q4 = bench_gateway_e2e_kv_session(
        session_id="p2-e2e-q4",
        spec_type="ngram-mod",
        kv_quant="q4_0",
        gw_port=18086,
        be_port=18186,
    )

    print("=== Benchmark B: Controlled 5-Run N-Gram Strategy Sweep (3B Code) ===")
    base_3b = [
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
    ]
    ngram_sweep = [
        bench_spec_case("3B_code_none", MODEL_3B, base_3b, CONTEXT_CODE, 18421, 128),
        bench_spec_case(
            "3B_code_ngram_cache",
            MODEL_3B,
            [*base_3b, "--spec-type", "ngram-cache"],
            CONTEXT_CODE,
            18422,
            128,
        ),
        bench_spec_case(
            "3B_code_ngram_mod",
            MODEL_3B,
            [*base_3b, "--spec-type", "ngram-mod"],
            CONTEXT_CODE,
            18423,
            128,
        ),
        bench_spec_case(
            "3B_code_ngram_simple",
            MODEL_3B,
            [*base_3b, "--spec-type", "ngram-simple"],
            CONTEXT_CODE,
            18424,
            128,
        ),
    ]

    print("=== Benchmark C: KV Quantization Disk-Slot Comparison (q8_0 vs q4_0) ===")
    kv_q8 = bench_kv_quant_slot("q8_0", 18430)
    kv_q4 = bench_kv_quant_slot("q4_0", 18432)
    kv_comparison: dict[str, Any] = {"q8_0": kv_q8, "q4_0": kv_q4}
    if (
        kv_q8.get("raw_slot_bytes")
        and kv_q4.get("raw_slot_bytes")
        and kv_q8.get("nkv_bytes")
        and kv_q4.get("nkv_bytes")
    ):
        kv_comparison["raw_reduction_q4_vs_q8_pct"] = round(
            (1.0 - kv_q4["raw_slot_bytes"] / kv_q8["raw_slot_bytes"]) * 100.0, 2
        )
        kv_comparison["raw_ratio_q8_over_q4"] = round(
            kv_q8["raw_slot_bytes"] / kv_q4["raw_slot_bytes"], 3
        )
        kv_comparison["nkv_reduction_q4_vs_q8_pct"] = round(
            (1.0 - kv_q4["nkv_bytes"] / kv_q8["nkv_bytes"]) * 100.0, 2
        )
        kv_comparison["nkv_ratio_q8_over_q4"] = round(
            kv_q8["nkv_bytes"] / kv_q4["nkv_bytes"], 3
        )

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
        "gateway_e2e_kv_session": gw_e2e,
        "gateway_e2e_kv_session_q4_ngram_mod": gw_e2e_q4,
        "ngram_sweep_3b_code": ngram_sweep,
        "kv_quant_slot_comparison": kv_comparison,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"SAVED: {OUT_JSON}")


if __name__ == "__main__":
    main()
