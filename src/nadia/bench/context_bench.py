"""Automated context-window scaling benchmark for initial setup (Phase 5)."""

from __future__ import annotations

import json
import os
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import psutil
from nadia_compute import BackendManager
from nadia_profiler import HardwareProfile, compute_memory_budget

from nadia.catalog.recommender import compute_optimal_context
from nadia.catalog.schema import ModelSpec
from nadia.deploy.downloader import resolve_model_path
from nadia.deploy.planner import create_deployment_plan

DEFAULT_CANDIDATE_CTXS = [4096, 8192, 16384, 32768, 65536, 131072, 262144, 524288, 1048576]
_BENCH_PROMPT = (
    "List three practical tips for organizing a small home kitchen efficiently "
    "in concise bullet points."
)


def _wait_ready(base_url: str, proc: subprocess.Popen[bytes], timeout_s: float = 90.0) -> bool:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return False
        try:
            r = httpx.get(f"{base_url}/health", timeout=2.0)
            if r.status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    return False


def _measure_single_completion(base_url: str, max_tokens: int = 48) -> tuple[float, float]:
    """Return (tok_s, ttft_ms) for one uncached completion."""
    payload = {
        "messages": [{"role": "user", "content": _BENCH_PROMPT}],
        "max_tokens": max_tokens,
        "temperature": 0.0,
        "cache_prompt": False,
        "stream": True,
    }
    t0 = time.perf_counter()
    ttft_ms = 0.0
    tokens = 0
    with httpx.Client(timeout=120.0) as client:
        with client.stream("POST", f"{base_url}/v1/chat/completions", json=payload) as resp:
            resp.raise_for_status()
            for line in resp.iter_lines():
                if not line.startswith("data: "):
                    continue
                data = line[6:].strip()
                if data == "[DONE]":
                    break
                try:
                    obj = json.loads(data)
                except ValueError:
                    continue
                delta = ((obj.get("choices") or [{}])[0].get("delta") or {}).get("content") or ""
                if delta:
                    if ttft_ms == 0.0:
                        ttft_ms = (time.perf_counter() - t0) * 1000.0
                    tokens += max(1, len(delta.split()))
    elapsed = max(time.perf_counter() - t0, 1e-3)
    decode_s = max(elapsed - (ttft_ms / 1000.0), 1e-3)
    return round(tokens / decode_s, 2), round(ttft_ms, 1)


def _real_probe_ctx(
    spec: ModelSpec,
    profile: HardwareProfile,
    ctx_tokens: int,
    kv_quant: str,
    server_port: int,
) -> dict[str, Any]:
    model_path = resolve_model_path(spec)
    if not model_path.exists():
        return {"ctx": ctx_tokens, "ok": False, "error": f"Model not downloaded: {model_path}"}

    budget = compute_memory_budget(profile)
    mgr = BackendManager()
    plan = create_deployment_plan(
        spec,
        profile,
        budget=budget,
        backend_manager=mgr,
        ctx_override=ctx_tokens,
        kv_quant=kv_quant,
        port=server_port,
        model_path=model_path,
    )
    cmd = plan.command
    base_url = f"http://127.0.0.1:{server_port}"
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        if not _wait_ready(base_url, proc, timeout_s=90.0):
            return {"ctx": ctx_tokens, "ok": False, "error": "llama-server failed to start"}
        # Warm once, then measure
        try:
            _measure_single_completion(base_url, max_tokens=16)
        except Exception:
            pass
        tok_s, ttft_ms = _measure_single_completion(base_url, max_tokens=48)
        rss_gb = 0.0
        try:
            rss_gb = round(psutil.Process(proc.pid).memory_info().rss / (1024**3), 3)
        except (psutil.Error, OSError):
            pass
        return {
            "ctx": ctx_tokens,
            "kv_quant": plan.kv_quant,
            "ok": True,
            "tok_s": tok_s,
            "ttft_ms": ttft_ms,
            "rss_gb": rss_gb,
        }
    except Exception as exc:
        return {"ctx": ctx_tokens, "ok": False, "error": str(exc)[:160]}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()


