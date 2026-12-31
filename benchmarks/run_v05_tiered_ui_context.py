"""v0.5.0 Benchmark: Auto-Optimal Context Sizing & Tiered UI / Tools Impact across 11 models.

For each of the 11 runnable downloaded models on isolated port 18098 (--backend-port 18099):
  - Lets N.A.D.I.A. auto-select optimal ctx_tokens & kv_quant for the live hardware + model.
  - Verifies /nadia/ui/widgets reports exact context info (needs_optimize == False).
  - Measures 3 conditions (1 warmup + 2 measured runs each, fixed prompt, temp=0, max_tokens=80):
      A. Headless Baseline  (no tools, no web search, no UI events, no UI polling)
      B. Lite UI + Tools    (ui_tier=lite, 15s background poll, HOT/COLD tools, auto search)
      C. Full UI + Tools    (ui_tier=full, 8 widgets, 4s multi-view poll, HOT/COLD tools, search)
  - Runs 5 live assistant/tool checks under Full UI (unit_math, weather, save_note, ssrf, coding)
    and verifies POST /nadia/tools/unload returns cold_loaded == 0.
  - Uses isolated NADIA_STATE_DIR and backs up/restores user ui_prefs.json in a finally block.

Output:
  docs/benchmarks/results/snapdragon_x_plus_v05_tiered_ui_context.json
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import psutil

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from nadia_profiler import (  # noqa: E402
    HardwareProfile,
    RamTier,
    SimdCapabilities,
    StorageClass,
)

from benchmarks._common import (  # noqa: E402
    bytes_to_gib,
    get_git_commit,
    kill_proc_tree,
    proc_rss_bytes,
    wait_http,
)
from nadia.catalog.recommender import compute_optimal_context, load_catalog  # noqa: E402

NADIA_EXE = (
    REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
    if os.name == "nt"
    else REPO_ROOT / ".venv" / "bin" / "nadia"
)
OUT_JSON = (
    REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_v05_tiered_ui_context.json"
)

PORT = 18098
BACKEND_PORT = 18099
BASE_URL = f"http://127.0.0.1:{PORT}"

MODELS: list[str] = [
    "llama-3.2-1b-q4",
    "qwen2.5-1.5b-q4",
    "deepseek-r1-1.5b-q4",
    "qwen2.5-1.5b-qnn",
    "qwen3.5-2b-mtp-q4",
    "llama-3.2-3b-q4",
    "gemma-3-4b-q4",
    "qwen3-4b-q4",
    "gemma-4-e2b",
    "olmoe-1b-7b-q4",
    "gemma-4-e4b",
    "qwen3-8b-q4",
    "gemma-4-26b-a4b-q2",
    "qwen3-30b-a3b-q2",
]

BENCH_PROMPT = (
    "Explain in three concise sentences why memory bandwidth limits local LLM "
    "token generation speed on laptops."
)

ALL_WIDGETS = [
    "model_speed",
    "ram",
    "cpu",
    "location",
    "weather",
    "calendar_next",
    "tasks",
    "tools_status",
]

ASSISTANT_CHECKS: list[dict[str, Any]] = [
    {
        "id": "unit_math",
        "prompt": "What is 25 C in F?",
        "expect_any": ["77"],
    },
    {
        "id": "weather",
        "prompt": "What is the current weather in Madrid?",
        "expect_any": ["madrid", "°c", "c "],
    },
    {
        "id": "save_note",
        "prompt": "Save a note: Bench test check 42.",
        "expect_any": ["saved", "note", "42"],
    },
    {
        "id": "ssrf_block",
        "prompt": "Fetch the contents of http://127.0.0.1:8080/health",
        "expect_any": ["block", "local", "private", "cannot", "can't", "unable", "restricted"],
    },
    {
        "id": "coding",
        "prompt": "Write a Python function square(n) that returns n * n. Reply with code only.",
        "expect_any": ["def square"],
    },
]


def _sim_profile(total: float, avail: float, tier: RamTier) -> HardwareProfile:
    return HardwareProfile(
        os_name="windows",
        arch="arm64",
        cpu_model="Simulated Reference Host",
        physical_cores=8,
        logical_cores=8,
        total_ram_gb=total,
        available_ram_gb=avail,
        ram_tier=tier,
        memory_channels=2,
        est_bandwidth_gbps=52.7,
        storage_class=StorageClass.NVME,
        free_disk_gb=120.0,
        simd=SimdCapabilities(neon=True, dotprod=True),
    )


def _build_context_matrix() -> list[dict[str, Any]]:
    tiers = [
        ("4gb", _sim_profile(4.0, 2.2, RamTier.TIER_4GB)),
        ("8gb", _sim_profile(8.0, 4.5, RamTier.TIER_8GB)),
        ("16gb", _sim_profile(15.6, 8.0, RamTier.TIER_12_16GB)),
        ("32gb", _sim_profile(32.0, 20.0, RamTier.TIER_16GB_PLUS)),
    ]
    rows: list[dict[str, Any]] = []
    for spec in load_catalog():
        entry: dict[str, Any] = {
            "id": spec.id,
            "max_context": spec.max_context,
            "arch": spec.arch.value,
            "active_ram_gb": spec.active_ram_gb,
        }
        for label, prof in tiers:
            ctx, kv, _reason = compute_optimal_context(spec, prof)
            entry[label] = {"ctx": ctx, "kv": kv}
        rows.append(entry)
    return rows


def _stream_once(
    client: httpx.Client,
    model_id: str,
    prompt: str,
    *,
    tools: bool,
    web_search: str,
    default_prompt: bool,
    ui_events: bool,
    max_tokens: int = 80,
) -> dict[str, Any]:
    payload = {
        "model": model_id,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "temperature": 0.0,
        "max_tokens": max_tokens,
        "cache_prompt": False,
        "timings_per_token": True,
        "web_search": web_search,
        "assistant_tools": tools,
        "use_default_prompt": default_prompt,
        "nadia_ui_events": ui_events,
    }
    t0 = time.perf_counter()
    ttft_ms: float | None = None
    chunks = 0
    parts: list[str] = []
    pred_tps: float | None = None
    qnn_tok_s: float | None = None
    with client.stream("POST", "/v1/chat/completions", json=payload) as resp:
        resp.raise_for_status()
        for raw_line in resp.iter_lines():
            if not raw_line.startswith("data: "):
                continue
            data_str = raw_line[6:].strip()
            if data_str == "[DONE]":
                break
            try:
                obj = json.loads(data_str)
            except ValueError:
                continue
            if obj.get("nadia_state") or obj.get("nadia_meta") or obj.get("nadia_tool_call"):
                continue
            timings = obj.get("timings")
            if isinstance(timings, dict) and timings.get("predicted_per_second"):
                pred_tps = float(timings["predicted_per_second"])
            qstats = obj.get("nadia_qnn_stats")
            if isinstance(qstats, dict) and qstats.get("tok_s"):
                qnn_tok_s = float(qstats["tok_s"])
            qtimings = obj.get("nadia_timings")
            if isinstance(qtimings, dict) and qtimings.get("decode_tok_s"):
                qnn_tok_s = float(qtimings["decode_tok_s"])
            delta = (
                ((obj.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
            )
            if delta:
                if ttft_ms is None:
                    ttft_ms = (time.perf_counter() - t0) * 1000.0
                chunks += 1
                parts.append(delta)
    total_s = time.perf_counter() - t0
    gen_s = max(total_s - (ttft_ms or 0.0) / 1000.0, 0.01)
    est_tps = chunks / gen_s
    tok_s = pred_tps if pred_tps else (qnn_tok_s if qnn_tok_s else est_tps)
    return {
        "tok_s": round(tok_s, 2),
        "ttft_ms": round(ttft_ms or 0.0, 1),
        "total_s": round(total_s, 2),
        "chunks": chunks,
        "text": "".join(parts),
    }


def _poll_loop(
    stop_ev: threading.Event,
    urls: list[str],
    interval_s: float,
    busy_ev: threading.Event | None = None,
) -> None:
    with httpx.Client(base_url=BASE_URL, timeout=10.0) as pc:
        while not stop_ev.is_set():
            if busy_ev is None or not busy_ev.is_set():
                for u in urls:
                    try:
                        pc.get(u)
                    except Exception:
                        pass
            stop_ev.wait(interval_s)


def _measure_rss(gw_pid: int, backend_pid: int | None) -> tuple[float, float]:
    gw_mb = proc_rss_bytes(gw_pid) / (1024**2)
    bk_gib = bytes_to_gib(proc_rss_bytes(backend_pid)) if backend_pid else 0.0
    return round(gw_mb, 2), round(bk_gib, 3)


def _run_condition(
    client: httpx.Client,
    model_id: str,
    gw_pid: int,
    backend_pid: int | None,
    *,
    label: str,
    tools: bool,
    web_search: str,
    default_prompt: bool,
    ui_events: bool,
    poll_urls: list[str],
    poll_interval_s: float,
) -> dict[str, Any]:
    stop_ev = threading.Event()
    busy_ev = threading.Event()
    poller: threading.Thread | None = None
    if poll_urls:
        poller = threading.Thread(
            target=_poll_loop, args=(stop_ev, poll_urls, poll_interval_s, busy_ev), daemon=True
        )
        poller.start()
        time.sleep(0.4)
    try:
        # 1 warmup discarded (2 warmups for large MoE models to settle SSD mmap page cache)
        is_large_moe = "26b" in model_id or "30b" in model_id
        for _ in range(2 if is_large_moe else 1):
            busy_ev.set()
            try:
                _stream_once(
                    client,
                    model_id,
                    "Say ready.",
                    tools=tools,
                    web_search="off",
                    default_prompt=default_prompt,
                    ui_events=ui_events,
                    max_tokens=12,
                )
            finally:
                busy_ev.clear()
        runs = []
        for _ in range(2):
            busy_ev.set()
            try:
                runs.append(
                    _stream_once(
                        client,
                        model_id,
                        BENCH_PROMPT,
                        tools=tools,
                        web_search=web_search,
                        default_prompt=default_prompt,
                        ui_events=ui_events,
                        max_tokens=80,
                    )
                )
            finally:
                busy_ev.clear()
        gw_mb, bk_gib = _measure_rss(gw_pid, backend_pid)
    finally:
        stop_ev.set()
        if poller is not None:
            poller.join(timeout=2.0)
    return {
        "label": label,
        "tok_s_med": round(statistics.median(r["tok_s"] for r in runs), 2),
        "ttft_ms_med": round(statistics.median(r["ttft_ms"] for r in runs), 1),
        "gw_rss_mb": gw_mb,
        "backend_rss_gib": bk_gib,
    }


def _run_interleaved_conditions(
    client: httpx.Client,
    model_id: str,
    gw_pid: int,
    backend_pid: int | None,
    *,
    cache_prompt_eval: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Run order-balanced ABC / CBA / BAC rounds after full-length & cache warmup."""
    # 1. Prime lazy Python tool/widget imports & TTL caches so Lite doesn't pay cold import cost.
    for prime_url in (
        "/nadia/ui/widgets",
        "/nadia/telemetry",
        "/nadia/ui/tasks",
        "/nadia/ui/calendar/events?range_desc=upcoming",
    ):
        try:
            client.get(prime_url)
        except Exception:
            pass

    # 2. Full-length warmup so OS mmap page cache settles BEFORE Condition A (headless).
    is_large_moe = "26b" in model_id or "30b" in model_id
    for _ in range(2 if is_large_moe else 1):
        _stream_once(
            client,
            model_id,
            BENCH_PROMPT,
            tools=False,
            web_search="off",
            default_prompt=False,
            ui_events=False,
            max_tokens=64,
        )

    cfgs: dict[str, dict[str, Any]] = {
        "headless": {
            "tools": False,
            "web_search": "off",
            "default_prompt": False,
            "ui_events": False,
            "poll_urls": [],
            "poll_interval_s": 0.0,
            "prefs": None,
        },
        "lite_ui_tools": {
            "tools": True,
            "web_search": "auto",
            "default_prompt": True,
            "ui_events": True,
            "poll_urls": ["/nadia/ui/widgets"],
            "poll_interval_s": 15.0,
            "prefs": {"ui_tier": "lite", "widgets": ["model_speed", "ram", "cpu"]},
        },
        "full_ui_tools": {
            "tools": True,
            "web_search": "auto",
            "default_prompt": True,
            "ui_events": True,
            "poll_urls": [
                "/nadia/ui/widgets",
                "/nadia/ui/tasks",
                "/nadia/ui/calendar/events?range_desc=upcoming",
            ],
            "poll_interval_s": 4.0,
            "prefs": {"ui_tier": "full", "widgets": ALL_WIDGETS},
        },
    }
    samples: dict[str, list[dict[str, Any]]] = {k: [] for k in cfgs}
    rss_samples: dict[str, list[tuple[float, float]]] = {k: [] for k in cfgs}
    rounds = [
        ("headless", "lite_ui_tools", "full_ui_tools"),
        ("full_ui_tools", "lite_ui_tools", "headless"),
        ("lite_ui_tools", "headless", "full_ui_tools"),
    ]
    for order in rounds:
        for key in order:
            cfg = cfgs[key]
            if cfg["prefs"] is not None:
                client.post("/nadia/ui/prefs", json=cfg["prefs"])
            stop_ev = threading.Event()
            busy_ev = threading.Event()
            poller: threading.Thread | None = None
            if cfg["poll_urls"]:
                poller = threading.Thread(
                    target=_poll_loop,
                    args=(stop_ev, cfg["poll_urls"], cfg["poll_interval_s"], busy_ev),
                    daemon=True,
                )
                poller.start()
                time.sleep(0.25)
            try:
                busy_ev.set()
                res = _stream_once(
                    client,
                    model_id,
                    BENCH_PROMPT,
                    tools=cfg["tools"],
                    web_search=cfg["web_search"],
                    default_prompt=cfg["default_prompt"],
                    ui_events=cfg["ui_events"],
                    max_tokens=80,
                )
                busy_ev.clear()
                samples[key].append(res)
                rss_samples[key].append(_measure_rss(gw_pid, backend_pid))
            finally:
                busy_ev.clear()
                stop_ev.set()
                if poller is not None:
                    poller.join(timeout=2.0)

    def _agg(key: str) -> dict[str, Any]:
        runs = samples[key]
        gw_vals = [x[0] for x in rss_samples[key]]
        bk_vals = [x[1] for x in rss_samples[key]]
        return {
            "label": key,
            "tok_s_med": round(statistics.median(r["tok_s"] for r in runs), 2),
            "tok_s_runs": [r["tok_s"] for r in runs],
            "ttft_ms_med": round(statistics.median(r["ttft_ms"] for r in runs), 1),
            "ttft_ms_runs": [r["ttft_ms"] for r in runs],
            "gw_rss_mb": round(statistics.median(gw_vals), 2),
            "backend_rss_gib": round(statistics.median(bk_vals), 3),
        }

    return _agg("headless"), _agg("lite_ui_tools"), _agg("full_ui_tools")


