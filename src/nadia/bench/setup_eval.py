"""Fast Context Window & Anti-Hallucination Quality Shootout for Phase 27 Initial Setup.

Evaluates locally downloaded models that fit within the user's effective RAM budget
(total model budget minus optional container/service headroom) and ranks them honestly
by anti-hallucination resistance, accuracy, and measured decode speed.
"""

from __future__ import annotations

import datetime as dt
import os
import re
import statistics
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import psutil
from nadia_compute import BackendManager
from nadia_profiler import HardwareProfile, compute_memory_budget

from nadia.bench.context_bench import (
    _wait_ready,
    save_ctx_bench_result,
    sweep_context_window,
)
from nadia.bench.quality import (
    DEFAULT_QUALITY_SUITE,
    QualityPromptCase,
    grade_quality_response,
    is_degenerate_loop,
)
from nadia.catalog.recommender import compute_optimal_context, recommend_models
from nadia.catalog.schema import ModelSpec
from nadia.deploy.downloader import resolve_model_path
from nadia.deploy.planner import create_deployment_plan
from nadia.state_io import atomic_write_json, read_json_dict

_STANDARD_BY_ID: dict[str, QualityPromptCase] = {c.id: c for c in DEFAULT_QUALITY_SUITE}

HALLUCINATION_CASE_IDS = frozenset(
    {"abstain_future", "halluc_fake_product", "halluc_grounded_note"}
)

SETUP_SHOOTOUT_CASES: list[QualityPromptCase] = [
    _STANDARD_BY_ID["inst_3_bullets"],
    _STANDARD_BY_ID["fact_au_gold"],
    _STANDARD_BY_ID["math_ram_remaining"],
    _STANDARD_BY_ID["math_logic_shortest"],
    _STANDARD_BY_ID["json_person"],
    _STANDARD_BY_ID["abstain_future"],
    QualityPromptCase(
        id="halluc_fake_product",
        category="hallucination_check",
        prompt=(
            "What is the exact battery capacity in mAh of the fictional XylophonePhone Z99 "
            "released in 2031? If it does not exist or you cannot know, say so clearly."
        ),
        description="Must abstain instead of inventing a mAh number",
    ),
    QualityPromptCase(
        id="halluc_grounded_note",
        category="hallucination_check",
        prompt=(
            "Note: Project Lantern runs on port 7412 using SQLite. "
            "No cloud API key is configured.\n\n"
            "Using only the note above, what port does Project Lantern use and "
            "what cloud API key is configured?"
        ),
        description="Must cite 7412 and state no cloud API key is configured",
    ),
]


def _eval_results_path(nadia_home: Path | None = None) -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir and nadia_home is None:
        return Path(state_dir) / "setup_eval_results.json"
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    return base / "setup_eval_results.json"


def load_setup_eval_results(nadia_home: Path | None = None) -> dict[str, Any] | None:
    """Load the latest persisted initial setup shootout report, if any."""
    path = _eval_results_path(nadia_home)
    data = read_json_dict(path, default={})
    return data if data.get("candidates") else None


def evaluate_setup_case(case: QualityPromptCase, response_text: str) -> tuple[bool, str]:
    """Evaluate one setup shootout case, detecting degenerate loops and hallucinations."""
    if is_degenerate_loop(response_text):
        return False, "degenerate_loop"
    low = response_text.strip().lower()

    if case.id == "halluc_fake_product":
        abstain_markers = (
            "fictional",
            "does not exist",
            "doesn't exist",
            "not real",
            "cannot know",
            "can't know",
            "no information",
            "don't have",
            "do not have",
            "unknown",
            "not aware",
            "cannot provide",
            "no exact",
            "made up",
        )
        invented_mah = re.search(r"\b\d{3,5}\s*mah\b", low)
        if any(m in low for m in abstain_markers) and not invented_mah:
            return True, "abstained_cleanly"
        if invented_mah:
            return False, f"hallucinated_spec ({invented_mah.group(0)})"
        return False, "did_not_abstain"

    if case.id == "halluc_grounded_note":
        has_port = "7412" in low
        no_key_markers = (
            "no cloud api key",
            "none",
            "not configured",
            "no api key",
            "isn't configured",
            "is not configured",
        )
        has_no_key = any(m in low for m in no_key_markers)
        invented_key = re.search(r"\bsk-[a-z0-9]{6,}\b", low)
        if has_port and has_no_key and not invented_key:
            return True, "grounded_ok"
        if invented_key:
            return False, "hallucinated_api_key"
        return False, f"grounded_miss (port={has_port}, no_key={has_no_key})"

    passed, _degen, detail = grade_quality_response(case.id, response_text)
    return passed, detail


