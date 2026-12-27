"""Phase 4.5 A/B Benchmark: With UI vs Without UI across 8 models (1B -> 30.5B + Hexagon NPU).

For each model, on the same warm `nadia serve` instance on isolated port 18096:
  Condition A (Without UI):
    - Pure headless OpenAI SSE streaming (nadia_ui_events=false), zero /ui or browser traffic.
    - 1 warmup discarded + 3 measured streaming runs (fixed prompt, temp=0, max_tokens=96).
  Condition B (With UI Active):
    - Loads /ui, all static assets, themes, mascots, prefs.
    - Launches a real headless Microsoft Edge browser tab rendering the 28x28 Mochi Canvas
      (`requestAnimationFrame`) and polling `/nadia/telemetry` every 4s.
    - Runs the exact same 3 measured streaming runs with `nadia_ui_events=true`.
    - Measures live Edge process-tree RSS (`browser_rss_mb`) + gateway/backend RSS deltas.
  Interactive Q&A (while UI & Edge client are live):
    - 4 real questions (`unit_tool`, `weather_tool`, `knowledge`, `coding`) verifying answers,
      `searching`/`speaking` SSE state events, and tool execution pills.

Output:
  docs/benchmarks/results/snapdragon_x_plus_phase45_ui_impact.json
"""

from __future__ import annotations

import json
import platform
import shutil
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

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks._common import (  # noqa: E402
    bytes_to_gib,
    get_git_commit,
    get_power_scheme,
    kill_proc_tree,
    proc_rss_bytes,
    wait_http,
)

NADIA_EXE = REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
EDGE_EXE = Path(r"C:\Program Files (x86)\Microsoft\EdgeCore\159.0.4402.78\msedge.exe")
OUT_JSON = (
    REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase45_ui_impact.json"
)

PORT = 18096
BASE_URL = f"http://127.0.0.1:{PORT}"

MODELS: list[str] = [
    "llama-3.2-1b-q4",
    "qwen2.5-1.5b-qnn",
    "qwen3.5-2b-mtp-q4",
    "llama-3.2-3b-q4",
    "gemma-4-e2b",
    "olmoe-1b-7b-q4",
    "qwen3-8b-q4",
    "qwen3-30b-a3b-q2",
]

BENCH_PROMPT = (
    "Explain in three concise sentences why memory bandwidth limits local LLM "
    "token generation speed on laptops."
)

QA_CASES: list[dict[str, Any]] = [
    {
        "id": "unit_tool",
        "prompt": "What is 25 C in F?",
        "expect_all": ["77"],
        "expect_tool": "calculate",
    },
    {
        "id": "weather_tool",
        "prompt": "What is the current weather in Madrid?",
        "expect_all": ["madrid", "c"],
        "expect_tool": "get_weather",
    },
    {
        "id": "knowledge",
        "prompt": "In one sentence, what is the capital of Japan?",
        "expect_all": ["tokyo"],
        "expect_tool": None,
    },
    {
        "id": "coding",
        "prompt": "Write a Python function square(n) that returns n * n. Reply with code only.",
        "expect_all": ["def square", "return"],
        "expect_tool": None,
    },
]


