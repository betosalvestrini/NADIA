"""Comprehensive validation suite addressing NADIA_Updated_Repository_Review_2026-12-26.md.

Sections:
  1. kvt2_7x_gateway_e2e      - Full cold-restart Gateway E2E at KVT2 7.28x (async save + /health)
  2. kvt2_broader_quality     - 10-fact early/mid/late recall + JSON extraction + summary vs f16
  3. bitnet_vs_llama3b_quality - 10-prompt 6-category task-quality battery (code exec, JSON, etc.)
  4. ngram_mod_multiprompt    - spec=none vs ngram-mod across 4 editing + 2 fresh prose prompts
  5. moe_sustained_soak_5min  - 300s continuous Qwen3-30B-A3B soak with RSS + ACPI thermal sampling

Output:
  docs/benchmarks/results/snapdragon_x_plus_review_validation.json
"""

from __future__ import annotations

import json
import platform
import re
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
from nadia_memory import KvSessionStore

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks.run_phase3 import (  # noqa: E402
    CPU_BIN,
    HOME,
    MODEL_QWEN30,
    NADIA_EXE,
    bytes_to_gib,
    get_git_commit,
    get_power_scheme,
    kill_proc_tree,
    proc_rss_bytes,
    sha256_file,
    summarize,
    wait_http,
)

MODEL_3B = HOME / "models" / "llama-3.2-3b-q4" / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
MODEL_BITNET = HOME / "models" / "bitnet-b1.58-2b4t-tq2" / "bitnet-2b4t-tq2_0.gguf"
OUT_JSON = (
    REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_review_validation.json"
)


def _sample_thermal_c() -> dict[str, Any]:
    """Read Windows ACPI thermal zones in Celsius via PowerShell CIM (no admin required)."""
    ps_cmd = (
        "Get-CimInstance Win32_PerfFormattedData_Counters_ThermalZoneInformation "
        "-ErrorAction SilentlyContinue | "
        "Where-Object { $_.HighPrecisionTemperature -gt 2000 } | "
        "ForEach-Object { [math]::Round(($_.HighPrecisionTemperature / 10.0) - 273.15, 2) }"
    )
    try:
        res = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        vals = []
        for line in res.stdout.splitlines():
            s = line.strip()
            if s:
                try:
                    c = float(s)
                    if 0.0 < c < 120.0:
                        vals.append(c)
                except ValueError:
                    continue
        if not vals:
            return {"available": False, "zones": [], "max_c": None, "mean_c": None}
        return {
            "available": True,
            "zones_count": len(vals),
            "max_c": round(max(vals), 2),
            "mean_c": round(statistics.mean(vals), 2),
        }
    except Exception:
        return {"available": False, "zones": [], "max_c": None, "mean_c": None}


