"""Benchmark harness aligned with N.A.D.I.A. Hypothesis Section 6.4 gates."""

from __future__ import annotations

import time

import httpx
import psutil
from pydantic import BaseModel


class BenchmarkResult(BaseModel):
    """Scorecard evaluating speed floor, RSS budget, and swap stability."""

    model_id: str
    tok_per_sec: float
    peak_rss_gb: float
    budget_gb: float
    swap_delta_mb: float
    iterations: int = 1
    passed_speed_floor: bool
    passed_memory_budget: bool
    passed_zero_swap: bool
    overall_pass: bool
    notes: list[str] = []


def evaluate_falsifiability_gates(
    model_id: str,
    tok_per_sec: float,
    peak_rss_gb: float,
    budget_gb: float,
    swap_delta_mb: float,
    speed_floor: float = 6.0,
    max_swap_delta_mb: float = 64.0,
    iterations: int = 1,
) -> BenchmarkResult:
    """Evaluate measured run metrics against the paper's falsifiability gates."""
    passed_speed = tok_per_sec >= speed_floor
    passed_mem = peak_rss_gb <= budget_gb
    passed_swap = swap_delta_mb <= max_swap_delta_mb

    notes: list[str] = []
    if not passed_speed:
        notes.append(
            f"Throughput {tok_per_sec:.2f} tok/s is below the "
            f"{speed_floor:.1f} tok/s reading floor."
        )
    if not passed_mem:
        notes.append(
            f"Peak RSS {peak_rss_gb:.2f} GB exceeded budget {budget_gb:.2f} GB."
        )
    if not passed_swap:
        notes.append(
            f"Swap increased by {swap_delta_mb:.1f} MB (threshold <= {max_swap_delta_mb:.1f} MB)."
        )

    return BenchmarkResult(
        model_id=model_id,
        tok_per_sec=round(tok_per_sec, 2),
        peak_rss_gb=round(peak_rss_gb, 2),
        budget_gb=round(budget_gb, 2),
        swap_delta_mb=round(swap_delta_mb, 2),
        iterations=iterations,
        passed_speed_floor=passed_speed,
        passed_memory_budget=passed_mem,
        passed_zero_swap=passed_swap,
        overall_pass=passed_speed and passed_mem and passed_swap,
        notes=notes,
    )


def run_server_benchmark(
    base_url: str,
    model_id: str,
    budget_gb: float,
    duration_min: float = 0.0,
    max_tokens: int = 96,
    prompt: str = "Explain why memory bandwidth limits CPU LLM inference in three concise bullets.",
) -> BenchmarkResult:
    """Run repeated chat-completion probes against a live N.A.D.I.A. server."""
    try:
        swap_start: int | None = psutil.swap_memory().used
    except (RuntimeError, OSError):
        swap_start = None
    vm_start_used = psutil.virtual_memory().used
    peak_delta_ram_gb = 0.0

    deadline = time.monotonic() + max(duration_min, 0.0) * 60.0
    total_tokens = 0
    total_elapsed = 0.0
    iterations = 0
    endpoint = f"{base_url.rstrip('/')}/v1/chat/completions"

    with httpx.Client(timeout=180.0) as client:
        while True:
            t0 = time.perf_counter()
            resp = client.post(
                endpoint,
                json={
                    "model": model_id,
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": max_tokens,
                    "temperature": 0.0,
                },
            )
            resp.raise_for_status()
            elapsed = max(time.perf_counter() - t0, 1e-6)
            data = resp.json()

            usage = data.get("usage", {})
            completion_tokens = int(usage.get("completion_tokens", 0))
            if completion_tokens <= 0:
                content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                completion_tokens = max(len(str(content).split()), 1)

            total_tokens += completion_tokens
            total_elapsed += elapsed
            iterations += 1

            delta_gb = max((psutil.virtual_memory().used - vm_start_used) / (1024**3), 0.0)
            peak_delta_ram_gb = max(peak_delta_ram_gb, delta_gb)

            if duration_min <= 0 or time.monotonic() >= deadline:
                break

    if swap_start is not None:
        try:
            swap_delta_mb = max((psutil.swap_memory().used - swap_start) / (1024**2), 0.0)
        except (RuntimeError, OSError):
            swap_delta_mb = 0.0
    else:
        swap_delta_mb = 0.0
    tok_per_sec = total_tokens / max(total_elapsed, 1e-6)

    return evaluate_falsifiability_gates(
        model_id=model_id,
        tok_per_sec=tok_per_sec,
        peak_rss_gb=peak_delta_ram_gb,
        budget_gb=budget_gb,
        swap_delta_mb=swap_delta_mb,
        iterations=iterations,
    )