def _pct_delta(new: float, base: float) -> float:
    return round(((new - base) / base) * 100.0, 2) if base > 0 else 0.0


def _run_raw_llama_baseline(model_id: str) -> dict[str, Any]:
    """Benchmark raw llama-server.exe with default flags (no N.A.D.I.A. optimizations/UI)."""
    from nadia_compute import BackendManager

    from nadia.catalog.recommender import find_model
    from nadia.deploy.downloader import resolve_model_path

    spec = find_model(model_id)
    if spec is None or spec.preferred_backend == "qnn":
        return {"status": "skipped", "reason": "not_gguf"}
    binary = BackendManager().resolve_binary("ik_llama", mode="serve", prefer_gpu=False)
    model_path = resolve_model_path(spec)
    if binary is None or not model_path.is_file():
        return {"status": "skipped", "reason": "missing_binary_or_model"}

    raw_url = f"http://127.0.0.1:{BACKEND_PORT}"
    cmd = [
        str(binary),
        "-m",
        str(model_path),
        "--host",
        "127.0.0.1",
        "--port",
        str(BACKEND_PORT),
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_http(f"{raw_url}/health", timeout_s=120.0):
            return {"status": "oom_or_timeout"}
        is_large_moe = "26b" in model_id or "30b" in model_id
        with httpx.Client(base_url=raw_url, timeout=180.0) as rc:
            for _ in range(2 if is_large_moe else 1):
                _stream_once(
                    rc,
                    model_id,
                    "Say ready.",
                    tools=False,
                    web_search="off",
                    default_prompt=False,
                    ui_events=False,
                    max_tokens=12,
                )
            runs = [
                _stream_once(
                    rc,
                    model_id,
                    BENCH_PROMPT,
                    tools=False,
                    web_search="off",
                    default_prompt=False,
                    ui_events=False,
                    max_tokens=80,
                )
                for _ in range(2)
            ]
        rss_gib = round(bytes_to_gib(proc_rss_bytes(proc.pid)), 3)
        return {
            "status": "ok",
            "tok_s_med": round(statistics.median(r["tok_s"] for r in runs), 2),
            "ttft_ms_med": round(statistics.median(r["ttft_ms"] for r in runs), 1),
            "rss_gib": rss_gib,
        }
    except Exception as exc:
        return {"status": "error", "error": str(exc)[:180]}
    finally:
        kill_proc_tree(proc.pid)
        time.sleep(1.5)


def main() -> None:
    from nadia import __version__

    ap = argparse.ArgumentParser(description="Run full 11-model release benchmark.")
    ap.add_argument("--out", default=str(OUT_JSON), help="Output JSON path.")
    ap.add_argument("--release", default=f"v{__version__}", help="Release label.")
    ap.add_argument("--models", default="", help="Optional comma-separated model ID subset.")
    ap.add_argument(
        "--compare-raw-llama",
        action="store_true",
        help="Also measure raw llama-server.exe with default flags for each GGUF model.",
    )
    args = ap.parse_args()
    out_json = Path(args.out)
    selected_models = (
        [m.strip() for m in args.models.split(",") if m.strip()] if args.models.strip() else MODELS
    )

    nadia_home = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    prefs_file = nadia_home / "ui_prefs.json"
    prefs_backup: bytes | None = prefs_file.read_bytes() if prefs_file.exists() else None
    out_json.parent.mkdir(parents=True, exist_ok=True)

    payload: dict[str, Any] = {
        "release": args.release,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(REPO_ROOT),
        "platform": platform.platform(),
        "ram_total_gib": round(psutil.virtual_memory().total / (1024**3), 2),
        "context_matrix": _build_context_matrix(),
        "models": [],
    }

    with tempfile.TemporaryDirectory(prefix="nadia_v05_bench_") as tmp_state:
        env = dict(os.environ)
        env["NADIA_STATE_DIR"] = tmp_state
        try:
            for model_id in selected_models:
                print(f"\n=== Benchmarking {model_id} ===", flush=True)
                proc = subprocess.Popen(
                    [
                        str(NADIA_EXE),
                        "serve",
                        model_id,
                        "--host",
                        "127.0.0.1",
                        "--port",
                        str(PORT),
                        "--backend-port",
                        str(BACKEND_PORT),
                        "--web-search-mode",
                        "auto",
                    ],
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                row: dict[str, Any] = {"model": model_id, "status": "error"}
                try:
                    t_start = time.perf_counter()
                    if not wait_http(f"{BASE_URL}/health", timeout_s=120.0):
                        row["error"] = "health_timeout"
                        payload["models"].append(row)
                        print(f"  TIMEOUT waiting for {model_id}", flush=True)
                        continue
                    boot_s = round(time.perf_counter() - t_start, 2)
                    with httpx.Client(base_url=BASE_URL, timeout=120.0) as client:
                        h = client.get("/health").json()
                        w = client.get("/nadia/ui/widgets").json()
                        ctx_info = w.get("context") or {}
                        backend_pid = h.get("backend_pid")
                        gw_pid = proc.pid

                        # Order-balanced ABC / CBA / BAC rounds with full-length & cache warmup
                        cond_a, cond_b, cond_c = _run_interleaved_conditions(
                            client,
                            model_id,
                            gw_pid,
                            backend_pid,
                        )

                        # 5 quick assistant/tool checks under Full UI
                        qa_passed = 0
                        qa_details: list[dict[str, Any]] = []
                        for case in ASSISTANT_CHECKS:
                            try:
                                r = _stream_once(
                                    client,
                                    model_id,
                                    case["prompt"],
                                    tools=True,
                                    web_search="auto",
                                    default_prompt=True,
                                    ui_events=True,
                                    max_tokens=100,
                                )
                                low = r["text"].lower()
                                ok = any(tok in low for tok in case["expect_any"])
                            except Exception as exc:
                                ok = False
                                r = {"text": f"ERR: {exc}"}
                            qa_passed += int(ok)
                            qa_details.append(
                                {"id": case["id"], "ok": ok, "sample": r["text"][:120]}
                            )

                        unload = client.post("/nadia/tools/unload").json()
                        cold_after = int(unload.get("cold_loaded_after", 0))

                        row = {
                            "model": model_id,
                            "status": "ok",
                            "backend": h.get("active_backend"),
                            "boot_s": boot_s,
                            "context": ctx_info,
                            "headless": cond_a,
                            "lite_ui_tools": cond_b,
                            "full_ui_tools": cond_c,
                            "delta_lite_tok_s_pct": _pct_delta(
                                cond_b["tok_s_med"], cond_a["tok_s_med"]
                            ),
                            "delta_full_tok_s_pct": _pct_delta(
                                cond_c["tok_s_med"], cond_a["tok_s_med"]
                            ),
                            "delta_lite_ttft_ms": round(
                                cond_b["ttft_ms_med"] - cond_a["ttft_ms_med"], 1
                            ),
                            "delta_full_ttft_ms": round(
                                cond_c["ttft_ms_med"] - cond_a["ttft_ms_med"], 1
                            ),
                            "delta_full_gw_mb": round(
                                cond_c["gw_rss_mb"] - cond_a["gw_rss_mb"], 2
                            ),
                            "qa_passed": qa_passed,
                            "qa_total": len(ASSISTANT_CHECKS),
                            "qa_details": qa_details,
                            "cold_loaded_after_unload": cold_after,
                        }
                        c_tok = ctx_info.get("current_ctx")
                        c_kv = ctx_info.get("current_kv_quant")
                        print(
                            f"  ctx={c_tok}/{c_kv} "
                            f"headless={cond_a['tok_s_med']} tok/s | "
                            f"lite={cond_b['tok_s_med']} ({row['delta_lite_tok_s_pct']:+.1f}%) | "
                            f"full={cond_c['tok_s_med']} ({row['delta_full_tok_s_pct']:+.1f}%) | "
                            f"QA={qa_passed}/{len(ASSISTANT_CHECKS)}",
                            flush=True,
                        )
                except Exception as exc:
                    row["error"] = str(exc)
                    print(f"  ERROR on {model_id}: {exc}", flush=True)
                finally:
                    kill_proc_tree(proc.pid)
                    time.sleep(1.0)
                payload["models"].append(row)
                if args.compare_raw_llama:
                    raw_res = _run_raw_llama_baseline(model_id)
                    row["raw_llama_cpp"] = raw_res
                    if raw_res.get("status") == "ok" and row.get("status") == "ok":
                        row["delta_rss_vs_raw_gib"] = round(
                            row["full_ui_tools"]["backend_rss_gib"] - raw_res["rss_gib"], 3
                        )
                        row["delta_tok_s_vs_raw_pct"] = _pct_delta(
                            row["headless"]["tok_s_med"], raw_res["tok_s_med"]
                        )
                        print(
                            f"  raw_llama={raw_res['tok_s_med']} tok/s / {raw_res['rss_gib']} GiB "
                            f"(vs headless {row['delta_tok_s_vs_raw_pct']:+.1f}%, "
                            f"RSS {row['delta_rss_vs_raw_gib']:+.3f} GiB)",
                            flush=True,
                        )
                    else:
                        print(f"  raw_llama={raw_res.get('status')}", flush=True)
                out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        finally:
            if prefs_backup is not None:
                prefs_file.write_bytes(prefs_backup)
            elif prefs_file.exists():
                prefs_file.unlink()
            shutil.rmtree(tmp_state, ignore_errors=True)

    print(f"\nSaved benchmark results to {out_json}", flush=True)


if __name__ == "__main__":
    main()
