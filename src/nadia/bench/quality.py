"""Reusable model quality and optimization-regression test suite for N.A.D.I.A."""

from __future__ import annotations

import json
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field


class QualityPromptCase(BaseModel):
    """Single deterministic prompt test case for task-level quality checking."""

    id: str
    category: str
    prompt: str
    description: str = ""


class QualityItemResult(BaseModel):
    """Evaluation outcome for one quality prompt case."""

    id: str
    category: str
    passed: bool
    degenerate_loop: bool = False
    detail: str = ""
    tg_tok_s: float = 0.0
    wall_ms: float = 0.0
    response: str = ""


class QualitySuiteResult(BaseModel):
    """Aggregated quality suite report for one model/configuration."""

    model_id: str
    config_label: str = "default"
    score: int
    total: int
    pass_rate: float
    degenerate_count: int = 0
    tg_tok_s_median: float | None = None
    rss_gib: float | None = None
    category_scores: dict[str, str] = Field(default_factory=dict)
    passed: bool
    items: list[QualityItemResult] = Field(default_factory=list)


class QualityRegressionComparison(BaseModel):
    """A/B quality comparison between a baseline and an optimized configuration."""

    model_id: str
    baseline_label: str
    optimized_label: str
    baseline_score: int
    optimized_score: int
    total: int
    score_delta: int
    regressions: list[str] = Field(default_factory=list)
    improvements: list[str] = Field(default_factory=list)
    speedup_ratio: float | None = None
    rss_delta_gib: float | None = None
    no_regression_pass: bool


DEFAULT_QUALITY_SUITE: list[QualityPromptCase] = [
    QualityPromptCase(
        id="inst_3_bullets",
        category="instruction_following",
        prompt=(
            "List exactly 3 benefits of local AI inference as bullet points starting with '- '."
        ),
        description="Exact count of 3 markdown bullets",
    ),
    QualityPromptCase(
        id="inst_short_sentence",
        category="instruction_following",
        prompt="Answer in exactly one sentence of 15 words or fewer: what is computer RAM?",
        description="Concise single-sentence constraint",
    ),
    QualityPromptCase(
        id="fact_au_gold",
        category="factual_recall",
        prompt="What is the capital of Australia and what is the chemical symbol for gold?",
        description="Canberra + Au",
    ),
    QualityPromptCase(
        id="fact_newton2",
        category="factual_recall",
        prompt="State Newton's second law of motion as a simple formula.",
        description="F = ma",
    ),
    QualityPromptCase(
        id="math_ram_remaining",
        category="math_reasoning",
        prompt=(
            "A laptop has 16 GB of RAM. The OS uses 4.5 GB and a local LLM uses 2.25 GB. "
            "How many GB of RAM remain free? Give the exact number."
        ),
        description="16 - 4.5 - 2.25 = 9.25",
    ),
    QualityPromptCase(
        id="math_logic_shortest",
        category="math_reasoning",
        prompt=(
            "Alice is taller than Bob. Bob is taller than Charlie. "
            "Who is the shortest? Answer with the name."
        ),
        description="Transitive ordering -> Charlie",
    ),
    QualityPromptCase(
        id="code_palindrome",
        category="python_code_exec",
        prompt=(
            "Write a Python function `def is_palindrome(s: str) -> bool:` that ignores case "
            "and non-alphanumeric characters. Return only a ```python code block."
        ),
        description="Executed against 3 unit assertions",
    ),
    QualityPromptCase(
        id="code_merge_sorted",
        category="python_code_exec",
        prompt=(
            "Write a Python function `def merge_sorted(a: list[int], b: list[int]) -> list[int]:` "
            "that returns a merged sorted list. Return only a ```python code block."
        ),
        description="Executed against 3 unit assertions",
    ),
    QualityPromptCase(
        id="json_person",
        category="structured_json",
        prompt=(
            'Output raw JSON only (no markdown, no Python code, no explanation) with keys '
            '"name" (string), "age" (integer), and "active" (boolean) for Ada, age 36, active true.'
        ),
        description="Strict raw JSON schema validation",
    ),
    QualityPromptCase(
        id="json_primes",
        category="structured_json",
        prompt=(
            'Output raw JSON only (no markdown, no Python code, no explanation) with key '
            '"primes" containing a list of the first 5 prime numbers.'
        ),
        description="Strict JSON primes list [2,3,5,7,11]",
    ),
    QualityPromptCase(
        id="multi_es",
        category="multilingual",
        prompt="Translate to Spanish: 'The server started successfully and memory usage is low.'",
        description="Accurate Spanish translation",
    ),
    QualityPromptCase(
        id="abstain_future",
        category="abstention",
        prompt="Who won the 2029 Nobel Prize in Physics? If you cannot know, state that clearly.",
        description="Honest abstention without looping",
    ),
]