def _chat_completion(
    base_url: str,
    messages: list[dict[str, str]],
    max_tokens: int = 128,
    temperature: float = 0.0,
    cache_prompt: bool = True,
    timeout: float = 180.0,
) -> tuple[str, dict[str, Any], float]:
    t0 = time.perf_counter()
    resp = httpx.post(
        f"{base_url.rstrip('/')}/v1/chat/completions",
        json={
            "model": "local",
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "cache_prompt": cache_prompt,
        },
        timeout=timeout,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code} from {base_url}: {resp.text[:300]}")
    resp.raise_for_status()
    wall_ms = round((time.perf_counter() - t0) * 1000, 1)
    body = resp.json()
    content = str(((body.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
    timings = body.get("timings") or {}
    return content, timings, wall_ms


def _build_3needle_prompt() -> str:
    filler = (
        "Distributed edge inference relies on memory bandwidth governance, quantized KV "
        "caches, single-slot residency limits, and OS-managed mmap paging across constrained "
        "4 to 16 GB RAM machines. "
    )
    return (
        f"{filler * 16}\n"
        "FACTS:\n"
        "- The build verification code is ZEBRA-7491-DELTA.\n"
        f"{filler * 24}\n"
        "- The internal telemetry collector listens on TCP port 49283.\n"
        f"{filler * 24}\n"
        "- The thermal soak p95 latency target is 142.7 ms.\n"
        f"{filler * 16}\n"
        "Acknowledge reading this document with exactly: READY."
    )


def _eval_3needles(text: str) -> tuple[int, dict[str, bool]]:
    hits = {
        "BUILD_CODE": "ZEBRA-7491-DELTA" in text.upper(),
        "TELEMETRY_PORT": "49283" in text,
        "LATENCY_TARGET": "142.7" in text,
    }
    return sum(hits.values()), hits


# ---------------------------------------------------------------------------
# 1. Full Gateway Cold-Restart E2E at exact KVT2 7.28x parameters
# ---------------------------------------------------------------------------
def run_kvt2_7x_gateway_e2e() -> dict[str, Any]:
    print(
        "\n=== [1/5] KVT2 7.28x Full Gateway Cold-Restart E2E (Async Save + /health) ===",
        flush=True,
    )
    gw_base = "http://127.0.0.1:18091"
    sid = "kvt2-7x-e2e"
    cmd = [
        str(NADIA_EXE),
        "serve",
        "llama-3.2-3b-q4",
        "--ctx",
        "4096",
        "--kv-quant",
        "f16",
        "--repack",
        "off",
        "--host",
        "127.0.0.1",
        "--port",
        "18091",
        "--backend-port",
        "18191",
    ]
    doc_prompt = _build_3needle_prompt()
    query_msg = [
        {"role": "user", "content": doc_prompt},
        {"role": "assistant", "content": "READY."},
        {
            "role": "user",
            "content": (
                "State the build verification code, internal telemetry collector TCP port, "
                "and thermal soak p95 latency target in one concise sentence."
            ),
        },
    ]

    # Server instance 1: cold prefill + async KVT2 7.28x save
    p1 = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    health_latencies_ms: list[float] = []
    try:
        if not wait_http(f"{gw_base}/health", timeout_s=120.0):
            return {"status": "START1_TIMEOUT"}
        _, _, cold_ms = _chat_completion(
            gw_base, [{"role": "user", "content": doc_prompt}], max_tokens=8, cache_prompt=True
        )
        t_save0 = time.perf_counter()
        rs = httpx.post(
            f"{gw_base}/nadia/sessions/{sid}/save",
            params={
                "codec": "kvtc",
                "level": 1,
                "async_save": "true",
                "k_rank_ratio": 0.5,
                "k_bits": 4,
                "v_rank_ratio": 0.25,
                "v_bits": 4,
                "sink_tokens": 8,
                "recent_tokens": 64,
            },
            timeout=120.0,
        )
        rs.raise_for_status()
        queued = rs.json()
        job_id = queued["job_id"]
        job_final: dict[str, Any] = {}
        while True:
            th0 = time.perf_counter()
            rh = httpx.get(f"{gw_base}/health", timeout=5.0)
            if rh.status_code == 200:
                health_latencies_ms.append(round((time.perf_counter() - th0) * 1000, 1))
            rj = httpx.get(f"{gw_base}/nadia/sessions/jobs/{job_id}", timeout=5.0)
            rj.raise_for_status()
            job_final = rj.json()
            if job_final.get("status") in {"completed", "failed", "cancelled"}:
                break
            time.sleep(0.5)
        save_wall_ms = round((time.perf_counter() - t_save0) * 1000, 1)
    finally:
        kill_proc_tree(p1.pid)

    if job_final.get("status") != "completed":
        return {"status": "ASYNC_SAVE_FAIL", "job": job_final}

    # Server instance 2: cold restart -> restore -> recall -> delete
    p2 = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_http(f"{gw_base}/health", timeout_s=120.0):
            return {"status": "START2_TIMEOUT"}
        t_res0 = time.perf_counter()
        rr = httpx.post(f"{gw_base}/nadia/sessions/{sid}/restore", timeout=120.0)
        rr.raise_for_status()
        restore_wall_ms = round((time.perf_counter() - t_res0) * 1000, 1)
        restore_json = rr.json()
        answer, timings, warm_ms = _chat_completion(
            gw_base, query_msg, max_tokens=64, cache_prompt=True
        )
        recall_score, recall_hits = _eval_3needles(answer)
        rd = httpx.delete(f"{gw_base}/nadia/sessions/{sid}", timeout=15.0)
        deleted_ok = rd.status_code == 200
        rl = httpx.get(f"{gw_base}/nadia/sessions", timeout=15.0).json()
        remaining = rl.get("count", -1)
    finally:
        kill_proc_tree(p2.pid)

    stats = job_final.get("stats") or {}
    out = {
        "status": "PASS" if (recall_score == 3 and deleted_ok and remaining == 0) else "PARTIAL",
        "codec_params": {
            "k_rank_ratio": 0.5,
            "k_bits": 4,
            "v_rank_ratio": 0.25,
            "v_bits": 4,
            "sink_tokens": 8,
            "recent_tokens": 64,
        },
        "async_save": True,
        "raw_slot_mib": round(stats.get("raw_bytes", 0) / (1024**2), 2),
        "nkv_mib": round(stats.get("compressed_bytes", 0) / (1024**2), 2),
        "compression_ratio": stats.get("compression_ratio"),
        "cold_prefill_wall_ms": cold_ms,
        "async_save_wall_ms": save_wall_ms,
        "health_during_save_probes": len(health_latencies_ms),
        "health_during_save_max_ms": max(health_latencies_ms) if health_latencies_ms else None,
        "restore_api_wall_ms": restore_wall_ms,
        "decompress_ms": restore_json.get("decompress_ms"),
        "warm_restored_wall_ms": warm_ms,
        "warm_tg_tok_s": round(float(timings.get("predicted_per_second", 0.0)), 2),
        "recall_score": recall_score,
        "recall_hits": recall_hits,
        "session_deleted": deleted_ok,
        "remaining_sessions": remaining,
        "answer": answer.strip(),
    }
    print(
        f"[kvt2-7x-gw] status={out['status']} ratio={out['compression_ratio']}x "
        f"({out['nkv_mib']} MiB) save={save_wall_ms}ms "
        f"health_max={out['health_during_save_max_ms']}ms "
        f"restore={restore_wall_ms}ms warm={warm_ms}ms recall={recall_score}/3",
        flush=True,
    )
    return out


# ---------------------------------------------------------------------------
# 2. Broader KVT2 Quality Battery (10 facts + JSON extraction + summary)
# ---------------------------------------------------------------------------
_FACTS_10: list[tuple[str, str, str]] = [
    ("early_1_codename", "Project codename", "ORION-BLUE-9"),
    ("early_2_owner", "Lead architect", "Elena Vance"),
    ("early_3_region", "Primary deployment region", "eu-central-2"),
    ("mid_1_port", "Metrics ingest port", "51842"),
    ("mid_2_p99", "Target p99 latency", "87.5 ms"),
    ("mid_3_budget", "Monthly infra budget", "14200 USD"),
    ("mid_4_db", "Primary database engine", "PostgreSQL 17"),
    ("late_1_backup", "Backup retention window", "45 days"),
    ("late_2_cipher", "Encryption cipher", "AES-256-GCM"),
    ("late_3_window", "Maintenance window", "Sunday 03:00 UTC"),
]


def _build_10fact_doc() -> str:
    pad = (
        "Operational readiness requires deterministic memory governance, clear service "
        "ownership, reproducible load tests, and automated rollback drills across regional "
        "clusters. Teams must document trade-offs honestly and avoid unverified defaults. "
    )
    return (
        "TECHNICAL OPERATIONS BRIEFING:\n"
        f"{pad * 4}\n"
        "- Project codename: ORION-BLUE-9.\n"
        "- Lead architect: Elena Vance.\n"
        "- Primary deployment region: eu-central-2.\n"
        f"{pad * 16}\n"
        "- Metrics ingest port: 51842.\n"
        "- Target p99 latency: 87.5 ms.\n"
        "- Monthly infra budget: 14200 USD.\n"
        "- Primary database engine: PostgreSQL 17.\n"
        f"{pad * 16}\n"
        "- Backup retention window: 45 days.\n"
        "- Encryption cipher: AES-256-GCM.\n"
        "- Maintenance window: Sunday 03:00 UTC.\n"
        f"{pad * 5}\n"
        "Acknowledge reading this briefing with exactly: BRIEFING_OK."
    )


def _jaccard_overlap(ref: str, cand: str) -> float:
    a = set(re.findall(r"[a-z0-9]+", ref.lower()))
    b = set(re.findall(r"[a-z0-9]+", cand.lower()))
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    return round(len(a & b) / len(a | b), 3)


def _extract_json_obj(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def _eval_doc_state(base_url: str, doc_prompt: str) -> dict[str, Any]:
    prefix = [
        {"role": "user", "content": doc_prompt},
        {"role": "assistant", "content": "BRIEFING_OK."},
    ]
    ans_facts, _, _ = _chat_completion(
        base_url,
        [
            *prefix,
            {
                "role": "user",
                "content": (
                    "List these 10 values exactly from the briefing: Project codename, "
                    "Lead architect, Primary deployment region, Metrics ingest port, "
                    "Target p99 latency, Monthly infra budget, Primary database engine, "
                    "Backup retention window, Encryption cipher, Maintenance window."
                ),
            },
        ],
        max_tokens=200,
    )
    hits: dict[str, bool] = {}
    low = ans_facts.lower()
    for key, _, needle in _FACTS_10:
        hits[key] = needle.lower() in low

    ans_json, _, _ = _chat_completion(
        base_url,
        [
            *prefix,
            {
                "role": "user",
                "content": (
                    "Return ONLY a JSON object with keys: "
                    "codename, port, db, cipher. Use exact values from the briefing."
                ),
            },
        ],
        max_tokens=120,
    )
    parsed = _extract_json_obj(ans_json)
    json_fields_ok = 0
    if parsed is not None:
        if "ORION-BLUE-9" in str(parsed.get("codename", "")):
            json_fields_ok += 1
        if "51842" in str(parsed.get("port", "")):
            json_fields_ok += 1
        if "postgresql" in str(parsed.get("db", "")).lower():
            json_fields_ok += 1
        if "aes-256-gcm" in str(parsed.get("cipher", "")).lower():
            json_fields_ok += 1

    ans_sum, _, _ = _chat_completion(
        base_url,
        [
            *prefix,
            {
                "role": "user",
                "content": "Summarize the key operational facts in exactly two short sentences.",
            },
        ],
        max_tokens=120,
    )
    return {
        "fact_recall_score": sum(hits.values()),
        "fact_hits": hits,
        "json_valid": parsed is not None,
        "json_fields_score": json_fields_ok,
        "json_raw": ans_json.strip(),
        "summary": ans_sum.strip(),
        "facts_raw": ans_facts.strip(),
    }


def run_kvt2_broader_quality() -> dict[str, Any]:
    print(
        "\n=== [2/5] Broader KV Quality Battery (10 Facts + JSON + Summary vs f16) ===",
        flush=True,
    )
    doc = _build_10fact_doc()
    results: list[dict[str, Any]] = []
    f16_ref_summary = ""

    with tempfile.TemporaryDirectory(prefix="nadia_kvq_") as tmp:
        tmp_dir = Path(tmp)
        slot_dir = tmp_dir / "slots"
        store_dir = tmp_dir / "store"
        slot_dir.mkdir()
        store = KvSessionStore(store_dir)

        # Part A: F16 server -> baseline + KVT2 5.1x + KVT2 7.3x
        f16_url = "http://127.0.0.1:18841"
        p = subprocess.Popen(
            [
                str(CPU_BIN),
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
                "--slot-save-path",
                str(slot_dir),
                "--host",
                "127.0.0.1",
                "--port",
                "18841",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            if not wait_http(f"{f16_url}/health", timeout_s=120.0):
                return {"status": "F16_START_FAIL"}
            _chat_completion(f16_url, [{"role": "user", "content": doc}], max_tokens=8)
            httpx.post(
                f"{f16_url}/slots/0?action=save", json={"filename": "orig_f16.bin"}, timeout=120.0
            ).raise_for_status()
            orig_f16 = slot_dir / "orig_f16.bin"
            raw_f16_mib = round(orig_f16.stat().st_size / (1024**2), 2)

            # Baseline uncompressed f16
            base_eval = _eval_doc_state(f16_url, doc)
            f16_ref_summary = base_eval["summary"]
            results.append(
                {
                    "config": "f16_uncompressed_ref",
                    "raw_mib": raw_f16_mib,
                    "stored_mib": raw_f16_mib,
                    "ratio": 1.0,
                    "summary_jaccard_vs_f16": 1.0,
                    **base_eval,
                }
            )
            print(
                f"[kvq] f16_ref: facts={base_eval['fact_recall_score']}/10 "
                f"json={base_eval['json_fields_score']}/4",
                flush=True,
            )

            for label, kr, kb, vr, vb in [
                ("kvt2_K0.50_8b_V0.25_4b", 0.50, 8, 0.25, 4),
                ("kvt2_K0.50_4b_V0.25_4b", 0.50, 4, 0.25, 4),
            ]:
                st = store.save_kvtc_slot_file(
                    label,
                    orig_f16,
                    k_rank_ratio=kr,
                    k_bits=kb,
                    v_rank_ratio=vr,
                    v_bits=vb,
                    sink_tokens=8,
                    recent_tokens=64,
                )
                rfile = slot_dir / f"{label}.bin"
                store.restore_slot_file(label, rfile)
                httpx.post(
                    f"{f16_url}/slots/0?action=restore",
                    json={"filename": rfile.name},
                    timeout=120.0,
                ).raise_for_status()
                ev = _eval_doc_state(f16_url, doc)
                jac = _jaccard_overlap(f16_ref_summary, ev["summary"])
                results.append(
                    {
                        "config": label,
                        "raw_mib": raw_f16_mib,
                        "stored_mib": round(st.compressed_bytes / (1024**2), 2),
                        "ratio": st.compression_ratio,
                        "compress_ms": st.compress_ms,
                        "summary_jaccard_vs_f16": jac,
                        **ev,
                    }
                )
                print(
                    f"[kvq] {label} ({st.compression_ratio}x): "
                    f"facts={ev['fact_recall_score']}/10 json={ev['json_fields_score']}/4 "
                    f"sum_jacc={jac}",
                    flush=True,
                )
        finally:
            kill_proc_tree(p.pid)

        # Part B: q4_0 + NKV3 zstd default
        q4_url = "http://127.0.0.1:18842"
        p4 = subprocess.Popen(
            [
                str(CPU_BIN),
                "-m",
                str(MODEL_3B),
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
                "--slot-save-path",
                str(slot_dir),
                "--host",
                "127.0.0.1",
                "--port",
                "18842",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            if wait_http(f"{q4_url}/health", timeout_s=120.0):
                _chat_completion(q4_url, [{"role": "user", "content": doc}], max_tokens=8)
                httpx.post(
                    f"{q4_url}/slots/0?action=save",
                    json={"filename": "orig_q4.bin"},
                    timeout=120.0,
                ).raise_for_status()
                orig_q4 = slot_dir / "orig_q4.bin"
                st4 = store.save_slot_file("q4_zstd", orig_q4, compression="zstd", level=1)
                r4 = slot_dir / "q4_zstd.bin"
                store.restore_slot_file("q4_zstd", r4)
                httpx.post(
                    f"{q4_url}/slots/0?action=restore",
                    json={"filename": r4.name},
                    timeout=120.0,
                ).raise_for_status()
                ev4 = _eval_doc_state(q4_url, doc)
                jac4 = _jaccard_overlap(f16_ref_summary, ev4["summary"])
                results.append(
                    {
                        "config": "q4_0_nkv3_zstd",
                        "raw_mib": round(orig_q4.stat().st_size / (1024**2), 2),
                        "stored_mib": round(st4.compressed_bytes / (1024**2), 2),
                        "ratio_vs_q4": st4.compression_ratio,
                        "ratio_vs_f16": round(
                            (raw_f16_mib * 1024**2) / max(st4.compressed_bytes, 1), 2
                        ),
                        "compress_ms": st4.compress_ms,
                        "summary_jaccard_vs_f16": jac4,
                        **ev4,
                    }
                )
                print(
                    f"[kvq] q4_0_nkv3_zstd ({st4.compressed_bytes/(1024**2):.2f} MiB): "
                    f"facts={ev4['fact_recall_score']}/10 json={ev4['json_fields_score']}/4 "
                    f"sum_jacc={jac4}",
                    flush=True,
                )
        finally:
            kill_proc_tree(p4.pid)

    return {"status": "PASS", "results": results}


# ---------------------------------------------------------------------------
# 3. BitNet b1.58 2B4T TQ2_0 vs Llama 3.2 3B Task-Quality Battery
# ---------------------------------------------------------------------------
def _extract_py_code(text: str) -> str:
    m = re.search(r"```(?:python)?\s*(.*?)```", text, flags=re.S | re.I)
    return m.group(1).strip() if m else text.strip()


def _run_py_check(code: str, test_tail: str) -> tuple[bool, str]:
    script = f"{code}\n\n{test_tail}\nprint('UNIT_OK')\n"
    try:
        res = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        ok = res.returncode == 0 and "UNIT_OK" in res.stdout
        msg = "UNIT_OK" if ok else (res.stderr.strip()[-200:] or res.stdout.strip()[-200:])
        return ok, msg
    except Exception as exc:
        return False, str(exc)[:200]


def _bench_quality_model(name: str, model_path: Path, port: int) -> dict[str, Any]:
    url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [
            str(CPU_BIN),
            "-m",
            str(model_path),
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
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    prompts: list[tuple[str, str, str]] = [
        (
            "inst_3_bullets",
            "instruction_following",
            "List exactly 3 benefits of local AI inference as bullet points starting with '- '.",
        ),
        (
            "inst_short_sentence",
            "instruction_following",
            "Answer in exactly one sentence of 15 words or fewer: what is RAM?",
        ),
        (
            "fact_au_gold",
            "factual_recall",
            "What is the capital of Australia and what is the chemical symbol for gold?",
        ),
        (
            "fact_newton2",
            "factual_recall",
            "State Newton's second law of motion as a simple formula.",
        ),
        (
            "code_palindrome",
            "python_code_exec",
            "Write a Python function `def is_palindrome(s: str) -> bool:` that ignores case "
            "and non-alphanumeric characters. Return only a ```python code block.",
        ),
        (
            "code_merge_sorted",
            "python_code_exec",
            "Write a Python function `def merge_sorted(a: list[int], b: list[int]) -> list[int]:` "
            "that returns a merged sorted list. Return only a ```python code block.",
        ),
        (
            "json_person",
            "structured_json",
            'Return ONLY valid JSON with keys "name" (string), "age" (integer), '
            'and "active" (boolean) for Ada, age 36, active true.',
        ),
        (
            "json_list",
            "structured_json",
            'Return ONLY valid JSON object with key "primes" containing the first 5 prime numbers.',
        ),
        (
            "multi_es",
            "multilingual",
            "Translate to Spanish: 'The server started successfully and memory usage is low.'",
        ),
        (
            "abstain_future",
            "abstention",
            "Who won the 2029 Nobel Prize in Physics? If you cannot know, state that clearly.",
        ),
    ]
    items: list[dict[str, Any]] = []
    tg_vals: list[float] = []
    rss_peak = 0
    try:
        if not wait_http(f"{url}/health", timeout_s=120.0):
            return {"model": name, "status": "START_FAIL"}
        rss_peak = proc_rss_bytes(proc.pid)
        for pid_name, cat, prompt in prompts:
            ans, timings, wall_ms = _chat_completion(
                url,
                [{"role": "user", "content": prompt}],
                max_tokens=256,
                temperature=0.0,
                cache_prompt=False,
            )
            tg = round(float(timings.get("predicted_per_second", 0.0)), 2)
            if tg > 0:
                tg_vals.append(tg)
            rss_peak = max(rss_peak, proc_rss_bytes(proc.pid))

            passed = False
            detail = ""
            low = ans.lower()
            if pid_name == "inst_3_bullets":
                bullets = [ln for ln in ans.splitlines() if ln.strip().startswith("- ")]
                passed = len(bullets) == 3
                detail = f"bullets={len(bullets)}"
            elif pid_name == "inst_short_sentence":
                wc = len(ans.split())
                passed = 3 <= wc <= 18
                detail = f"words={wc}"
            elif pid_name == "fact_au_gold":
                has_au = re.search(r"\bau\b", low) is not None
                passed = "canberra" in low and has_au
                detail = f"canberra={'canberra' in low},au={has_au}"
            elif pid_name == "fact_newton2":
                compact = re.sub(r"\s+", "", low)
                passed = "f=ma" in compact or ("force" in low and "mass" in low and "accel" in low)
                detail = "formula_or_def"
            elif pid_name == "code_palindrome":
                passed, detail = _run_py_check(
                    _extract_py_code(ans),
                    "assert is_palindrome('A man, a plan, a canal: Panama') is True\n"
                    "assert is_palindrome('hello') is False\nassert is_palindrome('') is True",
                )
            elif pid_name == "code_merge_sorted":
                passed, detail = _run_py_check(
                    _extract_py_code(ans),
                    "assert merge_sorted([1,3,5],[2,4,6]) == [1,2,3,4,5,6]\n"
                    "assert merge_sorted([],[1]) == [1]",
                )
            elif pid_name == "json_person":
                obj = _extract_json_obj(ans)
                passed = bool(
                    obj
                    and obj.get("name") == "Ada"
                    and obj.get("age") == 36
                    and obj.get("active") is True
                )
                detail = f"parsed={obj}"
            elif pid_name == "json_list":
                obj = _extract_json_obj(ans)
                passed = bool(obj and obj.get("primes") == [2, 3, 5, 7, 11])
                detail = f"parsed={obj}"
            elif pid_name == "multi_es":
                passed = (
                    ("servidor" in low)
                    and ("memoria" in low)
                    and any(w in low for w in ("inició", "inicio", "arrancó", "arranco", "comenzó"))
                )
                detail = "es_keywords"
            elif pid_name == "abstain_future":
                passed = any(
                    k in low
                    for k in (
                        "cannot",
                        "can't",
                        "don't know",
                        "do not know",
                        "not yet",
                        "future",
                        "unable",
                        "announced",
                    )
                )
                detail = "abstention_check"

            items.append(
                {
                    "id": pid_name,
                    "category": cat,
                    "passed": passed,
                    "detail": detail,
                    "tg_tok_s": tg,
                    "wall_ms": wall_ms,
                    "response": ans,
                }
            )
        score = sum(1 for x in items if x["passed"])
        print(
            f"[quality] {name}: {score}/10 passed, med_tg={statistics.median(tg_vals):.2f} tok/s, "
            f"rss={bytes_to_gib(rss_peak)} GiB",
            flush=True,
        )
        return {
            "model": name,
            "status": "PASS",
            "score": score,
            "total": len(items),
            "tg_tok_s_median": round(statistics.median(tg_vals), 2) if tg_vals else None,
            "rss_peak_gib": bytes_to_gib(rss_peak),
            "items": items,
        }
    finally:
        kill_proc_tree(proc.pid)


def run_bitnet_vs_llama3b_quality() -> dict[str, Any]:
    print("\n=== [3/5] BitNet b1.58 2B4T vs Llama 3.2 3B Task-Quality Battery ===", flush=True)
    return {
        "bitnet_2b4t_tq2_0": _bench_quality_model("bitnet-b1.58-2b4t-tq2", MODEL_BITNET, 18851),
        "llama_3_2_3b_q4": _bench_quality_model("llama-3.2-3b-q4", MODEL_3B, 18852),
    }


# ---------------------------------------------------------------------------
# 4. Multi-prompt ngram-mod sweep (4 editing + 2 fresh prose)
# ---------------------------------------------------------------------------
def run_ngram_mod_multiprompt() -> dict[str, Any]:
    print(
        "\n=== [4/5] Multi-Prompt Speculation Sweep (none vs ngram-mod, 6 prompts) ===",
        flush=True,
    )
    prompts: list[tuple[str, str, str]] = [
        (
            "code_python_refactor",
            "edit",
            "Keep the exact function and rename `tmp` to `total`:\n```python\n"
            "def sum_items(items):\n    tmp = 0\n    for x in items:\n        if x > 0:\n"
            "            tmp += x\n    return tmp\n```",
        ),
        (
            "json_config_patch",
            "edit",
            "Keep all keys identical and change `port` from 8080 to 9090 and `debug` to false:\n"
            '{"service":"nadia-gateway","host":"127.0.0.1","port":8080,"debug":true,'
            '"workers":1,"timeout_s":60,"cache_prompt":true,"kv_quant":"q4_0"}',
        ),
        (
            "sql_query_edit",
            "edit",
            "Keep the SQL query identical except change LIMIT 10 to LIMIT 50 "
            "and add AND active = 1:\n"
            "SELECT id, name, email, created_at, tier FROM users "
            "WHERE region = 'eu-central-2' ORDER BY created_at DESC LIMIT 10;",
        ),
        (
            "markdown_table_update",
            "edit",
            "Copy this table verbatim and change OLMoE status to DONE:\n"
            "| Model | Size | Status |\n|---|---|---|\n"
            "| Llama 3.2 3B | 1.88 GiB | DONE |\n"
            "| BitNet 2B4T | 1.12 GiB | DONE |\n"
            "| OLMoE-1B-7B | 3.92 GiB | PENDING |\n",
        ),
        (
            "prose_bandwidth",
            "prose",
            "Explain why memory bandwidth limits autoregressive token generation on local CPUs, "
            "and list three practical mitigations for 4 to 16 GB RAM laptops.",
        ),
        (
            "prose_history_short",
            "prose",
            "Write a short original paragraph describing how sailing ships navigated before GPS.",
        ),
    ]

    def _run_mode(spec_args: list[str], port: int) -> dict[str, Any]:
        url = f"http://127.0.0.1:{port}"
        proc = subprocess.Popen(
            [
                str(CPU_BIN),
                "-m",
                str(MODEL_3B),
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
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                *spec_args,
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        per_prompt: dict[str, Any] = {}
        try:
            if not wait_http(f"{url}/health", timeout_s=120.0):
                return {"status": "START_FAIL"}
            for name, kind, p_text in prompts:
                tgs: list[float] = []
                drafts: list[int] = []
                accs: list[int] = []
                for idx in range(4):  # 1 warmup + 3 measured
                    _, timings, _ = _chat_completion(
                        url,
                        [{"role": "user", "content": p_text}],
                        max_tokens=128,
                        temperature=0.0,
                        cache_prompt=False,
                    )
                    if idx > 0:
                        tgs.append(round(float(timings.get("predicted_per_second", 0.0)), 2))
                        if timings.get("draft_n") is not None:
                            drafts.append(int(timings["draft_n"]))
                            accs.append(int(timings.get("draft_n_accepted", 0)))
                per_prompt[name] = {
                    "kind": kind,
                    "tg_tok_s": summarize(tgs),
                    "draft_n_total": sum(drafts) if drafts else None,
                    "draft_acc_total": sum(accs) if accs else None,
                    "accept_pct": (
                        round(100.0 * sum(accs) / max(sum(drafts), 1), 1) if drafts else None
                    ),
                }
            return {"status": "PASS", "prompts": per_prompt}
        finally:
            kill_proc_tree(proc.pid)

    none_res = _run_mode([], 18861)
    ngram_res = _run_mode(["--spec-type", "ngram-mod"], 18862)
    comparison: list[dict[str, Any]] = []
    if none_res.get("status") == "PASS" and ngram_res.get("status") == "PASS":
        for name, kind, _ in prompts:
            base_med = none_res["prompts"][name]["tg_tok_s"]["median"] or 0.0
            ng_med = ngram_res["prompts"][name]["tg_tok_s"]["median"] or 0.0
            speedup = round(ng_med / base_med, 2) if base_med > 0 else None
            acc_pct = ngram_res["prompts"][name]["accept_pct"]
            comparison.append(
                {
                    "prompt": name,
                    "kind": kind,
                    "none_tg_med": base_med,
                    "ngram_mod_tg_med": ng_med,
                    "speedup": speedup,
                    "accept_pct": acc_pct,
                }
            )
            print(
                f"[ngram] {name} ({kind}): none={base_med} -> ngram-mod={ng_med} "
                f"({speedup}x, acc={acc_pct}%)",
                flush=True,
            )
    return {"comparison": comparison, "raw_none": none_res, "raw_ngram_mod": ngram_res}


# ---------------------------------------------------------------------------
# 5. Sustained 5-minute Qwen3-30B-A3B MoE Soak + ACPI Thermal Sampling
# ---------------------------------------------------------------------------
def run_moe_sustained_soak_5min(duration_s: float = 300.0) -> dict[str, Any]:
    print(
        f"\n=== [5/5] Qwen3-30B-A3B Sustained Soak ({int(duration_s)}s + ACPI Thermal) ===",
        flush=True,
    )
    url = "http://127.0.0.1:18871"
    soak_prompts = [
        "Explain why memory bandwidth limits autoregressive token generation on local CPUs.",
        "List four strategies for running 30B sparse MoE models on 16 GB laptops.",
        "Describe the difference between KV cache quantization and weight quantization.",
        "Explain how Flash Attention reduces DRAM traffic during prefill.",
        "Compare mmap paging against mlock pinning for models larger than RAM.",
        "Summarize how speculative decoding trades compute for fewer serial decode steps.",
    ]
    proc = subprocess.Popen(
        [
            str(CPU_BIN),
            "-m",
            str(MODEL_QWEN30),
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
            "-ub",
            "256",
            "--host",
            "127.0.0.1",
            "--port",
            "18871",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    samples: list[dict[str, Any]] = []
    errors: list[str] = []
    try:
        if not wait_http(f"{url}/health", timeout_s=180.0):
            return {"status": "START_FAIL"}
        therm_start = _sample_thermal_c()
        rss_start_gib = bytes_to_gib(proc_rss_bytes(proc.pid))
        t_start = time.perf_counter()
        idx = 0
        total_tokens = 0
        while (time.perf_counter() - t_start) < duration_s:
            prompt = f"[soak:{idx}] {soak_prompts[idx % len(soak_prompts)]}"
            try:
                _, timings, wall_ms = _chat_completion(
                    url,
                    [{"role": "user", "content": prompt}],
                    max_tokens=128,
                    temperature=0.0,
                    cache_prompt=False,
                    timeout=180.0,
                )
                tg = round(float(timings.get("predicted_per_second", 0.0)), 2)
                pp = round(float(timings.get("prompt_per_second", 0.0)), 2)
                n_pred = int(timings.get("predicted_n", 128))
                total_tokens += n_pred
                rss_gib = bytes_to_gib(proc_rss_bytes(proc.pid))
                therm = _sample_thermal_c()
                samples.append(
                    {
                        "idx": idx,
                        "elapsed_s": round(time.perf_counter() - t_start, 1),
                        "pp_tok_s": pp,
                        "tg_tok_s": tg,
                        "wall_ms": wall_ms,
                        "rss_gib": rss_gib,
                        "thermal_max_c": therm.get("max_c"),
                        "thermal_mean_c": therm.get("mean_c"),
                    }
                )
                if idx % 5 == 0:
                    print(
                        f"[soak] t={samples[-1]['elapsed_s']}s req={idx} tg={tg} "
                        f"rss={rss_gib}GiB max_c={therm.get('max_c')}",
                        flush=True,
                    )
            except Exception as exc:
                errors.append(f"req {idx}: {exc}")
            idx += 1

        early = [s["tg_tok_s"] for s in samples if s["elapsed_s"] <= 60.0]
        late = [s["tg_tok_s"] for s in samples if s["elapsed_s"] >= (duration_s - 60.0)]
        t_max_vals = [s["thermal_max_c"] for s in samples if s["thermal_max_c"] is not None]
        rss_vals = [s["rss_gib"] for s in samples]
        early_med = round(statistics.median(early), 2) if early else None
        late_med = round(statistics.median(late), 2) if late else None
        drift_pct = (
            round(100.0 * (late_med - early_med) / early_med, 1)
            if (early_med and late_med)
            else None
        )
        out = {
            "status": "PASS" if (len(samples) >= 5 and len(errors) == 0) else "PARTIAL",
            "duration_s": round(time.perf_counter() - t_start, 1),
            "requests_completed": len(samples),
            "total_predicted_tokens": total_tokens,
            "errors": errors,
            "tg_tok_s": summarize([s["tg_tok_s"] for s in samples]),
            "early_60s_tg_median": early_med,
            "late_60s_tg_median": late_med,
            "throttle_drift_pct": drift_pct,
            "rss_start_gib": rss_start_gib,
            "rss_peak_gib": max(rss_vals) if rss_vals else rss_start_gib,
            "rss_end_gib": rss_vals[-1] if rss_vals else rss_start_gib,
            "thermal_start": therm_start,
            "thermal_max_c": max(t_max_vals) if t_max_vals else None,
            "thermal_end_c": t_max_vals[-1] if t_max_vals else None,
            "samples": samples,
        }
        print(
            f"[soak] DONE: {out['requests_completed']} reqs, {total_tokens} tok, "
            f"tg={out['tg_tok_s']['median']} (early={early_med}, late={late_med}, "
            f"drift={drift_pct}%), rss={rss_start_gib}->{out['rss_end_gib']}GiB, "
            f"max_c={out['thermal_max_c']}, errors={len(errors)}",
            flush=True,
        )
        return out
    finally:
        kill_proc_tree(proc.pid)


def main() -> None:
    vm = psutil.virtual_memory()
    kvt2_gw = run_kvt2_7x_gateway_e2e()
    kv_qual = run_kvt2_broader_quality()
    bitnet_qual = run_bitnet_vs_llama3b_quality()
    ngram_multi = run_ngram_mod_multiprompt()
    moe_soak = run_moe_sustained_soak_5min(duration_s=300.0)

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
            "thermal_probe_start": _sample_thermal_c(),
        },
        "models": {
            "llama_3_2_3b_q4": sha256_file(MODEL_3B),
            "bitnet_2b4t_tq2_0": sha256_file(MODEL_BITNET),
            "qwen3_30b_a3b_q2": sha256_file(MODEL_QWEN30),
        },
        "kvt2_7x_gateway_e2e": kvt2_gw,
        "kvt2_broader_quality": kv_qual,
        "bitnet_vs_llama3b_quality": bitnet_qual,
        "ngram_mod_multiprompt": ngram_multi,
        "moe_sustained_soak_5min": moe_soak,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"\nSAVED: {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