def sweep_context_window(
    model_spec: ModelSpec,
    profile: HardwareProfile,
    *,
    candidate_ctxs: list[int] | None = None,
    max_drop_pct: float = 15.0,
    kv_quant: str = "auto",
    server_port: int = 18099,
    probe_fn: Callable[[int, str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Expand context upward until tok/s drops > max_drop_pct or RAM ceiling is hit."""
    _auto_ctx, auto_kv, _reason = compute_optimal_context(
        model_spec, profile, kv_quant=None if kv_quant == "auto" else kv_quant
    )
    resolved_kv = auto_kv if kv_quant == "auto" else kv_quant
    raw_cands = candidate_ctxs if candidate_ctxs is not None else DEFAULT_CANDIDATE_CTXS
    cands = sorted({c for c in raw_cands if 1024 <= c <= model_spec.max_context})
    if not cands:
        cands = [min(4096, model_spec.max_context)]

    rss_ceiling_gb = round(profile.total_ram_gb * 0.80, 2)
    rows: list[dict[str, Any]] = []
    baseline_tok_s: float | None = None
    recommended_ctx = cands[0]
    stop_reason = "completed"

    for ctx in cands:
        row = (
            probe_fn(ctx, resolved_kv)
            if probe_fn is not None
            else _real_probe_ctx(model_spec, profile, ctx, resolved_kv, server_port)
        )
        rows.append(row)
        if not row.get("ok"):
            stop_reason = str(row.get("error") or "probe_failed")
            break
        tok_s = float(row.get("tok_s") or 0.0)
        rss_gb = float(row.get("rss_gb") or 0.0)
        if baseline_tok_s is None:
            baseline_tok_s = tok_s
            row["drop_pct"] = 0.0
            recommended_ctx = ctx
            continue
        drop_pct = round(max(0.0, (1.0 - (tok_s / max(baseline_tok_s, 1e-3))) * 100.0), 1)
        row["drop_pct"] = drop_pct
        if rss_gb > rss_ceiling_gb:
            stop_reason = f"rss_ceiling ({rss_gb:.2f} GB > {rss_ceiling_gb:.2f} GB)"
            break
        if drop_pct > max_drop_pct:
            stop_reason = f"perf_drop ({drop_pct:.1f}% > {max_drop_pct:.1f}%)"
            break
        recommended_ctx = ctx

    return {
        "model_id": model_spec.id,
        "kv_quant": resolved_kv,
        "baseline_tok_s": baseline_tok_s or 0.0,
        "max_drop_pct": max_drop_pct,
        "rss_ceiling_gb": rss_ceiling_gb,
        "recommended_ctx": recommended_ctx,
        "stop_reason": stop_reason,
        "results": rows,
    }


def _default_bench_dir() -> Path:
    return Path(
        os.environ.get("NADIA_STATE_DIR")
        or os.environ.get("NADIA_HOME")
        or (Path.home() / ".nadia")
    )


def save_ctx_bench_result(
    model_id: str, report: dict[str, Any], out_dir: Path | None = None
) -> Path:
    base = out_dir or _default_bench_dir()
    base.mkdir(parents=True, exist_ok=True)
    target = base / "setup_ctx_bench.json"
    existing: dict[str, Any] = {}
    if target.is_file():
        try:
            existing = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            existing = {}
    existing[model_id] = report
    target.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    return target


def load_benchmarked_context(model_id: str, out_dir: Path | None = None) -> int | None:
    """Return empirically measured recommended_ctx if saved for model_id."""
    base = out_dir or _default_bench_dir()
    target = base / "setup_ctx_bench.json"
    if not target.is_file():
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        entry = data.get(model_id) if isinstance(data, dict) else None
        if isinstance(entry, dict) and isinstance(entry.get("recommended_ctx"), int):
            val = int(entry["recommended_ctx"])
            return val if val >= 1024 else None
    except (OSError, ValueError):
        return None
    return None