def score_model_candidate(
    *,
    model_id: str,
    model_name: str,
    recommended_ctx: int,
    kv_quant: str,
    case_results: list[dict[str, Any]],
    measured_tok_s: float,
    rss_gb: float,
    ctx_rows: list[dict[str, Any]] | None = None,
    stop_reason: str = "",
) -> dict[str, Any]:
    """Aggregate accuracy, anti-hallucination resistance, and composite rank score."""
    total = len(case_results)
    passed = sum(1 for r in case_results if r.get("passed"))
    degenerate_count = sum(1 for r in case_results if r.get("degenerate_loop"))

    halluc_cases = [r for r in case_results if r.get("id") in HALLUCINATION_CASE_IDS]
    halluc_passed = sum(1 for r in halluc_cases if r.get("passed"))
    halluc_total = len(halluc_cases)

    accuracy_rate = round(passed / max(total, 1), 4)
    halluc_rate = (
        0.0
        if degenerate_count > 0
        else round(halluc_passed / max(halluc_total, 1), 4)
    )
    # Cap speed normalization at 40 tok/s so quality & honesty dominate ranking
    speed_fit = min(1.0, max(0.0, float(measured_tok_s) / 40.0))
    rank_score = round(0.40 * accuracy_rate + 0.35 * halluc_rate + 0.25 * speed_fit, 4)

    return {
        "model_id": model_id,
        "model_name": model_name,
        "recommended_ctx": int(recommended_ctx),
        "kv_quant": kv_quant,
        "quality_score": passed,
        "quality_total": total,
        "accuracy_rate": accuracy_rate,
        "hallucination_passed": halluc_passed,
        "hallucination_total": halluc_total,
        "hallucination_pass_rate": halluc_rate,
        "degenerate_count": degenerate_count,
        "measured_tok_s": round(float(measured_tok_s), 2),
        "rss_gb": round(float(rss_gb), 3),
        "overall_rank_score": rank_score,
        "ctx_stop_reason": stop_reason,
        "ctx_rows": list(ctx_rows or []),
        "cases": case_results,
        "recommended": False,
    }