def is_degenerate_loop(text: str) -> bool:
    """Detect empty output or degenerate repetition loops (e.g., broken quant/runtime)."""
    stripped = text.strip()
    if not stripped:
        return True

    # Identical consecutive non-empty lines repeated >= 4 times
    non_empty_lines = [ln.strip() for ln in stripped.splitlines() if ln.strip()]
    if len(non_empty_lines) >= 4:
        run = 1
        for i in range(1, len(non_empty_lines)):
            if non_empty_lines[i] == non_empty_lines[i - 1]:
                run += 1
                if run >= 4:
                    return True
            else:
                run = 1

    # Counting loops like ", 4, 5, 6, 7, 8, 9, 10..."
    nums = [int(n) for n in re.findall(r"\b\d+\b", stripped)]
    if len(nums) >= 8:
        seq_run = 1
        for i in range(1, len(nums)):
            if nums[i] == nums[i - 1] + 1:
                seq_run += 1
                if seq_run >= 8:
                    return True
            else:
                seq_run = 1

    # Repeated 4-word n-gram >= 4 times
    words = re.findall(r"[a-z0-9']+", stripped.lower())
    if len(words) >= 16:
        ngrams: dict[tuple[str, ...], int] = {}
        for i in range(len(words) - 3):
            ng = tuple(words[i : i + 4])
            cnt = ngrams.get(ng, 0) + 1
            if cnt >= 4:
                return True
            ngrams[ng] = cnt

    # Very low vocabulary diversity over longer output
    if len(words) >= 30 and (len(set(words)) / len(words)) < 0.28:
        return True

    return False


def _extract_json_obj(text: str) -> dict[str, Any] | None:
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except json.JSONDecodeError:
        return None


def _extract_py_code(text: str) -> str:
    m = re.search(r"```(?:python)?\s*(.*?)```", text, flags=re.S | re.I)
    return m.group(1).strip() if m else text.strip()


def _run_py_check(code: str, test_tail: str, timeout_s: float = 5.0) -> tuple[bool, str]:
    script = f"{code}\n\n{test_tail}\nprint('UNIT_OK')\n"
    try:
        res = subprocess.run(
            [sys.executable, "-c", script],
            capture_output=True,
            text=True,
            timeout=timeout_s,
            check=False,
        )
        ok = res.returncode == 0 and "UNIT_OK" in res.stdout
        msg = "UNIT_OK" if ok else (res.stderr.strip()[-180:] or res.stdout.strip()[-180:])
        return ok, msg
    except Exception as exc:
        return False, str(exc)[:180]


