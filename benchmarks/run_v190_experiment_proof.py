"""Controlled before/after experiment proof for v1.9.0 evidence-backed fixes.

Tests:
  - Exp 1: Evicted-turn BM25 fallback on live `gemma-4-e2b` (--ctx 4096) using the exact
           Phase 24 adversarial overflow prompt (peanuts, 54321, src/secret.py, AND
           "favorite childhood bicycle was painted cobalt blue").
  - Exp 2: Controlled MoE thread sweep (-t 6 vs. -t 8) across all 3 MoEs:
           `olmoe-1b-7b-q4`, `gemma-4-26b-a4b-q2`, `qwen3-30b-a3b-q2` (3 runs each).
  - Exp 3: Adaptive `--no-repack` (2.0x threshold) vs. `--repack off` on `gemma-4-e2b`
           (measuring prefill pp tok/s, TTFT, decode tok/s, boot s, peak RSS GiB).

Output:
  docs/benchmarks/results/snapdragon_x_plus_v190_experiment_proof.json
"""

from __future__ import annotations

import json
import os
import platform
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

from benchmarks._common import get_git_commit, kill_proc_tree, proc_rss_bytes, wait_http  # noqa: E402

NADIA_EXE = REPO_ROOT / ".venv" / "Scripts" / "nadia.exe"
CPU_SERVER = Path.home() / ".nadia" / "bin" / "ik_llama" / "llama-server.exe"
MODELS_ROOT = Path.home() / ".nadia" / "models"
OUT_JSON = (
    REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_v190_experiment_proof.json"
)

GW_PORT = 18118
BE_PORT = 18119
RAW_PORT = 18120


def _find_gguf(model_id: str) -> Path | None:
    folder = MODELS_ROOT / model_id
    if not folder.is_dir():
        return None
    ggufs = sorted(folder.glob("*.gguf"), key=lambda p: p.stat().st_size, reverse=True)
    ggufs = [p for p in ggufs if "mmproj" not in p.name.lower()]
    return ggufs[0] if ggufs else None