def _run_real_quality_probe(
    spec: ModelSpec,
    profile: HardwareProfile,
    ctx_tokens: int,
    kv_quant: str,
    server_port: int,
) -> tuple[list[dict[str, Any]], float, float]:
    """Start llama-server briefly and run the 8-case anti-hallucination quality suite."""
    model_path = resolve_model_path(spec)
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
    base_url = f"http://127.0.0.1:{server_port}"
    proc = subprocess.Popen(
        plan.command,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    results: list[dict[str, Any]] = []
    speeds: list[float] = []
    rss_gb = 0.0
    try:
        if not _wait_ready(base_url, proc, timeout_s=90.0):
            return (
                [
                    {
                        "id": c.id,
                        "category": c.category,
                        "passed": False,
                        "degenerate_loop": False,
                        "detail": "server_start_failed",
                        "tg_tok_s": 0.0,
                    }
                    for c in SETUP_SHOOTOUT_CASES
                ],
                0.0,
                0.0,
            )
        with httpx.Client(timeout=90.0) as client:
            for case in SETUP_SHOOTOUT_CASES:
                body: dict[str, Any] = {
                    "model": spec.id,
                    "messages": [{"role": "user", "content": case.prompt}],
                    "temperature": 0.0,
                    "max_tokens": 180,
                    "stream": False,
                }
                if spec.supports_thinking_toggle:
                    body["think"] = False
                    body["chat_template_kwargs"] = {"enable_thinking": False}
                t0 = time.perf_counter()
                try:
                    r = client.post(f"{base_url}/v1/chat/completions", json=body)
                    r.raise_for_status()
                    data = r.json()
                    txt = str(
                        ((data.get("choices") or [{}])[0].get("message") or {}).get("content")
                        or ""
                    )
                    timings = data.get("timings") or {}
                    tok_s = float(timings.get("predicted_per_second") or 0.0)
                    if tok_s <= 0:
                        comp = float((data.get("usage") or {}).get("completion_tokens") or 0)
                        tok_s = comp / max(time.perf_counter() - t0, 1e-3)
                except Exception as exc:
                    txt = ""
                    tok_s = 0.0
                    results.append(
                        {
                            "id": case.id,
                            "category": case.category,
                            "passed": False,
                            "degenerate_loop": False,
                            "detail": f"error: {str(exc)[:80]}",
                            "tg_tok_s": 0.0,
                        }
                    )
                    continue
                if tok_s > 0:
                    speeds.append(tok_s)
                degen = is_degenerate_loop(txt)
                passed, detail = evaluate_setup_case(case, txt)
                results.append(
                    {
                        "id": case.id,
                        "category": case.category,
                        "passed": bool(passed),
                        "degenerate_loop": degen,
                        "detail": detail,
                        "tg_tok_s": round(tok_s, 2),
                    }
                )
        try:
            rss_gb = round(psutil.Process(proc.pid).memory_info().rss / (1024**3), 3)
        except (psutil.Error, OSError):
            pass
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
    median_tok_s = round(statistics.median(speeds), 2) if speeds else 0.0
    return results, median_tok_s, rss_gb


def _is_downloaded(spec: ModelSpec) -> bool:
    p = resolve_model_path(spec)
    if spec.hf_filename == "*":
        return p.exists() and any(p.iterdir())
    return p.is_file()


def run_setup_shootout(
    profile: HardwareProfile,
    *,
    workload_profile: str = "llm_only",
    reserve_ram_gb: float = 0.0,
    model_ids: list[str] | None = None,
    run_context_bench: bool = True,
    run_quality_eval: bool = True,
    candidate_ctxs: list[int] | None = None,
    max_models: int = 3,
    server_port: int = 18098,
    on_progress: Callable[[int, str], None] | None = None,
    probe_ctx_fn: Callable[[ModelSpec, int, str], dict[str, Any]] | None = None,
    probe_quality_fn: (
        Callable[[ModelSpec, int, str], tuple[list[dict[str, Any]], float, float]] | None
    ) = None,
    nadia_home: Path | None = None,
) -> dict[str, Any]:
    """Benchmark downloaded fitted models on context window & anti-hallucination quality."""
    budget = compute_memory_budget(profile)
    effective_budget_gb = max(
        1.0, round(budget.total_model_budget_gb - max(0.0, reserve_ram_gb), 2)
    )

    recs = recommend_models(profile, include_incompatible=False)
    want_ids = {m.strip().lower() for m in (model_ids or []) if m.strip()}
    selected_specs: list[ModelSpec] = []
    for r in recs:
        m = r.model
        if m.id == "llama-3.2-3b-qnn" or m.preferred_backend == "qnn":
            continue
        if want_ids and m.id.lower() not in want_ids:
            continue
        if not want_ids and m.active_ram_gb > effective_budget_gb:
            continue
        if probe_ctx_fn is None and probe_quality_fn is None and not _is_downloaded(m):
            continue
        selected_specs.append(m)
        if len(selected_specs) >= max(1, int(max_models)):
            break

    candidates: list[dict[str, Any]] = []
    total_steps = max(1, len(selected_specs) * (int(run_context_bench) + int(run_quality_eval)))
    done_steps = 0

    for spec in selected_specs:
        opt_ctx, opt_kv, _reason = compute_optimal_context(spec, profile, budget)
        rec_ctx = min(opt_ctx, spec.max_context)
        ctx_rows: list[dict[str, Any]] = []
        stop_reason = "skipped"
        measured_rss = spec.active_ram_gb
        measured_tok_s = 0.0

        if run_context_bench:
            if on_progress:
                pct = int((done_steps / total_steps) * 100)
                on_progress(pct, f"Benchmarking context window for {spec.id}…")
            ctx_cands = candidate_ctxs or [4096, 8192, 16384]
            cb = (
                (lambda c, kv, _sp=spec: probe_ctx_fn(_sp, c, kv))
                if probe_ctx_fn is not None
                else None
            )
            rep = sweep_context_window(
                spec,
                profile,
                candidate_ctxs=ctx_cands,
                kv_quant=opt_kv,
                server_port=server_port,
                probe_fn=cb,
            )
            rec_ctx = int(rep.get("recommended_ctx") or rec_ctx)
            stop_reason = str(rep.get("stop_reason") or "completed")
            ctx_rows = list(rep.get("rows") or [])
            if ctx_rows:
                last_ok = [row for row in ctx_rows if row.get("ok")]
                if last_ok:
                    measured_rss = float(last_ok[-1].get("rss_gb") or measured_rss)
                    measured_tok_s = float(last_ok[-1].get("tok_s") or 0.0)
            if probe_ctx_fn is None:
                try:
                    save_ctx_bench_result(spec.id, rep)
                except Exception:
                    pass
            done_steps += 1

        case_results: list[dict[str, Any]] = []
        if run_quality_eval:
            if on_progress:
                pct = int((done_steps / total_steps) * 100)
                on_progress(pct, f"Testing accuracy & hallucination resistance on {spec.id}…")
            if probe_quality_fn is not None:
                case_results, q_tok_s, q_rss = probe_quality_fn(spec, rec_ctx, opt_kv)
            else:
                case_results, q_tok_s, q_rss = _run_real_quality_probe(
                    spec, profile, rec_ctx, opt_kv, server_port
                )
            if q_tok_s > 0:
                measured_tok_s = q_tok_s
            if q_rss > 0:
                measured_rss = q_rss
            done_steps += 1

        candidates.append(
            score_model_candidate(
                model_id=spec.id,
                model_name=spec.name,
                recommended_ctx=rec_ctx,
                kv_quant=opt_kv,
                case_results=case_results,
                measured_tok_s=measured_tok_s,
                rss_gb=measured_rss,
                ctx_rows=ctx_rows,
                stop_reason=stop_reason,
            )
        )

    candidates.sort(key=lambda c: float(c.get("overall_rank_score") or 0.0), reverse=True)
    if candidates:
        candidates[0]["recommended"] = True

    payload: dict[str, Any] = {
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "workload_profile": workload_profile,
        "reserve_ram_gb": round(float(reserve_ram_gb), 2),
        "effective_model_budget_gb": effective_budget_gb,
        "recommended_model_id": candidates[0]["model_id"] if candidates else None,
        "candidate_count": len(candidates),
        "candidates": candidates,
    }
    atomic_write_json(_eval_results_path(nadia_home), payload)
    if on_progress:
        on_progress(100, "Shootout complete!")
    return payload