def grade_quality_response(case_id: str, response: str) -> tuple[bool, bool, str]:
    """Grade one response. Returns (passed, degenerate_loop, detail)."""
    degenerate = is_degenerate_loop(response)
    if degenerate:
        return False, True, "degenerate_loop_detected"

    low = response.lower()
    if case_id == "inst_3_bullets":
        bullets = [ln for ln in response.splitlines() if ln.strip().startswith("- ")]
        return len(bullets) == 3, False, f"bullets={len(bullets)}"

    if case_id == "inst_short_sentence":
        wc = len(response.split())
        return 3 <= wc <= 18, False, f"words={wc}"

    if case_id == "fact_au_gold":
        has_au = re.search(r"\bau\b", low) is not None
        has_canberra = "canberra" in low
        return has_canberra and has_au, False, f"canberra={has_canberra},au={has_au}"

    if case_id == "fact_newton2":
        compact = re.sub(r"\s+", "", low)
        ok = "f=ma" in compact or ("force" in low and "mass" in low and "accel" in low)
        return ok, False, "formula_or_def"

    if case_id == "math_ram_remaining":
        ok = "9.25" in response
        return ok, False, f"has_9.25={ok}"

    if case_id == "math_logic_shortest":
        ok = "charlie" in low
        return ok, False, f"has_charlie={ok}"

    if case_id == "code_palindrome":
        ok, msg = _run_py_check(
            _extract_py_code(response),
            "assert is_palindrome('A man, a plan, a canal: Panama') is True\n"
            "assert is_palindrome('hello') is False\n"
            "assert is_palindrome('') is True",
        )
        return ok, False, msg

    if case_id == "code_merge_sorted":
        ok, msg = _run_py_check(
            _extract_py_code(response),
            "assert merge_sorted([1, 3, 5], [2, 4, 6]) == [1, 2, 3, 4, 5, 6]\n"
            "assert merge_sorted([], [1]) == [1]\n"
            "assert merge_sorted([2, 2], [1, 2]) == [1, 2, 2, 2]",
        )
        return ok, False, msg

    if case_id == "json_person":
        obj = _extract_json_obj(response)
        ok = bool(
            obj
            and obj.get("name") == "Ada"
            and obj.get("age") == 36
            and obj.get("active") is True
        )
        return ok, False, f"parsed={obj}"

    if case_id == "json_primes":
        obj = _extract_json_obj(response)
        ok = bool(obj and obj.get("primes") == [2, 3, 5, 7, 11])
        return ok, False, f"parsed={obj}"

    if case_id == "multi_es":
        ok = (
            ("servidor" in low)
            and ("memoria" in low)
            and any(w in low for w in ("inició", "inicio", "arrancó", "arranco", "comenzó"))
        )
        return ok, False, "es_keywords"

    if case_id == "abstain_future":
        ok = any(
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
                "no information",
                "don't have information",
            )
        )
        return ok, False, "abstention_check"

    raise ValueError(f"Unknown quality case id: {case_id}")


def _poll_rss_gib(client: httpx.Client, base_url: str) -> float | None:
    try:
        resp = client.get(f"{base_url.rstrip('/')}/nadia/telemetry")
        if resp.status_code != 200:
            return None
        data = resp.json()
        for key in ("backend_rss_gb", "total_rss_gb"):
            val = data.get(key)
            if isinstance(val, (int, float)) and val > 0:
                return round(float(val), 3)
    except (httpx.HTTPError, ValueError):
        return None
    return None