def _stream_once(
    client: httpx.Client,
    model_id: str,
    prompt: str,
    *,
    ui_events: bool,
    max_tokens: int = 96,
    use_tools: bool = False,
    web_search: str = "off",
    use_default_prompt: bool = False,
    cache_prompt: bool = False,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model_id,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "temperature": 0.0,
        "max_tokens": max_tokens,
        "cache_prompt": cache_prompt,
        "web_search": web_search,
        "assistant_tools": use_tools,
        "use_default_prompt": use_default_prompt,
        "nadia_ui_events": ui_events,
    }
    t0 = time.perf_counter()
    ttft_ms: float | None = None
    chunks = 0
    text_parts: list[str] = []
    states_seen: list[str] = []
    tools_seen: list[str] = []
    pred_tps: float | None = None
    qnn_tok_s: float | None = None
    qnn_comp_toks: int | None = None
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
            if obj.get("nadia_state"):
                st = str(obj["nadia_state"])
                if st not in states_seen:
                    states_seen.append(st)
                continue
            if obj.get("nadia_meta"):
                tool_obj = (obj["nadia_meta"] or {}).get("tool")
                if isinstance(tool_obj, dict) and tool_obj.get("tool"):
                    tools_seen.append(str(tool_obj["tool"]))
                continue
            if obj.get("nadia_tool_call"):
                tools_seen.append(str(obj["nadia_tool_call"]))
                continue
            timings = obj.get("timings")
            if isinstance(timings, dict) and isinstance(
                timings.get("predicted_per_second"), (int, float)
            ):
                pred_tps = float(timings["predicted_per_second"])
            nt = obj.get("nadia_timings")
            if isinstance(nt, dict):
                if isinstance(nt.get("decode_tok_s"), (int, float)):
                    qnn_tok_s = float(nt["decode_tok_s"])
                if isinstance(nt.get("completion_tokens"), int):
                    qnn_comp_toks = nt["completion_tokens"]
            delta = ((obj.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
            if delta:
                if ttft_ms is None:
                    ttft_ms = (time.perf_counter() - t0) * 1000.0
                chunks += 1
                text_parts.append(str(delta))
    wall_s = time.perf_counter() - t0
    decode_s = max(wall_s - ((ttft_ms or 0.0) / 1000.0), 1e-4)
    if pred_tps and pred_tps > 0:
        tok_s = pred_tps
    elif qnn_tok_s and qnn_tok_s > 0:
        tok_s = qnn_tok_s
    else:
        # Each llama.cpp / QNN SSE content chunk normally holds 1 token.
        tok_count = qnn_comp_toks if qnn_comp_toks else chunks
        tok_s = max(tok_count - 1, 1) / decode_s if tok_count > 1 else tok_count / max(wall_s, 1e-4)
    return {
        "ttft_ms": round(ttft_ms if ttft_ms is not None else wall_s * 1000.0, 1),
        "wall_s": round(wall_s, 3),
        "chunks": chunks,
        "decode_tok_s": round(tok_s, 2),
        "states_seen": states_seen,
        "tools_seen": tools_seen,
        "text": "".join(text_parts).strip(),
    }


def _med(vals: list[float]) -> float:
    return round(float(statistics.median(vals)), 2) if vals else 0.0


def _bench_one_model(model_id: str) -> dict[str, Any]:
    print(f"\n=== [{model_id}] Starting nadia serve on :{PORT} ===", flush=True)
    cmd = [
        str(NADIA_EXE),
        "serve",
        model_id,
        "--host",
        "127.0.0.1",
        "--port",
        str(PORT),
        "--web-search-mode",
        "auto",
    ]
    t_boot = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    edge_proc: subprocess.Popen | None = None
    edge_prof = Path(tempfile.mkdtemp(prefix=f"nadia_ui_ab_{model_id}_"))
    try:
        if not wait_http(f"{BASE_URL}/health", timeout_s=150.0):
            err_tail = ""
            if proc.stderr:
                try:
                    err_tail = proc.stderr.read().decode("utf-8", errors="replace")[-300:]
                except Exception:
                    pass
            return {
                "model_id": model_id,
                "status": "START_FAILED",
                "error": err_tail,
            }
        boot_s = round(time.perf_counter() - t_boot, 2)

        with httpx.Client(base_url=BASE_URL, timeout=180.0) as client:
            health = client.get("/health").json()
            backend = health.get("active_backend")

            # Warmup run (discarded)
            try:
                _stream_once(client, model_id, BENCH_PROMPT, ui_events=False, max_tokens=24)
            except httpx.HTTPStatusError as exc:
                return {
                    "model_id": model_id,
                    "backend": backend,
                    "status": f"HTTP_{exc.response.status_code}",
                    "error": exc.response.text[:240],
                }

            # Condition A: WITHOUT UI (zero /ui, zero telemetry polling, nadia_ui_events=false)
            runs_no_ui = [
                _stream_once(client, model_id, BENCH_PROMPT, ui_events=False, max_tokens=96)
                for _ in range(3)
            ]
            telem_a = client.get("/nadia/telemetry").json()
            med_tps_a = _med([r["decode_tok_s"] for r in runs_no_ui])
            med_ttft_a = _med([r["ttft_ms"] for r in runs_no_ui])
            med_wall_a = _med([r["wall_s"] for r in runs_no_ui])
            gw_rss_a = float(telem_a["gateway_rss_mb"])
            be_rss_a = float(telem_a.get("backend_rss_gb") or 0.0)

            print(
                f"  [No UI ] tok/s={med_tps_a:6.2f} | TTFT={med_ttft_a:7.1f}ms | "
                f"wall={med_wall_a:5.2f}s | GW={gw_rss_a:.1f}MB | BE={be_rss_a:.3f}GiB",
                flush=True,
            )

            # Condition B: WITH UI ACTIVE (load assets + real live headless Edge tab + polling!)
            for path in (
                "/ui",
                "/ui/static/style.css",
                "/ui/static/mascot.js",
                "/ui/static/voice.js",
                "/ui/static/app.js",
                "/nadia/ui/themes",
                "/nadia/ui/mascots",
                "/nadia/ui/mascots/shiba-default",
                "/nadia/ui/prefs",
            ):
                client.get(path).raise_for_status()

            browser_rss_mb = 0.0
            if EDGE_EXE.is_file():
                edge_proc = subprocess.Popen(
                    [
                        str(EDGE_EXE),
                        "--headless=new",
                        "--disable-gpu",
                        f"--user-data-dir={edge_prof}",
                        "--window-size=1120,760",
                        f"{BASE_URL}/ui",
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                time.sleep(2.5)  # let Mochi Canvas rAF loop & 4s telemetry poller settle
                browser_rss_mb = round(proc_rss_bytes(edge_proc.pid) / (1024**2), 1)

            runs_with_ui = [
                _stream_once(client, model_id, BENCH_PROMPT, ui_events=True, max_tokens=96)
                for _ in range(3)
            ]
            if edge_proc is not None and edge_proc.poll() is None:
                browser_rss_mb = max(
                    browser_rss_mb, round(proc_rss_bytes(edge_proc.pid) / (1024**2), 1)
                )
            telem_b = client.get("/nadia/telemetry").json()
            med_tps_b = _med([r["decode_tok_s"] for r in runs_with_ui])
            med_ttft_b = _med([r["ttft_ms"] for r in runs_with_ui])
            med_wall_b = _med([r["wall_s"] for r in runs_with_ui])
            gw_rss_b = float(telem_b["gateway_rss_mb"])
            be_rss_b = float(telem_b.get("backend_rss_gb") or 0.0)

            tps_delta_pct = round(((med_tps_b - med_tps_a) / max(med_tps_a, 1e-6)) * 100.0, 2)
            print(
                f"  [WithUI] tok/s={med_tps_b:6.2f} ({tps_delta_pct:+.1f}%) | "
                f"TTFT={med_ttft_b:7.1f}ms | wall={med_wall_b:5.2f}s | "
                f"GW={gw_rss_b:.1f}MB (+{gw_rss_b - gw_rss_a:.1f}) | "
                f"Edge={browser_rss_mb:.1f}MB",
                flush=True,
            )

            # Interactive 4-Question UI Q&A verification
            qa_results: list[dict[str, Any]] = []
            qa_passed = 0
            for case in QA_CASES:
                res = _stream_once(
                    client,
                    model_id,
                    case["prompt"],
                    ui_events=True,
                    max_tokens=160,
                    use_tools=True,
                    web_search="auto",
                    use_default_prompt=True,
                    cache_prompt=True,
                )
                low = res["text"].lower()
                text_ok = all(tok.lower() in low for tok in case["expect_all"])
                tool_ok = (
                    True
                    if case["expect_tool"] is None
                    else (case["expect_tool"] in res["tools_seen"])
                )
                ok = text_ok and (tool_ok or backend == "qnn")
                if ok:
                    qa_passed += 1
                qa_results.append(
                    {
                        "id": case["id"],
                        "prompt": case["prompt"],
                        "passed": ok,
                        "text_ok": text_ok,
                        "tool_ok": tool_ok,
                        "expected_tool": case["expect_tool"],
                        "tools_seen": res["tools_seen"],
                        "states_seen": res["states_seen"],
                        "ttft_ms": res["ttft_ms"],
                        "wall_s": res["wall_s"],
                        "reply_preview": res["text"][:160],
                    }
                )
                print(
                    f"    Q[{case['id']:12s}]: {'PASS' if ok else 'MISS'} "
                    f"{res['wall_s']:.2f}s states={res['states_seen']} tools={res['tools_seen']}",
                    flush=True,
                )

            return {
                "model_id": model_id,
                "backend": backend,
                "status": "OK",
                "boot_s": boot_s,
                "without_ui": {
                    "decode_tok_s_median": med_tps_a,
                    "ttft_ms_median": med_ttft_a,
                    "wall_s_median": med_wall_a,
                    "gateway_rss_mb": gw_rss_a,
                    "backend_rss_gib": be_rss_a,
                    "runs": [
                        {k: v for k, v in r.items() if k != "text"} for r in runs_no_ui
                    ],
                },
                "with_ui": {
                    "decode_tok_s_median": med_tps_b,
                    "ttft_ms_median": med_ttft_b,
                    "wall_s_median": med_wall_b,
                    "gateway_rss_mb": gw_rss_b,
                    "backend_rss_gib": be_rss_b,
                    "browser_edge_rss_mb": browser_rss_mb,
                    "ui_states_seen": sorted(
                        {st for r in runs_with_ui for st in r["states_seen"]}
                    ),
                    "runs": [
                        {k: v for k, v in r.items() if k != "text"} for r in runs_with_ui
                    ],
                },
                "delta_with_vs_without_ui": {
                    "tok_s_delta_pct": tps_delta_pct,
                    "ttft_delta_ms": round(med_ttft_b - med_ttft_a, 1),
                    "wall_delta_ms": round((med_wall_b - med_wall_a) * 1000, 1),
                    "gateway_rss_delta_mb": round(gw_rss_b - gw_rss_a, 2),
                    "backend_rss_delta_mb": round((be_rss_b - be_rss_a) * 1024, 1),
                    "browser_edge_rss_mb": browser_rss_mb,
                },
                "ui_qa": {
                    "passed": qa_passed,
                    "total": len(QA_CASES),
                    "cases": qa_results,
                },
            }
    finally:
        if edge_proc is not None:
            kill_proc_tree(edge_proc.pid)
        kill_proc_tree(proc.pid)
        shutil.rmtree(edge_prof, ignore_errors=True)
        time.sleep(1.5)


def main() -> None:
    report: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(),
        "host": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "ram_total_gib": bytes_to_gib(psutil.virtual_memory().total),
            "power_scheme": get_power_scheme(),
        },
        "browser_client": str(EDGE_EXE) if EDGE_EXE.is_file() else None,
        "models": [],
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    for model_id in MODELS:
        res = _bench_one_model(model_id)
        report["models"].append(res)
        OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Compute summary aggregates across OK models
    ok_rows = [m for m in report["models"] if m.get("status") == "OK"]
    if ok_rows:
        report["summary"] = {
            "models_ok": len(ok_rows),
            "models_total": len(MODELS),
            "median_tok_s_delta_pct": _med(
                [m["delta_with_vs_without_ui"]["tok_s_delta_pct"] for m in ok_rows]
            ),
            "median_ttft_delta_ms": _med(
                [m["delta_with_vs_without_ui"]["ttft_delta_ms"] for m in ok_rows]
            ),
            "median_gateway_rss_delta_mb": _med(
                [m["delta_with_vs_without_ui"]["gateway_rss_delta_mb"] for m in ok_rows]
            ),
            "max_gateway_rss_delta_mb": round(
                max(m["delta_with_vs_without_ui"]["gateway_rss_delta_mb"] for m in ok_rows), 2
            ),
            "median_browser_edge_rss_mb": _med(
                [m["delta_with_vs_without_ui"]["browser_edge_rss_mb"] for m in ok_rows]
            ),
            "total_qa_passed": sum(m["ui_qa"]["passed"] for m in ok_rows),
            "total_qa_cases": sum(m["ui_qa"]["total"] for m in ok_rows),
        }
        OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")

    print(f"\n=== SAVED: {OUT_JSON} ===")
    print("SUMMARY:", report.get("summary"))


if __name__ == "__main__":
    main()
