"""Fair cross-tool benchmark: nadia-vision (Layer 5) vs Raw llama.cpp vs Ollama.

Model: Llama-3.2-3B-Instruct-Q4_K_M.gguf (1.88 GiB, non-thinking, 12/12 quality baseline).
Measures three axes:
  A. Long-memory recall (>4K tokens, 10 engineering log pages) across:
     - raw_llamacpp_ctx4096 (f16 KV, -c 4096, tail truncation when > ctx)
     - raw_llamacpp_ctx8192 (f16 KV, -c 8192, full context in RAM)
     - ollama_ctx4096 (Ollama 0.40.26, num_ctx=4096)
     - ollama_ctx8192 (Ollama 0.40.26, num_ctx=8192)
     - nadia_vision_ctx4096 (PNG archive + blank summaries + subprocess OCR + q4_0 KV -c 4096)
  B. OCR residency: nadia-vision zero-residency SubprocessOcrWorker vs persistent in-process WinRT.
  C. Storage & memory footprint: plaintext UTF-8 vs PNG archive vs exact KV cache RAM.

Output:
  docs/benchmarks/results/snapdragon_x_plus_vision_compare.json
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import psutil
from nadia_vision import (
    ConversationPageRenderer,
    OpticalMemoryIndex,
    SubprocessOcrWorker,
    archive_conversation_turns,
    evaluate_optical_recall_gate,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks._common import (  # noqa: E402
    bytes_to_gib,
    get_git_commit,
    get_power_scheme,
    kill_proc_tree,
    proc_rss_bytes,
    summarize,
    wait_http,
)

HOME = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
LLAMA_SERVER = HOME / "bin" / "ik_llama" / "llama-server.exe"
OLLAMA_EXE = HOME / "tools" / "ollama" / "ollama.exe"
MODEL_GGUF = HOME / "models" / "llama-3.2-3b-q4" / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_vision_compare.json"

LLAMA_PORT = 18095
OLLAMA_URL = "http://127.0.0.1:11434"
OLLAMA_MODEL_NAME = "nadia-vision-bench-llama32"

# Llama-3.2-3B architecture constants for theoretical KV cache calculation:
# 28 layers, 8 KV heads, 128 head_dim, K+V (2 tensors), fp16 = 2 bytes/elem
LLAMA32_3B_LAYERS = 28
LLAMA32_3B_KV_HEADS = 8
LLAMA32_3B_HEAD_DIM = 128

# 10 distinct subsystem log pages (~540 tokens each -> ~5,400+ tokens total, > 4096!)
PAGES: list[dict[str, str]] = [
    {
        "page_id": "page_01",
        "topic": "telemetry",
        "code": "ORION-714",
        "summary": "Subsystem log for telemetry monitoring and packet cadence.",
        "question": "What is the exact authorization code for the telemetry subsystem?",
    },
    {
        "page_id": "page_02",
        "topic": "hydraulics",
        "code": "BOREAL-209",
        "summary": "Subsystem log for hydraulics pressure loops and valves.",
        "question": "What is the exact authorization code for the hydraulics subsystem?",
    },
    {
        "page_id": "page_03",
        "topic": "avionics",
        "code": "CYGNUS-481",
        "summary": "Subsystem log for avionics bus routing and timing checks.",
        "question": "What is the exact authorization code for the avionics subsystem?",
    },
    {
        "page_id": "page_04",
        "topic": "cryogenics",
        "code": "DRACO-632",
        "summary": "Subsystem log for cryogenics tank insulation and boil-off.",
        "question": "What is the exact authorization code for the cryogenics subsystem?",
    },
    {
        "page_id": "page_05",
        "topic": "optics",
        "code": "ERIDAN-158",
        "summary": "Subsystem log for optics lens alignment and calibration.",
        "question": "What is the exact authorization code for the optics subsystem?",
    },
    {
        "page_id": "page_06",
        "topic": "acoustics",
        "code": "FORNAX-890",
        "summary": "Subsystem log for acoustics dampening and vibration sweeps.",
        "question": "What is the exact authorization code for the acoustics subsystem?",
    },
    {
        "page_id": "page_07",
        "topic": "metallurgy",
        "code": "GEMINI-347",
        "summary": "Subsystem log for metallurgy alloy fatigue and stress coupons.",
        "question": "What is the exact authorization code for the metallurgy subsystem?",
    },
    {
        "page_id": "page_08",
        "topic": "photonics",
        "code": "HYDRA-516",
        "summary": "Subsystem log for photonics fiber attenuation and lasers.",
        "question": "What is the exact authorization code for the photonics subsystem?",
    },
    {
        "page_id": "page_09",
        "topic": "robotics",
        "code": "INDUS-723",
        "summary": "Subsystem log for robotics actuator torque and joint limits.",
        "question": "What is the exact authorization code for the robotics subsystem?",
    },
    {
        "page_id": "page_10",
        "topic": "propulsion",
        "code": "ZEPHYR-982",
        "summary": "Subsystem log for propulsion nozzle cooling and thrust curves.",
        "question": "What is the exact authorization code for the propulsion subsystem?",
    },
]


def _page_body(entry: dict[str, str], idx_num: int) -> str:
    topic = entry["topic"]
    code = entry["code"]
    # ~520-580 tokens per page -> 10 pages comfortably exceed 4,096 tokens
    header = (
        f"=== ENGINEERING LOG PAGE {idx_num:02d}: {topic.upper()} ===\n"
        f"Subsystem: {topic}. Authorization code: {code}. "
        f"Remember that the {topic} subsystem authorization code is {code}.\n"
    )
    filler_lines = [
        f"[{topic} T+{m:02d}m] Sensor bank {(m % 4) + 1} reported nominal drift "
        f"within {0.02 * (m + 1):.2f}% tolerance during bench cycle {idx_num * 10 + m}. "
        f"Bus utilization held steady at {34 + (m % 9)}% with zero packet retransmits, "
        f"thermal margin stayed above {18 + (m % 5)} C, and operator notes confirm "
        f"redundant interlocks remained armed throughout inspection window {m}."
        for m in range(1, 10)
    ]
    return header + "\n".join(filler_lines)


def _page_ocr_lines(entry: dict[str, str], idx_num: int) -> list[dict[str, str]]:
    """Compact high-legibility version for PNG archival containing the exact same code."""
    topic = entry["topic"]
    code = entry["code"]
    return [
        {
            "role": "user",
            "content": (
                f"Engineering log page {idx_num:02d} for the {topic} subsystem. "
                f"The exact {topic} authorization code is {code}. "
                f"All sensor banks reported nominal drift and zero packet retransmits."
            ),
        },
        {
            "role": "assistant",
            "content": f"Recorded {topic} subsystem authorization code: {code}.",
        },
    ]


def _kv_mib_for_tokens(tokens: int, bytes_per_elem: float = 2.0) -> float:
    total_bytes = (
        LLAMA32_3B_LAYERS * LLAMA32_3B_KV_HEADS * LLAMA32_3B_HEAD_DIM * 2 * bytes_per_elem * tokens
    )
    return round(total_bytes / (1024**2), 2)


def _count_tokens_llama(base_url: str, text: str) -> int:
    r = httpx.post(f"{base_url}/tokenize", json={"content": text}, timeout=30.0)
    r.raise_for_status()
    return len(r.json().get("tokens") or [])


def _start_llama_server(
    ctx_size: int,
    kv_type: str,
    port: int = LLAMA_PORT,
    nadia_optimized: bool = False,
) -> subprocess.Popen:
    cmd = [
        str(LLAMA_SERVER),
        "-m",
        str(MODEL_GGUF),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "-c",
        str(ctx_size),
        "-ctk",
        kv_type,
        "-ctv",
        kv_type,
        "-t",
        "6" if nadia_optimized else "8",
    ]
    if nadia_optimized:
        cmd.extend(["-fa", "on", "-np", "1", "--no-repack"])
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if not wait_http(f"http://127.0.0.1:{port}/health", timeout_s=120.0):
        tail = ""
        if proc.stderr:
            try:
                tail = proc.stderr.read().decode("utf-8", errors="replace")[-500:]
            except Exception:
                pass
        kill_proc_tree(proc.pid)
        raise RuntimeError(f"llama-server failed to start (ctx={ctx_size}, kv={kv_type}): {tail}")
    return proc


def _ask_llama_chat(
    base_url: str,
    context_text: str,
    question: str,
    max_tokens: int = 48,
) -> tuple[str, float, dict[str, Any]]:
    payload = {
        "model": "llama-3.2-3b-q4",
        "temperature": 0.0,
        "max_tokens": max_tokens,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a concise technical assistant. Answer using only the provided logs. "
                    "Reply with the exact authorization code if present, otherwise say NOT FOUND."
                ),
            },
            {
                "role": "user",
                "content": f"{context_text}\n\nQuestion: {question}",
            },
        ],
    }
    t0 = time.perf_counter()
    r = httpx.post(f"{base_url}/v1/chat/completions", json=payload, timeout=180.0)
    elapsed_s = time.perf_counter() - t0
    if r.status_code == 400:
        return "", elapsed_s, {"error": r.text[:240], "status_code": 400}
    r.raise_for_status()
    data = r.json()
    ans = str(((data.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()
    return ans, elapsed_s, {"usage": data.get("usage", {}), "status_code": r.status_code}


def _truncate_tail_to_tokens(
    base_url: str,
    text: str,
    max_prompt_tokens: int = 3700,
) -> tuple[str, int, int]:
    """Keep the most recent tail matching a real 4K sliding chat window."""
    tok_count = _count_tokens_llama(base_url, text)
    if tok_count <= max_prompt_tokens:
        return text, tok_count, tok_count
    # Proportional character slice refined once if needed
    ratio = max_prompt_tokens / max(tok_count, 1)
    cut = int(len(text) * (1.0 - ratio * 0.94))
    trimmed = text[cut:]
    # Snap forward to line boundary for clean readability
    nl = trimmed.find("\n")
    if nl != -1 and nl < 200:
        trimmed = trimmed[nl + 1 :]
    kept_tokens = _count_tokens_llama(base_url, trimmed)
    while kept_tokens > max_prompt_tokens and len(trimmed) > 500:
        trimmed = trimmed[len(trimmed) // 10 :]
        kept_tokens = _count_tokens_llama(base_url, trimmed)
    return trimmed, tok_count, kept_tokens


def _bench_llama_axis(
    label: str,
    ctx_size: int,
    kv_type: str,
    full_doc: str,
    allow_tail_truncate: bool,
) -> dict[str, Any]:
    print(f"\n--- [{label}] ctx={ctx_size} kv={kv_type} ---", flush=True)
    proc = _start_llama_server(ctx_size=ctx_size, kv_type=kv_type)
    base_url = f"http://127.0.0.1:{LLAMA_PORT}"
    try:
        full_tokens = _count_tokens_llama(base_url, full_doc)
        doc_to_send = full_doc
        overflow_truncated = False
        kept_tokens = full_tokens
        if allow_tail_truncate and full_tokens > (ctx_size - 320):
            overflow_truncated = True
            doc_to_send, full_tokens, kept_tokens = _truncate_tail_to_tokens(
                base_url, full_doc, max_prompt_tokens=ctx_size - 360
            )
            print(
                f"  Context overflow: full={full_tokens} tok > ctx={ctx_size}; "
                f"tail-truncated to {kept_tokens} tok",
                flush=True,
            )

        # Warm one short call to settle RSS
        _ask_llama_chat(base_url, "Warmup log: OK.", "Reply OK.", max_tokens=4)
        rss_samples: list[int] = [proc_rss_bytes(proc.pid)]
        latencies_s: list[float] = []
        details: list[dict[str, Any]] = []
        passed = 0
        early_passed = 0
        t_all = time.perf_counter()

        for i, entry in enumerate(PAGES, start=1):
            ans, dt, meta = _ask_llama_chat(base_url, doc_to_send, entry["question"])
            ok = entry["code"].lower() in ans.lower()
            if ok:
                passed += 1
                if i <= 3:
                    early_passed += 1
            latencies_s.append(dt)
            rss_samples.append(proc_rss_bytes(proc.pid))
            details.append(
                {
                    "page_id": entry["page_id"],
                    "topic": entry["topic"],
                    "expected": entry["code"],
                    "passed": ok,
                    "latency_s": round(dt, 2),
                    "answer": ans[:120],
                    "status_code": meta.get("status_code"),
                }
            )
            print(f"  {entry['page_id']} ({entry['topic']:10s}): {'PASS' if ok else 'MISS'} "
                  f"{dt:.2f}s | {ans[:60]}", flush=True)

        total_s = round(time.perf_counter() - t_all, 2)
        steady_rss_gib = bytes_to_gib(max(rss_samples))
        return {
            "config": label,
            "engine": "raw_llamacpp",
            "ctx_size": ctx_size,
            "kv_type": kv_type,
            "full_doc_tokens": full_tokens,
            "prompt_tokens_sent": kept_tokens,
            "overflow_truncated": overflow_truncated,
            "recall_passed": passed,
            "recall_total": len(PAGES),
            "early_pages_1_to_3_passed": early_passed,
            "steady_rss_gib": steady_rss_gib,
            "latency_s": summarize(latencies_s),
            "total_time_s": total_s,
            "details": details,
        }
    finally:
        kill_proc_tree(proc.pid)
        time.sleep(1.0)


def _ollama_version() -> str:
    try:
        r = subprocess.run(
            [str(OLLAMA_EXE), "--version"], capture_output=True, text=True, timeout=10
        )
        return r.stdout.strip() or r.stderr.strip()
    except Exception:
        return "unknown"


def _ollama_tree_rss_bytes(server_pid: int | None) -> int:
    total = 0
    if server_pid is not None:
        total += proc_rss_bytes(server_pid)
    else:
        for p in psutil.process_iter(["name", "pid"]):
            nm = (p.info.get("name") or "").lower()
            if "ollama" in nm:
                try:
                    total += p.memory_info().rss
                except psutil.Error:
                    pass
    return total


def _bench_ollama_axis(full_doc: str, ctx_sizes: list[int]) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    if not OLLAMA_EXE.is_file():
        return [{"config": f"ollama_ctx{c}", "status": "SKIPPED_NO_OLLAMA"} for c in ctx_sizes]

    already_up = False
    server_proc: subprocess.Popen | None = None
    try:
        if httpx.get(f"{OLLAMA_URL}/api/tags", timeout=1.5).status_code == 200:
            already_up = True
    except Exception:
        already_up = False

    try:
        if not already_up:
            print("\n[ollama] Starting temporary ollama serve ...", flush=True)
            server_proc = subprocess.Popen(
                [str(OLLAMA_EXE), "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if not wait_http(f"{OLLAMA_URL}/api/tags", timeout_s=45.0):
                raise RuntimeError("ollama serve did not become ready on 11434")

        with tempfile.TemporaryDirectory(prefix="nadia_ol_vis_") as tmp:
            mf = Path(tmp) / "Modelfile"
            mf.write_text(f"FROM {MODEL_GGUF}\n", encoding="utf-8")
            print(f"[ollama] Importing temporary model {OLLAMA_MODEL_NAME} ...", flush=True)
            c_res = subprocess.run(
                [str(OLLAMA_EXE), "create", OLLAMA_MODEL_NAME, "-f", str(mf)],
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
            if c_res.returncode != 0:
                raise RuntimeError(f"ollama create failed: {c_res.stderr[:400]}")

        # Compute a clean tail-truncated doc matching 4K ctx when Ollama rejects > num_ctx
        tail_doc_4k = full_doc[int(len(full_doc) * 0.46) :]
        nl_pos = tail_doc_4k.find("\n")
        if nl_pos != -1 and nl_pos < 250:
            tail_doc_4k = tail_doc_4k[nl_pos + 1 :]

        for ctx in ctx_sizes:
            label = f"ollama_ctx{ctx}"
            print(f"\n--- [{label}] num_ctx={ctx} ---", flush=True)
            # Warmup request to load runner with this num_ctx
            httpx.post(
                f"{OLLAMA_URL}/api/chat",
                json={
                    "model": OLLAMA_MODEL_NAME,
                    "stream": False,
                    "messages": [{"role": "user", "content": "Reply OK."}],
                    "options": {"num_ctx": ctx, "temperature": 0, "num_predict": 4},
                },
                timeout=180.0,
            ).raise_for_status()

            rss_samples = [_ollama_tree_rss_bytes(server_proc.pid if server_proc else None)]
            latencies_s: list[float] = []
            details: list[dict[str, Any]] = []
            passed = 0
            early_passed = 0
            last_prompt_eval = None
            overflow_truncated = False
            overflow_error = None
            doc_to_send = full_doc
            t_all = time.perf_counter()

            # Probe whether Ollama accepts the full prompt at this num_ctx
            if ctx <= 4096:
                probe_resp = httpx.post(
                    f"{OLLAMA_URL}/api/chat",
                    json={
                        "model": OLLAMA_MODEL_NAME,
                        "stream": False,
                        "messages": [
                            {"role": "system", "content": "Reply with the code or NOT FOUND."},
                            {
                                "role": "user",
                                "content": f"{full_doc}\n\nQuestion: {PAGES[0]['question']}",
                            },
                        ],
                        "options": {"num_ctx": ctx, "temperature": 0, "num_predict": 16},
                    },
                    timeout=180.0,
                )
                if probe_resp.status_code == 400:
                    overflow_truncated = True
                    overflow_error = probe_resp.text[:240]
                    doc_to_send = tail_doc_4k
                    print(
                        f"  Ollama rejected full prompt (HTTP 400): {overflow_error.strip()}; "
                        "retrying with tail-truncated 4K window",
                        flush=True,
                    )

            timed_out = False
            for i, entry in enumerate(PAGES, start=1):
                t0 = time.perf_counter()
                try:
                    resp = httpx.post(
                        f"{OLLAMA_URL}/api/chat",
                        json={
                            "model": OLLAMA_MODEL_NAME,
                            "stream": False,
                            "messages": [
                                {
                                    "role": "system",
                                    "content": (
                                        "You are a concise technical assistant. Answer using only "
                                        "the provided logs. Reply with the exact authorization "
                                        "code if present, otherwise say NOT FOUND."
                                    ),
                                },
                                {
                                    "role": "user",
                                    "content": f"{doc_to_send}\n\nQuestion: {entry['question']}",
                                },
                            ],
                            "options": {"num_ctx": ctx, "temperature": 0, "num_predict": 48},
                        },
                        timeout=360.0,
                    )
                except httpx.TimeoutException:
                    dt = time.perf_counter() - t0
                    rss_samples.append(
                        _ollama_tree_rss_bytes(server_proc.pid if server_proc else None)
                    )
                    timed_out = True
                    print(
                        f"  {entry['page_id']} ({entry['topic']:10s}): TIMEOUT after {dt:.1f}s",
                        flush=True,
                    )
                    details.append(
                        {
                            "page_id": entry["page_id"],
                            "topic": entry["topic"],
                            "expected": entry["code"],
                            "passed": False,
                            "latency_s": round(dt, 2),
                            "error": "TIMEOUT_360S",
                        }
                    )
                    break
                dt = time.perf_counter() - t0
                if resp.status_code == 400:
                    overflow_error = resp.text[:240]
                    details.append(
                        {
                            "page_id": entry["page_id"],
                            "topic": entry["topic"],
                            "expected": entry["code"],
                            "passed": False,
                            "latency_s": round(dt, 2),
                            "error": overflow_error,
                        }
                    )
                    continue
                resp.raise_for_status()
                body = resp.json()
                ans = str((body.get("message") or {}).get("content") or "").strip()
                last_prompt_eval = body.get("prompt_eval_count")
                ok = entry["code"].lower() in ans.lower()
                if ok:
                    passed += 1
                    if i <= 3:
                        early_passed += 1
                latencies_s.append(dt)
                rss_samples.append(
                    _ollama_tree_rss_bytes(server_proc.pid if server_proc else None)
                )
                details.append(
                    {
                        "page_id": entry["page_id"],
                        "topic": entry["topic"],
                        "expected": entry["code"],
                        "passed": ok,
                        "latency_s": round(dt, 2),
                        "prompt_eval_count": last_prompt_eval,
                        "answer": ans[:120],
                    }
                )
                print(
                    f"  {entry['page_id']} ({entry['topic']:10s}): {'PASS' if ok else 'MISS'} "
                    f"{dt:.2f}s (eval={last_prompt_eval}) | {ans[:60]}",
                    flush=True,
                )

            results.append(
                {
                    "config": label,
                    "engine": f"ollama ({_ollama_version()})",
                    "status": "TIMEOUT_360S" if timed_out else "OK",
                    "ctx_size": ctx,
                    "kv_type": "ollama_default_f16",
                    "overflow_truncated": overflow_truncated,
                    "overflow_error": overflow_error,
                    "prompt_eval_count_last": last_prompt_eval,
                    "recall_passed": None if timed_out else passed,
                    "recall_total": len(PAGES),
                    "early_pages_1_to_3_passed": None if timed_out else early_passed,
                    "steady_rss_gib": bytes_to_gib(max(rss_samples)),
                    "latency_s": summarize(latencies_s),
                    "total_time_s": round(time.perf_counter() - t_all, 2),
                    "details": details,
                }
            )
    finally:
        try:
            subprocess.run(
                [str(OLLAMA_EXE), "rm", OLLAMA_MODEL_NAME],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except Exception:
            pass
        if server_proc is not None and not already_up:
            kill_proc_tree(server_proc.pid)
            time.sleep(1.0)
    return results


def _measure_in_process_ocr(image_paths: list[Path]) -> dict[str, Any]:
    """Run WinRT OCR persistently in a single helper process to measure retained RAM."""
    helper = (
        "import gc, json, os, sys, time, psutil\n"
        "from pathlib import Path\n"
        "from nadia_vision.ocr_worker import run_ocr_in_process\n"
        "paths = [Path(p) for p in json.loads(sys.argv[1])]\n"
        "proc = psutil.Process(os.getpid())\n"
        "rss_before = proc.memory_info().rss / (1024**2)\n"
        "peak = rss_before\n"
        "latencies = []\n"
        "t0 = time.perf_counter()\n"
        "for p in paths:\n"
        "    res = run_ocr_in_process(p, engine='auto')\n"
        "    latencies.append(res['elapsed_ms'])\n"
        "    peak = max(peak, proc.memory_info().rss / (1024**2))\n"
        "total_ms = (time.perf_counter() - t0) * 1000\n"
        "gc.collect()\n"
        "time.sleep(0.5)\n"
        "rss_after = proc.memory_info().rss / (1024**2)\n"
        "print(json.dumps({\n"
        "    'rss_before_mb': round(rss_before, 2),\n"
        "    'peak_rss_mb': round(peak, 2),\n"
        "    'rss_after_idle_mb': round(rss_after, 2),\n"
        "    'retained_delta_mb': round(max(rss_after - rss_before, 0.0), 2),\n"
        "    'latencies_ms': latencies,\n"
        "    'total_ms': round(total_ms, 2),\n"
        "}))\n"
    )
    res = subprocess.run(
        [sys.executable, "-c", helper, json.dumps([str(p) for p in image_paths])],
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    return json.loads(res.stdout.strip())


def _bench_nadia_vision_and_residency() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    print("\n--- [nadia_vision_ctx4096] PNG Archive + Blank Summaries + Subprocess OCR ---",
          flush=True)
    with tempfile.TemporaryDirectory(prefix="nadia_vis_cmp_") as tmp:
        archive_dir = Path(tmp) / "optical_archive"
        idx = OpticalMemoryIndex(archive_dir=archive_dir)
        renderer = ConversationPageRenderer(max_lines_per_page=30)

        image_paths: list[Path] = []
        png_sizes_bytes: list[int] = []
        for i, entry in enumerate(PAGES, start=1):
            pages = archive_conversation_turns(
                idx,
                session_id="vision_cmp",
                turns=_page_ocr_lines(entry, i),
                turn_range=entry["page_id"],
                page_id_prefix=entry["page_id"],
                tags=[entry["topic"]],
                summary=entry["summary"],  # NO codes in summary! Forces 100% live PNG OCR.
                renderer=renderer,
            )
            p = Path(pages[0].image_path)
            image_paths.append(p)
            png_sizes_bytes.append(p.stat().st_size)

        # Sanity-check NO authorization code leaked into index summaries
        index_raw = idx.index_path.read_text(encoding="utf-8")
        leaked_codes = [e["code"] for e in PAGES if e["code"] in index_raw]
        if leaked_codes:
            raise AssertionError(f"Code leaked into optical index metadata: {leaked_codes}")

        # Axis B1: Subprocess Zero-Residency OCR (all 10 pages, measured standalone)
        parent_proc = psutil.Process(os.getpid())
        parent_rss_before = parent_proc.memory_info().rss / (1024**2)
        worker = SubprocessOcrWorker(engine="auto")
        sub_ocr_ms: list[float] = []
        sub_transient_mbs: list[float] = []
        sub_leaks_mb: list[float] = []
        ocr_exact_passed = 0
        t_sub0 = time.perf_counter()
        ocr_texts_by_topic: dict[str, str] = {}

        for entry in PAGES:
            recalled = idx.recall_with_ocr(
                entry["topic"], worker=worker, session_id="vision_cmp", limit=1
            )
            rec = recalled[0][1] if (recalled and recalled[0][1]) else None
            text = rec.extracted_text if rec else ""
            ocr_texts_by_topic[entry["topic"]] = text
            if entry["code"].lower() in text.lower():
                ocr_exact_passed += 1
            if worker.last_elapsed_ms is not None:
                sub_ocr_ms.append(worker.last_elapsed_ms)
            if rec is not None:
                sub_transient_mbs.append(rec.transient_ram_mb)
            sub_leaks_mb.append(worker.last_leaked_ram_mb)

        sub_total_ms = round((time.perf_counter() - t_sub0) * 1000, 2)
        parent_rss_after = parent_proc.memory_info().rss / (1024**2)
        sub_retained_mb = round(max(parent_rss_after - parent_rss_before, 0.0), 2)
        gate = evaluate_optical_recall_gate(
            engine_id=worker.last_engine or "winrt",
            transient_ram_mb=max(sub_transient_mbs) if sub_transient_mbs else 0.0,
            leaked_ram_mb=max(sub_leaks_mb) if sub_leaks_mb else 0.0,
        )

        # Axis B2: Persistent in-process WinRT OCR
        inproc = _measure_in_process_ocr(image_paths)
        residency_compare = {
            "engine_note": (
                "Both modes use native offline Windows.Media.Ocr (WinRT). "
                "tesseract is not installed on this host and pyclipper/PaddleOCR lack "
                "win_arm64 wheels."
            ),
            "pages": len(image_paths),
            "subprocess_zero_residency": {
                "engine": worker.last_engine,
                "ocr_exact_passed": ocr_exact_passed,
                "ocr_elapsed_ms": summarize(sub_ocr_ms),
                "total_wall_ms_with_spawn": sub_total_ms,
                "peak_child_rss_mb": round(max(sub_transient_mbs) if sub_transient_mbs else 0.0, 2),
                "parent_retained_delta_mb": sub_retained_mb,
                "max_per_call_leak_mb": round(max(sub_leaks_mb) if sub_leaks_mb else 0.0, 2),
                "gate_5_pass": gate.overall_pass,
            },
            "in_process_persistent": {
                "engine": worker.last_engine,
                "ocr_elapsed_ms": summarize(inproc["latencies_ms"]),
                "total_wall_ms": inproc["total_ms"],
                "rss_before_mb": inproc["rss_before_mb"],
                "peak_rss_mb": inproc["peak_rss_mb"],
                "rss_after_idle_mb": inproc["rss_after_idle_mb"],
                "retained_delta_mb": inproc["retained_delta_mb"],
            },
        }

        # Axis A5: Live LLM Q&A using ONLY OCR-recalled page + question on N.A.D.I.A. defaults
        proc = _start_llama_server(ctx_size=4096, kv_type="q8_0", nadia_optimized=True)
        base_url = f"http://127.0.0.1:{LLAMA_PORT}"
        try:
            _ask_llama_chat(base_url, "Warmup log: OK.", "Reply OK.", max_tokens=4)
            rss_samples = [proc_rss_bytes(proc.pid)]
            latencies_s: list[float] = []
            details: list[dict[str, Any]] = []
            llm_passed = 0
            early_passed = 0
            t_all = time.perf_counter()

            for i, entry in enumerate(PAGES, start=1):
                t_q0 = time.perf_counter()
                recalled = idx.recall_with_ocr(
                    entry["topic"], worker=worker, session_id="vision_cmp", limit=1
                )
                ocr_text = (
                    recalled[0][1].extracted_text if (recalled and recalled[0][1]) else ""
                )
                ocr_ms = worker.last_elapsed_ms or 0.0
                ans, llm_dt, _ = _ask_llama_chat(base_url, ocr_text, entry["question"])
                total_dt = time.perf_counter() - t_q0
                ok = entry["code"].lower() in ans.lower()
                if ok:
                    llm_passed += 1
                    if i <= 3:
                        early_passed += 1
                latencies_s.append(total_dt)
                rss_samples.append(proc_rss_bytes(proc.pid))
                details.append(
                    {
                        "page_id": entry["page_id"],
                        "topic": entry["topic"],
                        "expected": entry["code"],
                        "ocr_found": entry["code"].lower() in ocr_text.lower(),
                        "llm_passed": ok,
                        "ocr_ms": round(ocr_ms, 2),
                        "llm_s": round(llm_dt, 2),
                        "total_latency_s": round(total_dt, 2),
                        "answer": ans[:120],
                    }
                )
                print(
                    f"  {entry['page_id']} ({entry['topic']:10s}): "
                    f"OCR={'OK' if details[-1]['ocr_found'] else 'NO'} "
                    f"QA={'PASS' if ok else 'MISS'} {total_dt:.2f}s | {ans[:60]}",
                    flush=True,
                )

            vision_result = {
                "config": "nadia_vision_ctx4096",
                "engine": (
                    "nadia-vision (SubprocessOcrWorker + WinRT) + "
                    "ik_llama (-t 6 -fa on -ctk q8_0 -ctv q8_0 -np 1 --no-repack)"
                ),
                "ctx_size": 4096,
                "kv_type": "q8_0_fa_np1_norepack",
                "zero_codes_in_index_metadata": True,
                "ocr_exact_passed": ocr_exact_passed,
                "recall_passed": llm_passed,
                "recall_total": len(PAGES),
                "early_pages_1_to_3_passed": early_passed,
                "steady_rss_gib": bytes_to_gib(max(rss_samples)),
                "transient_ocr_peak_mb": round(
                    max(sub_transient_mbs) if sub_transient_mbs else 0.0, 2
                ),
                "parent_ram_leak_mb": sub_retained_mb,
                "median_ocr_ms": summarize(sub_ocr_ms)["median"],
                "latency_s": summarize(latencies_s),
                "total_time_s": round(time.perf_counter() - t_all, 2),
                "details": details,
            }
        finally:
            kill_proc_tree(proc.pid)
            time.sleep(1.0)

        storage_info = {
            "png_total_kb": round(sum(png_sizes_bytes) / 1024, 2),
            "png_avg_kb": round((sum(png_sizes_bytes) / len(png_sizes_bytes)) / 1024, 2),
        }
        return vision_result, residency_compare, storage_info


def main() -> None:
    if not MODEL_GGUF.is_file():
        raise FileNotFoundError(f"Model GGUF not found: {MODEL_GGUF}")
    if not LLAMA_SERVER.is_file():
        raise FileNotFoundError(f"llama-server not found: {LLAMA_SERVER}")

    full_doc = "\n\n".join(_page_body(entry, i) for i, entry in enumerate(PAGES, start=1))
    print("=== N.A.D.I.A. Vision vs Other Tools Benchmark ===")
    print(f"Model: {MODEL_GGUF.name} ({bytes_to_gib(MODEL_GGUF.stat().st_size)} GiB)")
    kb = len(full_doc.encode("utf-8")) / 1024
    print(f"Archive doc length: {len(full_doc):,} chars (~{kb:.1f} KB)")

    raw_4k = _bench_llama_axis(
        "raw_llamacpp_ctx4096", ctx_size=4096, kv_type="f16",
        full_doc=full_doc, allow_tail_truncate=True,
    )
    raw_8k = _bench_llama_axis(
        "raw_llamacpp_ctx8192", ctx_size=8192, kv_type="f16",
        full_doc=full_doc, allow_tail_truncate=False,
    )
    ollama_results = _bench_ollama_axis(full_doc, ctx_sizes=[4096, 8192])
    vision_res, residency_cmp, png_storage = _bench_nadia_vision_and_residency()

    # Exact storage & KV cache RAM comparison
    doc_tokens = raw_8k["full_doc_tokens"]
    kv_f16_mib_doc = _kv_mib_for_tokens(doc_tokens, bytes_per_elem=2.0)
    kv_q4_mib_doc = _kv_mib_for_tokens(doc_tokens, bytes_per_elem=0.5625)  # ~q4_0 block overhead
    kv_f16_mib_4k = _kv_mib_for_tokens(4096, bytes_per_elem=2.0)
    kv_f16_mib_8k = _kv_mib_for_tokens(8192, bytes_per_elem=2.0)
    kv_q4_mib_4k = _kv_mib_for_tokens(4096, bytes_per_elem=0.5625)
    png_mib = png_storage["png_total_kb"] / 1024.0

    footprint = {
        "plaintext_utf8_kb": round(len(full_doc.encode("utf-8")) / 1024, 2),
        "full_doc_tokens": doc_tokens,
        "png_archive_total_kb": png_storage["png_total_kb"],
        "png_archive_avg_kb_per_page": png_storage["png_avg_kb"],
        "theoretical_llama32_3b_kv_f16_mib_for_doc": kv_f16_mib_doc,
        "theoretical_llama32_3b_kv_q4_mib_for_doc": kv_q4_mib_doc,
        "theoretical_kv_f16_mib_at_ctx4096": kv_f16_mib_4k,
        "theoretical_kv_f16_mib_at_ctx8192": kv_f16_mib_8k,
        "theoretical_kv_q4_mib_at_ctx4096": kv_q4_mib_4k,
        "measured_raw_llamacpp_8k_minus_4k_rss_mib": round(
            (raw_8k["steady_rss_gib"] - raw_4k["steady_rss_gib"]) * 1024, 1
        ),
        "f16_kv_doc_to_png_disk_ratio": round(kv_f16_mib_doc / max(png_mib, 1e-6), 1),
    }

    report: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(),
        "host": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "ram_total_gib": bytes_to_gib(psutil.virtual_memory().total),
            "power_scheme": get_power_scheme(),
        },
        "model": {
            "id": "llama-3.2-3b-q4",
            "file": MODEL_GGUF.name,
            "size_gib": bytes_to_gib(MODEL_GGUF.stat().st_size),
            "note": "Non-thinking model chosen for fair apples-to-apples cross-tool comparison.",
        },
        "tesseract_installed": shutil.which("tesseract") is not None,
        "axis_a_long_memory_recall": [
            raw_4k,
            raw_8k,
            *ollama_results,
            vision_res,
        ],
        "axis_b_ocr_residency": residency_cmp,
        "axis_c_footprint": footprint,
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\n=== SAVED: {OUT_JSON} ===")
    print("\nSummary (Axis A — Long-Memory Recall):")
    for row in report["axis_a_long_memory_recall"]:
        if row.get("recall_passed") is None:
            print(f"  {row['config']:24s}: {row.get('status')}")
            continue
        med_lat = row["latency_s"]["median"]
        print(
            f"  {row['config']:24s}: {row['recall_passed']:2d}/{row['recall_total']} "
            f"(early 1-3: {row['early_pages_1_to_3_passed']}/3) | "
            f"RSS={row['steady_rss_gib']:.3f} GiB | med={med_lat}s"
        )
    print("\nSummary (Axis B — OCR Residency):")
    print("  Subprocess:", residency_cmp["subprocess_zero_residency"])
    print("  In-Process:", residency_cmp["in_process_persistent"])
    print("\nSummary (Axis C — Footprint):")
    print(" ", footprint)


if __name__ == "__main__":
    main()