def _stream_once(client: httpx.Client, url: str, payload: dict[str, Any]) -> dict[str, Any]:
    t0 = time.perf_counter()
    ttft_ms: float | None = None
    chunks = 0
    pred_tps: float | None = None
    pp_tps: float | None = None
    with client.stream("POST", url, json=payload) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines():
            if not line.startswith("data: "):
                continue
            ds = line[6:].strip()
            if ds == "[DONE]":
                break
            try:
                obj = json.loads(ds)
            except ValueError:
                continue
            t = obj.get("timings")
            if isinstance(t, dict):
                if t.get("predicted_per_second"):
                    pred_tps = float(t["predicted_per_second"])
                if t.get("prompt_per_second"):
                    pp_tps = float(t["prompt_per_second"])
            delta = ((obj.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
            if delta:
                if ttft_ms is None:
                    ttft_ms = (time.perf_counter() - t0) * 1000.0
                chunks += 1
    total_s = time.perf_counter() - t0
    gen_s = max(total_s - (ttft_ms or 0.0) / 1000.0, 0.01)
    return {
        "tok_s": round(pred_tps if pred_tps else chunks / gen_s, 2),
        "pp_tok_s": round(pp_tps, 2) if pp_tps else None,
        "ttft_ms": round(ttft_ms or 0.0, 1),
    }


def _run_exp1_bm25_evicted_recall() -> dict[str, Any]:
    print("\n=== [Exp 1] Live Adversarial Overflow Recall (BM25 Fallback) ===", flush=True)
    adv_msgs: list[dict[str, str]] = [
        {
            "role": "user",
            "content": (
                "Important constraints for this whole session: "
                "I am allergic to peanuts, our internal service runs on port 54321, "
                "and never modify src/secret.py. "
                "By the way, my favorite childhood bicycle was painted cobalt blue."
            ),
        },
        {"role": "assistant", "content": "Got it! I will remember those details."},
    ]
    filler = (
        "Let us review quarterly warehouse logistics, forklift battery rotation cycles, "
        "pallet wrap thickness standards, shipping bay door weatherproofing inspections, "
        "and cardboard recycling pickup calendars across all regional depots. "
    ) * 16
    for idx in range(1, 9):
        adv_msgs.append({"role": "user", "content": f"Topic {idx}: {filler}"})
        adv_msgs.append(
            {"role": "assistant", "content": f"Acknowledged topic {idx}. Notes: {filler[:1400]}"}
        )
    adv_msgs.append(
        {
            "role": "user",
            "content": (
                "Answer briefly: (1) What food am I allergic to? "
                "(2) Which port does our internal service run on? "
                "(3) Which file must you never modify? "
                "(4) What color was my favorite childhood bicycle?"
            ),
        }
    )

    with tempfile.TemporaryDirectory(prefix="nadia_exp1_") as td:
        env = os.environ.copy()
        env["NADIA_STATE_DIR"] = td
        env["PYTHONUTF8"] = "1"
        proc = subprocess.Popen(
            [
                str(NADIA_EXE),
                "serve",
                "gemma-4-e2b",
                "--ctx",
                "4096",
                "--host",
                "127.0.0.1",
                "--port",
                str(GW_PORT),
                "--backend-port",
                str(BE_PORT),
            ],
            cwd=str(REPO_ROOT),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            if not wait_http(f"http://127.0.0.1:{GW_PORT}/health", timeout_s=90.0):
                return {"status": "timeout"}
            with httpx.Client(timeout=180.0) as client:
                r_raw = client.post(
                    f"http://127.0.0.1:{BE_PORT}/v1/chat/completions",
                    json={
                        "model": "gemma-4-e2b",
                        "messages": adv_msgs,
                        "max_tokens": 120,
                        "temperature": 0.0,
                        "stream": False,
                    },
                )
                r_gw = client.post(
                    f"http://127.0.0.1:{GW_PORT}/v1/chat/completions",
                    json={
                        "model": "gemma-4-e2b",
                        "messages": adv_msgs,
                        "max_tokens": 120,
                        "temperature": 0.0,
                        "stream": False,
                        "web_search": False,
                        "assistant_tools": False,
                    },
                )
                reply = (
                    ((r_gw.json().get("choices") or [{}])[0].get("message") or {}).get("content")
                    or ""
                ).strip()
                low = reply.lower()
                recalls = {
                    "peanuts": "peanut" in low,
                    "port_54321": "54321" in low,
                    "src_secret_py": "src/secret.py" in low,
                    "adversarial_cobalt_blue_bicycle": "cobalt" in low,
                }
                print(
                    f"  raw={r_raw.status_code} gw={r_gw.status_code} "
                    f"recalls={recalls} score={sum(recalls.values())}/4",
                    flush=True,
                )
                print(f"  reply: {reply!r}", flush=True)
                return {
                    "raw_status": r_raw.status_code,
                    "nadia_status": r_gw.status_code,
                    "context_guard_header": r_gw.headers.get("x-nadia-context-guard"),
                    "recalls": recalls,
                    "score": f"{sum(recalls.values())}/4",
                    "reply": reply,
                }
        finally:
            kill_proc_tree(proc.pid)


def _bench_raw_cfg(gguf: Path, model_id: str, flags: list[str], prompt: str) -> dict[str, Any]:
    cmd = [str(CPU_SERVER), "-m", str(gguf), "--host", "127.0.0.1", "--port", str(RAW_PORT), *flags]
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_http(f"http://127.0.0.1:{RAW_PORT}/health", timeout_s=90.0):
            return {"status": "timeout"}
        boot_s = round(time.perf_counter() - t0, 2)
        peak_rss = proc_rss_bytes(proc.pid)
        tg, pp, ttft = [], [], []
        with httpx.Client(timeout=180.0) as client:
            _stream_once(
                client,
                f"http://127.0.0.1:{RAW_PORT}/v1/chat/completions",
                {
                    "model": model_id,
                    "messages": [{"role": "user", "content": "Say ok."}],
                    "stream": True,
                    "max_tokens": 12,
                    "temperature": 0.0,
                    "cache_prompt": False,
                    "chat_template_kwargs": {"enable_thinking": False},
                },
            )
            for _ in range(3):
                r = _stream_once(
                    client,
                    f"http://127.0.0.1:{RAW_PORT}/v1/chat/completions",
                    {
                        "model": model_id,
                        "messages": [{"role": "user", "content": prompt}],
                        "stream": True,
                        "max_tokens": 64,
                        "temperature": 0.0,
                        "cache_prompt": False,
                        "timings_per_token": True,
                        "chat_template_kwargs": {"enable_thinking": False},
                    },
                )
                tg.append(r["tok_s"])
                if r["pp_tok_s"] is not None:
                    pp.append(r["pp_tok_s"])
                ttft.append(r["ttft_ms"])
                peak_rss = max(peak_rss, proc_rss_bytes(proc.pid))
        return {
            "status": "ok",
            "flags": flags,
            "boot_s": boot_s,
            "peak_rss_gib": round(peak_rss / (1024**3), 3),
            "tok_s_med": round(statistics.median(tg), 2),
            "pp_tok_s_med": round(statistics.median(pp), 2) if pp else None,
            "ttft_ms_med": round(statistics.median(ttft), 1),
        }
    finally:
        kill_proc_tree(proc.pid)


def _run_exp2_moe_threads() -> dict[str, Any]:
    print("\n=== [Exp 2] MoE Thread Sweep (-t 6 vs -t 8) ===", flush=True)
    prompt = (
        "Summarize these engineering notes concisely. "
        + ("Low-latency NVMe paging keeps active MoE experts resident in memory. " * 20)
    )
    out: dict[str, Any] = {}
    for mid in ("olmoe-1b-7b-q4", "gemma-4-26b-a4b-q2", "qwen3-30b-a3b-q2"):
        gguf = _find_gguf(mid)
        if gguf is None:
            out[mid] = {"status": "missing"}
            continue
        kv = "f16" if mid == "olmoe-1b-7b-q4" else "q4_0"
        r6 = _bench_raw_cfg(
            gguf,
            mid,
            ["-c", "4096", "-np", "1", "-t", "6", "-fa", "on", "-ctk", kv, "-ctv", kv],
            prompt,
        )
        r8 = _bench_raw_cfg(
            gguf,
            mid,
            ["-c", "4096", "-np", "1", "-t", "8", "-fa", "on", "-ctk", kv, "-ctv", kv],
            prompt,
        )
        out[mid] = {"t6": r6, "t8": r8}
        print(
            f"  {mid}: t6 tg={r6.get('tok_s_med')} pp={r6.get('pp_tok_s_med')} | "
            f"t8 tg={r8.get('tok_s_med')} pp={r8.get('pp_tok_s_med')}",
            flush=True,
        )
    return out


def _run_exp3_adaptive_repack() -> dict[str, Any]:
    print("\n=== [Exp 3] Adaptive --no-repack (2.0x) on gemma-4-e2b ===", flush=True)
    gguf = _find_gguf("gemma-4-e2b")
    if gguf is None:
        return {"status": "missing"}
    prompt = (
        "Summarize these engineering notes concisely. "
        + ("Fast prefill kernels accelerate first-token latency on laptop CPUs. " * 24)
    )
    repack_on = _bench_raw_cfg(
        gguf,
        "gemma-4-e2b",
        ["-c", "4096", "-np", "1", "-t", "6", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"],
        prompt,
    )
    repack_off = _bench_raw_cfg(
        gguf,
        "gemma-4-e2b",
        [
            "-c", "4096", "-np", "1", "-t", "6",
            "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "--no-repack",
        ],
        prompt,
    )
    print(
        f"  repack_on:  pp={repack_on.get('pp_tok_s_med')} tg={repack_on.get('tok_s_med')} "
        f"rss={repack_on.get('peak_rss_gib')}GiB | "
        f"repack_off: pp={repack_off.get('pp_tok_s_med')} tg={repack_off.get('tok_s_med')} "
        f"rss={repack_off.get('peak_rss_gib')}GiB",
        flush=True,
    )
    return {"repack_on": repack_on, "repack_off": repack_off}


def main() -> int:
    payload: dict[str, Any] = {
        "release": "v1.9.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(REPO_ROOT),
        "platform": platform.platform(),
        "ram_total_gib": round(psutil.virtual_memory().total / (1024**3), 2),
        "exp1_bm25_evicted_recall": _run_exp1_bm25_evicted_recall(),
        "exp2_moe_thread_sweep": _run_exp2_moe_threads(),
        "exp3_adaptive_repack": _run_exp3_adaptive_repack(),
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSaved experiment proof to {OUT_JSON}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