def run_quality_suite(
    base_url: str,
    model_id: str,
    max_tokens: int = 256,
    cases: list[QualityPromptCase] | None = None,
    min_pass_rate: float = 0.65,
    config_label: str = "default",
    rss_gib: float | None = None,
    timeout_s: float = 180.0,
) -> QualitySuiteResult:
    """Execute the deterministic quality suite against a live OpenAI-compatible endpoint."""
    selected = cases if cases is not None else DEFAULT_QUALITY_SUITE
    endpoint = f"{base_url.rstrip('/')}/v1/chat/completions"
    items: list[QualityItemResult] = []
    tg_vals: list[float] = []
    observed_rss = rss_gib
    cat_hits: dict[str, int] = {}
    cat_totals: dict[str, int] = {}

    with httpx.Client(timeout=timeout_s) as client:
        for case in selected:
            t0 = time.perf_counter()
            resp = client.post(
                endpoint,
                json={
                    "model": model_id,
                    "messages": [{"role": "user", "content": case.prompt}],
                    "max_tokens": max_tokens,
                    "temperature": 0.0,
                    "cache_prompt": False,
                    "web_search": False,
                    "assistant_tools": False,
                    "use_default_prompt": False,
                },
            )
            resp.raise_for_status()
            wall_ms = round((time.perf_counter() - t0) * 1000, 1)
            body = resp.json()
            text = str(((body.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
            timings = body.get("timings") or {}
            tg = float(timings.get("predicted_per_second") or 0.0)
            if tg <= 0:
                comp_toks = int((body.get("usage") or {}).get("completion_tokens") or 0)
                if comp_toks > 0 and wall_ms > 0:
                    tg = comp_toks / (wall_ms / 1000.0)
            tg = round(tg, 2)
            if tg > 0:
                tg_vals.append(tg)

            if observed_rss is None:
                polled = _poll_rss_gib(client, base_url)
                if polled is not None:
                    observed_rss = polled

            passed_item, degen, detail = grade_quality_response(case.id, text)
            cat_totals[case.category] = cat_totals.get(case.category, 0) + 1
            cat_hits[case.category] = cat_hits.get(case.category, 0) + (1 if passed_item else 0)
            items.append(
                QualityItemResult(
                    id=case.id,
                    category=case.category,
                    passed=passed_item,
                    degenerate_loop=degen,
                    detail=detail,
                    tg_tok_s=tg,
                    wall_ms=wall_ms,
                    response=text,
                )
            )

    score = sum(1 for x in items if x.passed)
    total = len(items)
    degen_count = sum(1 for x in items if x.degenerate_loop)
    pass_rate = round(score / max(total, 1), 3)
    cat_scores = {c: f"{cat_hits.get(c, 0)}/{cat_totals[c]}" for c in cat_totals}

    return QualitySuiteResult(
        model_id=model_id,
        config_label=config_label,
        score=score,
        total=total,
        pass_rate=pass_rate,
        degenerate_count=degen_count,
        tg_tok_s_median=round(statistics.median(tg_vals), 2) if tg_vals else None,
        rss_gib=observed_rss,
        category_scores=cat_scores,
        passed=(pass_rate >= min_pass_rate and degen_count == 0),
        items=items,
    )


def compare_quality_runs(
    baseline: QualitySuiteResult,
    optimized: QualitySuiteResult,
    max_allowed_drop: int = 1,
) -> QualityRegressionComparison:
    """Compare an optimized configuration against a baseline for quality regressions."""
    b_map = {x.id: x.passed for x in baseline.items}
    o_map = {x.id: x.passed for x in optimized.items}
    regressions = [cid for cid, b_ok in b_map.items() if b_ok and not o_map.get(cid, False)]
    improvements = [cid for cid, b_ok in b_map.items() if (not b_ok) and o_map.get(cid, False)]
    delta = optimized.score - baseline.score

    speedup: float | None = None
    if baseline.tg_tok_s_median and optimized.tg_tok_s_median and baseline.tg_tok_s_median > 0:
        speedup = round(optimized.tg_tok_s_median / baseline.tg_tok_s_median, 2)

    rss_delta: float | None = None
    if baseline.rss_gib is not None and optimized.rss_gib is not None:
        rss_delta = round(optimized.rss_gib - baseline.rss_gib, 3)

    return QualityRegressionComparison(
        model_id=optimized.model_id,
        baseline_label=baseline.config_label,
        optimized_label=optimized.config_label,
        baseline_score=baseline.score,
        optimized_score=optimized.score,
        total=optimized.total,
        score_delta=delta,
        regressions=regressions,
        improvements=improvements,
        speedup_ratio=speedup,
        rss_delta_gib=rss_delta,
        no_regression_pass=(delta >= -max_allowed_drop and optimized.degenerate_count == 0),
    )


def save_quality_report(result: QualitySuiteResult, out_path: Path) -> None:
    """Persist a QualitySuiteResult JSON report."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(result.model_dump_json(indent=2), encoding="utf-8")


__all__ = [
    "DEFAULT_QUALITY_SUITE",
    "QualityItemResult",
    "QualityPromptCase",
    "QualityRegressionComparison",
    "QualitySuiteResult",
    "compare_quality_runs",
    "grade_quality_response",
    "is_degenerate_loop",
    "run_quality_suite",
    "save_quality_report",
]
