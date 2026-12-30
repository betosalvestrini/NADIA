"""14-Model Apples-to-Apples Comparison: `--serve-only` Appliance Mode vs. Full UI Mode.

For each of the 14 catalog models on isolated ports 18094/18095 (temp NADIA_STATE_DIR):
  - Alternates execution order across even/odd models to minimize cache/thermal bias.
  - Full UI mode (`full_ui`):
      * Normal `nadia serve <model>` (mounts `/ui`, `/nadia/ui/widgets`).
      * Fetches `/ui` once on boot + background thread polling `/nadia/ui/widgets` every 4s.
      * Sends `assistant_tools=True, web_search="auto", use_default_prompt=True`.
  - Serve-Only mode (`serve_only`):
      * `nadia serve <model> --serve-only --no-mdns`.
      * Verifies `/ui -> 404` and `/health -> serve_only == True`.
      * Zero UI polling; sends `X-NADIA-Client-Caps: stt=device,tts=device,ui=remote,ocr=device`.
  - Measures exact RSS split across the process tree:
      * `backend_rss_gib`: sum of `llama-server*` children RSS (0.0 if in-process QNN).
      * `gateway_rss_mb`: sum of non-`llama-server` processes (`nadia.exe` + Python gateway).
  - Records 1 warmup + 2 measured streaming runs per condition (temp=0, max_tokens=80).

Output:
  docs/benchmarks/results/snapdragon_x_plus_v120_serve_only_compare.json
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

from benchmarks._common import (  # noqa: E402
    bytes_to_gib,
    get_git_commit,
    kill_proc_tree,
    wait_http,
)

NADIA_EXE = REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
OUT_JSON = (
    REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_v120_serve_only_compare.json"
)

PORT = 18094
BACKEND_PORT = 18095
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


def _split_rss(root_pid: int) -> tuple[float, float]:
    """Return (gateway_rss_mb, backend_rss_gib) for the `nadia serve` process tree."""
    gw_bytes = 0
    bk_bytes = 0
    try:
        par = psutil.Process(root_pid)
        procs = [par, *par.children(recursive=True)]
    except psutil.Error:
        return 0.0, 0.0
    for p in procs:
        try:
            name = (p.name() or "").lower()
            rss = p.memory_info().rss
            if "llama-server" in name:
                bk_bytes += rss
            else:
                gw_bytes += rss
        except psutil.Error:
            continue
    return round(gw_bytes / (1024**2), 2), bytes_to_gib(bk_bytes)


def _pct_delta(new: float, ref: float) -> float:
    if ref <= 0:
        return 0.0
    return round((new - ref) / ref * 100.0, 1)


def _stream_once(
    client: httpx.Client,
    model_id: str,
    *,
    ui_events: bool,
    headers: dict[str, str] | None = None,
    max_tokens: int = 80,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    first_tok_t: float | None = None
    last_tok_t = t0
    chunks = 0
    text_parts: list[str] = []
    caps_ack = ""
    with client.stream(
        "POST",
        "/v1/chat/completions",
        headers=headers or {},
        json={
            "model": model_id,
            "messages": [{"role": "user", "content": BENCH_PROMPT}],
            "stream": True,
            "temperature": 0.0,
            "max_tokens": max_tokens,
            "assistant_tools": True,
            "web_search": "auto",
            "use_default_prompt": True,
            "nadia_ui_events": ui_events,
        },
    ) as resp:
        resp.raise_for_status()
        caps_ack = resp.headers.get("x-nadia-client-caps-ack", "")
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            raw = line[6:].strip()
            if raw == "[DONE]":
                break
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            choices = obj.get("choices") or []
            if not choices:
                continue
            delta = (choices[0].get("delta") or {}).get("content") or ""
            if delta:
                now = time.perf_counter()
                if first_tok_t is None:
                    first_tok_t = now
                last_tok_t = now
                chunks += 1
                text_parts.append(delta)
    ttft_ms = ((first_tok_t - t0) if first_tok_t is not None else (last_tok_t - t0)) * 1000.0
    gen_s = max(last_tok_t - (first_tok_t or t0), 1e-6)
    approx_tokens = max(chunks, 1) if chunks > 1 else max(len("".join(text_parts).split()), 1)
    tok_s = approx_tokens / gen_s if first_tok_t is not None and chunks > 1 else 0.0
    return {
        "tok_s": round(tok_s, 2),
        "ttft_ms": round(ttft_ms, 1),
        "chunks": chunks,
        "caps_ack": caps_ack,
    }


def _run_condition(model_id: str, mode: str, tmp_state: Path) -> dict[str, Any]:
    is_serve_only = mode == "serve_only"
    cmd = [
        str(NADIA_EXE),
        "serve",
        model_id,
        "--host",
        "127.0.0.1",
        "--port",
        str(PORT),
        "--backend-port",
        str(BACKEND_PORT),
    ]
    if is_serve_only:
        cmd.extend(["--serve-only", "--no-mdns"])

    env = os.environ.copy()
    env["NADIA_STATE_DIR"] = str(tmp_state)
    env["PYTHONUTF8"] = "1"
    log_path = tmp_state / f"{model_id}_{mode}.log"
    t_boot = time.perf_counter()
    stop_poll = threading.Event()
    poll_thread: threading.Thread | None = None
    poll_count = 0

    with log_path.open("w", encoding="utf-8") as log_fh:
        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            env=env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
        )
        try:
            if not wait_http(f"{BASE_URL}/health", timeout_s=150.0):
                raise RuntimeError(f"Timed out waiting for {model_id} ({mode})")
            boot_s = round(time.perf_counter() - t_boot, 2)

            with httpx.Client(base_url=BASE_URL, timeout=180.0) as client:
                h = client.get("/health").json()
                ui_status = client.get("/ui").status_code
                if is_serve_only:
                    if not h.get("serve_only") or ui_status != 404:
                        raise RuntimeError(
                            f"Serve-only check failed: serve_only={h.get('serve_only')}, "
                            f"/ui={ui_status}"
                        )
                    req_headers = {
                        "X-NADIA-Client-Caps": "stt=device,tts=device,ui=remote,ocr=device"
                    }
                else:
                    if ui_status != 200:
                        raise RuntimeError(f"Full UI check failed: /ui={ui_status}")
                    req_headers = {}

                    def _poller() -> None:
                        nonlocal poll_count
                        with httpx.Client(base_url=BASE_URL, timeout=10.0) as pc:
                            while not stop_poll.is_set():
                                try:
                                    pc.get("/nadia/ui/widgets")
                                    poll_count += 1
                                except Exception:
                                    pass
                                stop_poll.wait(4.0)

                    poll_thread = threading.Thread(target=_poller, daemon=True)
                    poll_thread.start()

                # 1 warmup + 2 measured runs
                _stream_once(
                    client,
                    model_id,
                    ui_events=not is_serve_only,
                    headers=req_headers,
                    max_tokens=48,
                )
                gw_samples: list[float] = []
                bk_samples: list[float] = []
                runs: list[dict[str, Any]] = []
                for _ in range(2):
                    r = _stream_once(
                        client,
                        model_id,
                        ui_events=not is_serve_only,
                        headers=req_headers,
                        max_tokens=80,
                    )
                    runs.append(r)
                    gw_mb, bk_gib = _split_rss(proc.pid)
                    gw_samples.append(gw_mb)
                    bk_samples.append(bk_gib)

                stop_poll.set()
                if poll_thread is not None:
                    poll_thread.join(timeout=3.0)

                gw_med = round(statistics.median(gw_samples), 2)
                bk_med = round(statistics.median(bk_samples), 3)
                return {
                    "status": "ok",
                    "mode": mode,
                    "backend": h.get("active_backend"),
                    "serve_only_flag": bool(h.get("serve_only")),
                    "ui_http_status": ui_status,
                    "boot_s": boot_s,
                    "tok_s_med": round(statistics.median([r["tok_s"] for r in runs]), 2),
                    "ttft_ms_med": round(statistics.median([r["ttft_ms"] for r in runs]), 1),
                    "gw_rss_mb": gw_med,
                    "backend_rss_gib": bk_med,
                    "total_rss_mb": round(gw_med + bk_med * 1024.0, 1),
                    "widget_polls": poll_count,
                    "caps_ack": runs[-1]["caps_ack"],
                    "runs": runs,
                }
        finally:
            stop_poll.set()
            if poll_thread is not None:
                poll_thread.join(timeout=3.0)
            kill_proc_tree(proc.pid)
            time.sleep(1.5)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="*", default=None)
    parser.add_argument("--out", default=str(OUT_JSON))
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    target_models = args.models if args.models else MODELS

    payload: dict[str, Any] = {
        "schema_version": "1.0",
        "experiment": "serve_only_vs_full_ui",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(),
        "host": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "total_ram_gib": bytes_to_gib(psutil.virtual_memory().total),
        },
        "models": [],
    }

    for idx, model_id in enumerate(target_models):
        order = ("full_ui", "serve_only") if idx % 2 == 0 else ("serve_only", "full_ui")
        print(f"\n=== Comparing {model_id} (order: {order[0]} -> {order[1]}) ===", flush=True)
        tmp_state = Path(tempfile.mkdtemp(prefix="nadia_so_cmp_"))
        row: dict[str, Any] = {"model": model_id, "order": list(order), "status": "error"}
        try:
            res_map: dict[str, dict[str, Any]] = {}
            for mode in order:
                res_map[mode] = _run_condition(model_id, mode, tmp_state)
            fu = res_map["full_ui"]
            so = res_map["serve_only"]
            row.update(
                {
                    "status": "ok",
                    "backend": so["backend"],
                    "full_ui": fu,
                    "serve_only": so,
                    "delta_tok_s_pct": _pct_delta(so["tok_s_med"], fu["tok_s_med"]),
                    "delta_ttft_ms": round(so["ttft_ms_med"] - fu["ttft_ms_med"], 1),
                    "delta_gw_rss_mb": round(so["gw_rss_mb"] - fu["gw_rss_mb"], 2),
                    "delta_total_rss_mb": round(so["total_rss_mb"] - fu["total_rss_mb"], 1),
                }
            )
            print(
                f"  full_ui={fu['tok_s_med']} tok/s ({fu['ttft_ms_med']} ms, "
                f"gw={fu['gw_rss_mb']} MB)"
                f" | serve_only={so['tok_s_med']} tok/s ({so['ttft_ms_med']} ms, "
                f"gw={so['gw_rss_mb']} MB)"
                f" | Δtok/s={row['delta_tok_s_pct']:+.1f}% ΔTTFT={row['delta_ttft_ms']:+.1f} ms "
                f"ΔGW={row['delta_gw_rss_mb']:+.2f} MB",
                flush=True,
            )
        except Exception as exc:
            row["error"] = str(exc)
            print(f"  ERROR on {model_id}: {exc}", flush=True)
        finally:
            shutil.rmtree(tmp_state, ignore_errors=True)
        payload["models"].append(row)
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"\nSaved comparison results to {out_path}", flush=True)


if __name__ == "__main__":
    main()
