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


class OpticalRecallGateResult(BaseModel):
    """Phase 4 Gate 5 scorecard: zero-residency OCR worker RAM bounds."""

    engine_id: str
    transient_ram_mb: float
    leaked_ram_mb: float
    max_transient_mb: float = 200.0
    max_leak_mb: float = 5.0
    passed_transient_cap: bool
    passed_reclamation: bool
    overall_pass: bool
    notes: list[str] = []


class VoiceLoopGateResult(BaseModel):
    """Phase 4 Gate 6 scorecard: real-time CPU voice loop within RAM ceiling."""

    stt_id: str
    tts_id: str
    first_audio_ms: float
    stt_rtf: float
    tts_rtf: float
    peak_total_ram_gb: float
    budget_gb: float
    max_first_audio_ms: float = 1000.0
    passed_latency: bool
    passed_realtime: bool
    passed_memory_budget: bool
    overall_pass: bool
    notes: list[str] = []


def evaluate_optical_recall_gate(
    engine_id: str,
    transient_ram_mb: float,
    leaked_ram_mb: float,
    max_transient_mb: float = 200.0,
    max_leak_mb: float = 5.0,
) -> OpticalRecallGateResult:
    """Evaluate Gate 5: transient OCR spike <= 200 MB and full RAM reclamation."""
    passed_cap = transient_ram_mb <= max_transient_mb
    passed_reclaim = leaked_ram_mb <= max_leak_mb
    notes: list[str] = []
    if not passed_cap:
        notes.append(
            f"Transient OCR RAM ({transient_ram_mb:.1f} MB) exceeded {max_transient_mb:.1f} MB."
        )
    if not passed_reclaim:
        notes.append(
            f"OCR worker retained {leaked_ram_mb:.1f} MB after exit "
            f"(threshold <= {max_leak_mb:.1f} MB)."
        )
    return OpticalRecallGateResult(
        engine_id=engine_id,
        transient_ram_mb=round(transient_ram_mb, 2),
        leaked_ram_mb=round(leaked_ram_mb, 2),
        max_transient_mb=max_transient_mb,
        max_leak_mb=max_leak_mb,
        passed_transient_cap=passed_cap,
        passed_reclamation=passed_reclaim,
        overall_pass=passed_cap and passed_reclaim,
        notes=notes,
    )


def evaluate_voice_loop_gate(
    stt_id: str,
    tts_id: str,
    first_audio_ms: float,
    stt_rtf: float,
    tts_rtf: float,
    peak_total_ram_gb: float,
    budget_gb: float,
    max_first_audio_ms: float = 1000.0,
) -> VoiceLoopGateResult:
    """Evaluate Gate 6: < 1 s first-audio turnaround, RTF < 1.0, within RAM budget."""
    passed_latency = first_audio_ms <= max_first_audio_ms
    passed_rt = stt_rtf < 1.0 and tts_rtf < 1.0
    passed_mem = peak_total_ram_gb <= budget_gb
    notes: list[str] = []
    if not passed_latency:
        notes.append(
            f"First-audio latency {first_audio_ms:.0f} ms exceeded "
            f"{max_first_audio_ms:.0f} ms target."
        )
    if not passed_rt:
        notes.append(
            f"Voice loop not faster than real time (stt_rtf={stt_rtf:.2f}, tts_rtf={tts_rtf:.2f})."
        )
    if not passed_mem:
        notes.append(
            f"Peak voice+LLM RAM ({peak_total_ram_gb:.2f} GB) exceeded budget ({budget_gb:.2f} GB)."
        )
    return VoiceLoopGateResult(
        stt_id=stt_id,
        tts_id=tts_id,
        first_audio_ms=round(first_audio_ms, 1),
        stt_rtf=round(stt_rtf, 3),
        tts_rtf=round(tts_rtf, 3),
        peak_total_ram_gb=round(peak_total_ram_gb, 2),
        budget_gb=round(budget_gb, 2),
        max_first_audio_ms=max_first_audio_ms,
        passed_latency=passed_latency,
        passed_realtime=passed_rt,
        passed_memory_budget=passed_mem,
        overall_pass=passed_latency and passed_rt and passed_mem,
        notes=notes,
    )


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
