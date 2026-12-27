"""Phase 4 real-hardware benchmark suite: Gate 5 (Live OCR Recall) & Gate 6 (Live CPU Voice Loop).

Output:
  docs/benchmarks/results/snapdragon_x_plus_phase4.json
"""

from __future__ import annotations

import json
import platform
import re
import statistics
import subprocess
import sys
import tempfile
import time
import wave
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import psutil
from nadia_profiler import compute_memory_budget, probe_hardware
from nadia_vision import (
    ConversationPageRenderer,
    OpticalMemoryIndex,
    SubprocessOcrWorker,
    archive_conversation_turns,
    evaluate_optical_recall_gate,
)
from nadia_voice import (
    LocalVoiceOrchestrator,
    PiperOnnxTts,
    SherpaOnnxTts,
    SileroVadGatekeeper,
    SubprocessSttWorker,
    VoiceSidecarManager,
    WarmSttWorker,
    evaluate_voice_loop_gate,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks.run_phase3 import (  # noqa: E402
    NADIA_EXE,
    bytes_to_gib,
    get_git_commit,
    get_power_scheme,
    kill_proc_tree,
    proc_rss_bytes,
    summarize,
    wait_http,
)

OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase4.json"


def _word_overlap(expected: str, actual: str) -> float:
    a = set(re.findall(r"[a-z0-9]+", expected.lower()))
    b = set(re.findall(r"[a-z0-9]+", actual.lower()))
    if not a:
        return 1.0
    return round(len(a & b) / len(a), 3)


def bench_gate5_optical_ocr(llm_model_id: str = "qwen3.5-2b-mtp-q4") -> dict[str, Any]:
    print("\n=== [1/2] Gate 5: Live Optical OCR Recall (10 PNGs, Blank Summaries) ===", flush=True)
    facts: list[tuple[str, str, str]] = [
        ("p01", "backup_port", "51492"),
        ("p02", "project_name", "CEDAR-88"),
        ("p03", "latency_budget", "135"),
        ("p04", "primary_region", "eu-west-3"),
        ("p05", "build_token", "KYOTO-42"),
        ("p06", "retention_days", "60"),
        ("p07", "owner_name", "Nadia"),
        ("p08", "queue_limit", "2048"),
        ("p09", "api_version", "v3.4"),
        ("p10", "thermal_limit", "82"),
    ]
    with tempfile.TemporaryDirectory(prefix="nadia_g5_") as tmp:
        archive_dir = Path(tmp) / "optical_archive"
        idx = OpticalMemoryIndex(archive_dir=archive_dir)
        renderer = ConversationPageRenderer(max_lines_per_page=30)

        page_sizes_kb: list[float] = []
        for pid, tag, secret in facts:
            pages = archive_conversation_turns(
                idx,
                session_id="gate5",
                turns=[
                    {
                        "role": "user",
                        "content": f"Archived note for {tag}: the exact value is {secret}.",
                    },
                    {
                        "role": "assistant",
                        "content": f"Confirmed and logged {tag} as {secret}.",
                    },
                ],
                turn_range=pid,
                page_id_prefix=pid,
                tags=[tag],
                summary="",  # BLANK summary proves recall is 100% from real OCR
                renderer=renderer,
            )
            page_sizes_kb.append(round(Path(pages[0].image_path).stat().st_size / 1024.0, 2))

        worker = SubprocessOcrWorker(engine="auto")
        hits = 0
        latencies_ms: list[float] = []
        transient_mbs: list[float] = []
        leaked_mbs: list[float] = []
        details: list[dict[str, Any]] = []

        for pid, tag, secret in facts:
            recalled = idx.recall_with_ocr(tag, worker=worker, session_id="gate5", limit=1)
            text = recalled[0][1].extracted_text if (recalled and recalled[0][1]) else ""
            rec = recalled[0][1] if recalled else None
            found = secret.lower() in text.lower()
            if found:
                hits += 1
            if worker.last_elapsed_ms is not None:
                latencies_ms.append(worker.last_elapsed_ms)
            if rec is not None:
                transient_mbs.append(rec.transient_ram_mb)
            leaked_mbs.append(worker.last_leaked_ram_mb)
            details.append(
                {
                    "page_id": pid,
                    "tag": tag,
                    "secret": secret,
                    "found": found,
                    "elapsed_ms": worker.last_elapsed_ms,
                    "transient_ram_mb": rec.transient_ram_mb if rec else None,
                    "leaked_ram_mb": worker.last_leaked_ram_mb,
                }
            )

        peak_transient_mb = max(transient_mbs) if transient_mbs else 0.0
        max_leaked_mb = max(leaked_mbs) if leaked_mbs else 0.0
        gate = evaluate_optical_recall_gate(
            engine_id=worker.last_engine or "winrt",
            transient_ram_mb=peak_transient_mb,
            leaked_ram_mb=max_leaked_mb,
        )

        # Live LLM Q&A through gateway using optical_ocr=true (blank summary!)
        # Stage the build_token page inside default ~/.nadia/optical_archive so nadia serve
        # can still resolve ~/.nadia/models and ~/.nadia/bin cleanly.
        gw_url = "http://127.0.0.1:18095"
        live_idx = OpticalMemoryIndex()
        orig_index_bytes = (
            live_idx.index_path.read_bytes() if live_idx.index_path.is_file() else None
        )
        # Temporarily isolate the live Gate 5 index so stale pages cannot shadow KYOTO-42.
        live_idx.index_path.unlink(missing_ok=True)
        staged_pages = archive_conversation_turns(
            live_idx,
            session_id="gate5_live",
            turns=[
                {
                    "role": "user",
                    "content": "Archived note for build_token: the exact value is KYOTO-42.",
                },
                {"role": "assistant", "content": "Confirmed and logged build_token as KYOTO-42."},
            ],
            turn_range="p05",
            page_id_prefix="gate5_live_p05",
            tags=["build_token"],
            summary="",
            renderer=renderer,
        )
        proc = subprocess.Popen(
            [
                str(NADIA_EXE),
                "serve",
                llm_model_id,
                "--optical-recall",
                "--host",
                "127.0.0.1",
                "--port",
                "18095",
                "--backend-port",
                "18195",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        llm_qa: dict[str, Any] = {}
        try:
            if wait_http(f"{gw_url}/health", timeout_s=120.0):
                t0 = time.perf_counter()
                r = httpx.post(
                    f"{gw_url}/v1/chat/completions",
                    json={
                        "model": llm_model_id,
                        "messages": [
                            {
                                "role": "user",
                                "content": "What is the exact value of build_token?",
                            }
                        ],
                        "optical_recall": True,
                        "optical_ocr": True,
                        "max_tokens": 48,
                        "temperature": 0.0,
                    },
                    timeout=120.0,
                )
                r.raise_for_status()
                ans = str(
                    ((r.json().get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                )
                llm_qa = {
                    "status": "PASS" if "KYOTO-42" in ans.upper() else "FAIL",
                    "wall_ms": round((time.perf_counter() - t0) * 1000, 1),
                    "answer": ans.strip(),
                }
        finally:
            kill_proc_tree(proc.pid)
            for sp in staged_pages:
                Path(sp.image_path).unlink(missing_ok=True)
            if orig_index_bytes is None:
                live_idx.index_path.unlink(missing_ok=True)
            else:
                live_idx.index_path.write_bytes(orig_index_bytes)

    print(
        f"[Gate 5] engine={gate.engine_id} recall={hits}/10 "
        f"transient_peak={peak_transient_mb:.1f}MB leak_max={max_leaked_mb:.1f}MB "
        f"ocr_med={statistics.median(latencies_ms):.1f}ms "
        f"llm_qa={llm_qa.get('status')} gate={'PASS' if gate.overall_pass else 'FAIL'}",
        flush=True,
    )
    return {
        "engine": gate.engine_id,
        "pages_tested": len(facts),
        "recall_hits": hits,
        "recall_rate": round(hits / len(facts), 3),
        "avg_png_kb": round(statistics.mean(page_sizes_kb), 2),
        "ocr_elapsed_ms": summarize(latencies_ms),
        "transient_ram_mb": summarize(transient_mbs),
        "leaked_ram_mb_max": max_leaked_mb,
        "gate": gate.model_dump(mode="json"),
        "live_llm_ocr_qa": llm_qa,
        "items": details,
    }


def bench_gate6_voice_loop(llm_model_id: str = "qwen3.5-2b-mtp-q4") -> dict[str, Any]:
    print(
        "\n=== [2/2] Gate 6: Live Voice Loop (VAD -> STT Subprocess -> LLM -> TTS) ===",
        flush=True,
    )
    mgr = VoiceSidecarManager()
    vad_path = mgr.resolve_vad_path()
    stt_dir = mgr.resolve_stt_dir("moonshine")
    tts_dir = mgr.resolve_tts_dir()
    if stt_dir is None or tts_dir is None:
        return {"status": "SIDECARS_MISSING"}

    vad = SileroVadGatekeeper(model_path=vad_path)
    stt = SubprocessSttWorker(model_dir=stt_dir, engine="moonshine", num_threads=2)
    tts = PiperOnnxTts(model_dir=tts_dir, num_threads=2)

    profile = probe_hardware()
    budget = compute_memory_budget(profile)
    gw_url = "http://127.0.0.1:18096"

    prompts = [
        "What is the capital of France?",
        "Name three benefits of running artificial intelligence locally.",
        "Explain what computer memory is in one sentence.",
        "Why is privacy important for personal voice assistants?",
        "Give me one quick tip to save laptop battery.",
    ]

    with tempfile.TemporaryDirectory(prefix="nadia_g6_") as tmp:
        tmp_dir = Path(tmp)

        # 1. Silence rejection test
        silent_wav = tmp_dir / "silence.wav"
        with wave.open(str(silent_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(np.zeros(32000, dtype=np.int16).tobytes())
        silence_vad = vad.detect_speech_wav(silent_wav)

        # 2. Synthesize 5 test prompt WAVs using Piper TTS
        input_wavs: list[tuple[str, Path]] = []
        for idx, text in enumerate(prompts):
            p_wav = tmp_dir / f"prompt_{idx}.wav"
            tts.synthesize(text, p_wav)
            input_wavs.append((text, p_wav))

        # 3. Start live LLM gateway
        proc = subprocess.Popen(
            [
                str(NADIA_EXE),
                "serve",
                llm_model_id,
                "--host",
                "127.0.0.1",
                "--port",
                "18096",
                "--backend-port",
                "18196",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        turns: list[dict[str, Any]] = []
        try:
            if not wait_http(f"{gw_url}/health", timeout_s=120.0):
                return {"status": "LLM_START_FAIL"}

            orch = LocalVoiceOrchestrator(
                vad=vad,
                stt=stt,
                tts=tts,
                llm_base_url=gw_url,
                model_id=llm_model_id,
                budget_gb=budget.total_model_budget_gb,
            )
            # Warm-up call so LLM model is ready
            httpx.post(
                f"{gw_url}/v1/chat/completions",
                json={
                    "model": llm_model_id,
                    "messages": [{"role": "user", "content": "Say ready."}],
                    "max_tokens": 8,
                },
                timeout=60.0,
            )

            for idx, (expected_text, wav_in) in enumerate(input_wavs):
                out_wav = tmp_dir / f"reply_{idx}.wav"
                res = orch.run_turn_detailed(
                    wav_in,
                    out_wav,
                    max_tokens=64,
                    web_search=False,
                    assistant_tools=False,
                )
                overlap = _word_overlap(expected_text, res["transcript"])
                llm_rss_gib = bytes_to_gib(proc_rss_bytes(proc.pid))
                m = res["metrics"]
                combined_rss_gb = round(llm_rss_gib + float(m.get("peak_total_ram_gb", 0.0)), 3)
                turns.append(
                    {
                        "idx": idx,
                        "expected": expected_text,
                        "transcript": res["transcript"],
                        "transcript_word_overlap": overlap,
                        "reply": res["reply"],
                        "speech_detected": res["speech_detected"],
                        "first_audio_ms": m.get("first_audio_ms"),
                        "end_to_end_first_audio_ms": m.get("end_to_end_first_audio_ms"),
                        "stt_rtf": m.get("stt_rtf"),
                        "tts_rtf": m.get("tts_rtf"),
                        "stt_transient_ram_mb": m.get("stt_transient_ram_mb"),
                        "stt_leaked_ram_mb": m.get("stt_leaked_ram_mb"),
                        "combined_rss_gib": combined_rss_gb,
                    }
                )
                print(
                    f"[voice {idx}] overlap={overlap} first_audio={m.get('first_audio_ms')}ms "
                    f"e2e={m.get('end_to_end_first_audio_ms')}ms "
                    f"stt_rtf={m.get('stt_rtf')} tts_rtf={m.get('tts_rtf')} "
                    f"comb_rss={combined_rss_gb}GiB",
                    flush=True,
                )
        finally:
            kill_proc_tree(proc.pid)

    fa_vals = [float(t["first_audio_ms"]) for t in turns if t["first_audio_ms"] is not None]
    e2e_vals = [
        float(t["end_to_end_first_audio_ms"])
        for t in turns
        if t["end_to_end_first_audio_ms"] is not None
    ]
    stt_rtfs = [float(t["stt_rtf"]) for t in turns if t["stt_rtf"] is not None]
    tts_rtfs = [float(t["tts_rtf"]) for t in turns if t["tts_rtf"] is not None]
    comb_vals = [float(t["combined_rss_gib"]) for t in turns]
    ov_vals = [float(t["transcript_word_overlap"]) for t in turns]

    gate = evaluate_voice_loop_gate(
        stt_id="moonshine-tiny",
        tts_id="piper-lessac",
        first_audio_ms=statistics.median(fa_vals) if fa_vals else 9999.0,
        stt_rtf=statistics.median(stt_rtfs) if stt_rtfs else 9.9,
        tts_rtf=statistics.median(tts_rtfs) if tts_rtfs else 9.9,
        peak_total_ram_gb=max(comb_vals) if comb_vals else 0.0,
        budget_gb=budget.total_model_budget_gb,
    )
    print(
        f"[Gate 6] silence_rejected={not silence_vad['has_speech']} "
        f"overlap_med={statistics.median(ov_vals):.2f} "
        f"llm_to_audio_med={statistics.median(fa_vals):.1f}ms "
        f"stt_rtf={statistics.median(stt_rtfs):.3f} tts_rtf={statistics.median(tts_rtfs):.3f} "
        f"gate={'PASS' if gate.overall_pass else 'FAIL'}",
        flush=True,
    )
    return {
        "llm_model_id": llm_model_id,
        "silence_rejection_pass": not silence_vad["has_speech"],
        "silence_vad": silence_vad,
        "transcript_word_overlap": summarize(ov_vals),
        "llm_to_first_audio_ms": summarize(fa_vals),
        "end_to_end_first_audio_ms": summarize(e2e_vals),
        "stt_rtf": summarize(stt_rtfs),
        "tts_rtf": summarize(tts_rtfs),
        "combined_rss_gib": summarize(comb_vals),
        "budget_gb": budget.total_model_budget_gb,
        "gate": gate.model_dump(mode="json"),
        "turns": turns,
    }


def bench_gate6_voice_loop_warm(llm_model_id: str = "qwen3.5-2b-mtp-q4") -> dict[str, Any]:
    """Gate 6B: 16 GB warm voice loop (Parakeet TDT 0.6B v3 warm + kokoro-onnx 24 kHz)."""
    print(
        "\n=== [3/3] Gate 6B: 16 GB Warm Voice Loop (Parakeet TDT warm + kokoro-onnx) ===",
        flush=True,
    )
    mgr = VoiceSidecarManager()
    vad_path = mgr.resolve_vad_path()
    stt_dir = mgr.resolve_stt_dir("parakeet-tdt-0.6b-v3")
    tts_dir = mgr.resolve_tts_dir("kokoro-onnx")
    if stt_dir is None or tts_dir is None:
        return {"status": "SIDECARS_MISSING"}

    vad = SileroVadGatekeeper(model_path=vad_path)
    stt = WarmSttWorker(model_dir=stt_dir, engine="nemo_transducer", num_threads=4)
    stt._ensure_loaded()
    tts = SherpaOnnxTts(model_dir=tts_dir, num_threads=4)
    tts._ensure_loaded()

    profile = probe_hardware()
    budget = compute_memory_budget(profile)
    gw_url = "http://127.0.0.1:18097"
    prompts = [
        "What is the capital of France?",
        "Name three benefits of running artificial intelligence locally.",
        "Explain what computer memory is in one sentence.",
        "Why is privacy important for personal voice assistants?",
        "Give me one quick tip to save laptop battery.",
    ]

    with tempfile.TemporaryDirectory(prefix="nadia_g6b_") as tmp:
        tmp_dir = Path(tmp)
        input_wavs: list[tuple[str, Path]] = []
        for idx, text in enumerate(prompts):
            p_wav = tmp_dir / f"prompt_{idx}.wav"
            tts.synthesize(text, p_wav)
            # Resample 24 kHz -> 16 kHz mono for Parakeet STT
            with wave.open(str(p_wav), "rb") as wf:
                sr = wf.getframerate()
                raw = wf.readframes(wf.getnframes())
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
            if sr != 16000 and arr.size > 0:
                n_out = int(round(arr.size * 16000.0 / sr))
                arr = np.interp(np.linspace(0, arr.size - 1, n_out), np.arange(arr.size), arr)
            dst = tmp_dir / f"prompt_{idx}_16k.wav"
            with wave.open(str(dst), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(16000)
                wf.writeframes(np.clip(arr, -32768, 32767).astype(np.int16).tobytes())
            input_wavs.append((text, dst))

        proc = subprocess.Popen(
            [
                str(NADIA_EXE),
                "serve",
                llm_model_id,
                "--host",
                "127.0.0.1",
                "--port",
                "18097",
                "--backend-port",
                "18197",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        turns: list[dict[str, Any]] = []
        try:
            if not wait_http(f"{gw_url}/health", timeout_s=120.0):
                return {"status": "LLM_START_FAIL"}
            httpx.post(
                f"{gw_url}/v1/chat/completions",
                json={
                    "model": llm_model_id,
                    "messages": [{"role": "user", "content": "Say ready."}],
                    "max_tokens": 8,
                    "web_search": False,
                    "assistant_tools": False,
                },
                timeout=60.0,
            )
            orch = LocalVoiceOrchestrator(
                vad=vad,
                stt=stt,  # type: ignore[arg-type]
                tts=tts,
                llm_base_url=gw_url,
                model_id=llm_model_id,
                budget_gb=budget.total_model_budget_gb,
            )
            for idx, (expected_text, wav_in) in enumerate(input_wavs):
                out_wav = tmp_dir / f"reply_{idx}.wav"
                res = orch.run_turn_detailed(
                    wav_in,
                    out_wav,
                    max_tokens=64,
                    web_search=False,
                    assistant_tools=False,
                )
                overlap = _word_overlap(expected_text, res["transcript"])
                llm_rss_gib = bytes_to_gib(proc_rss_bytes(proc.pid))
                m = res["metrics"]
                # Warm worker lives inside current python PID, so avoid double-counting.
                cur_rss_gib = bytes_to_gib(proc_rss_bytes(psutil.Process().pid))
                combined_rss_gb = round(llm_rss_gib + cur_rss_gib, 3)
                turns.append(
                    {
                        "idx": idx,
                        "expected": expected_text,
                        "transcript": res["transcript"],
                        "transcript_word_overlap": overlap,
                        "reply": res["reply"],
                        "first_audio_ms": m.get("first_audio_ms"),
                        "end_to_end_first_audio_ms": m.get("end_to_end_first_audio_ms"),
                        "stt_rtf": m.get("stt_rtf"),
                        "tts_rtf": m.get("tts_rtf"),
                        "combined_rss_gib": combined_rss_gb,
                    }
                )
                print(
                    f"[warm {idx}] overlap={overlap} first_audio={m.get('first_audio_ms')}ms "
                    f"e2e={m.get('end_to_end_first_audio_ms')}ms "
                    f"stt_rtf={m.get('stt_rtf')} tts_rtf={m.get('tts_rtf')} "
                    f"comb_rss={combined_rss_gb}GiB",
                    flush=True,
                )
        finally:
            kill_proc_tree(proc.pid)

    fa_vals = [float(t["first_audio_ms"]) for t in turns if t["first_audio_ms"] is not None]
    e2e_vals = [
        float(t["end_to_end_first_audio_ms"])
        for t in turns
        if t["end_to_end_first_audio_ms"] is not None
    ]
    stt_rtfs = [float(t["stt_rtf"]) for t in turns if t["stt_rtf"] is not None]
    tts_rtfs = [float(t["tts_rtf"]) for t in turns if t["tts_rtf"] is not None]
    comb_vals = [float(t["combined_rss_gib"]) for t in turns]
    ov_vals = [float(t["transcript_word_overlap"]) for t in turns]

    gate = evaluate_voice_loop_gate(
        stt_id="parakeet-tdt-0.6b-v3",
        tts_id="kokoro-onnx",
        first_audio_ms=statistics.median(fa_vals) if fa_vals else 9999.0,
        stt_rtf=statistics.median(stt_rtfs) if stt_rtfs else 9.9,
        tts_rtf=statistics.median(tts_rtfs) if tts_rtfs else 9.9,
        peak_total_ram_gb=max(comb_vals) if comb_vals else 0.0,
        budget_gb=budget.total_model_budget_gb,
    )
    print(
        f"[Gate 6B] overlap_med={statistics.median(ov_vals):.2f} "
        f"llm_to_audio_med={statistics.median(fa_vals):.1f}ms "
        f"e2e_med={statistics.median(e2e_vals):.1f}ms "
        f"stt_rtf={statistics.median(stt_rtfs):.3f} tts_rtf={statistics.median(tts_rtfs):.3f} "
        f"gate={'PASS' if gate.overall_pass else 'FAIL'}",
        flush=True,
    )
    return {
        "profile": "16gb_warm",
        "llm_model_id": llm_model_id,
        "stt_id": "parakeet-tdt-0.6b-v3",
        "tts_id": "kokoro-onnx",
        "transcript_word_overlap": summarize(ov_vals),
        "llm_to_first_audio_ms": summarize(fa_vals),
        "end_to_end_first_audio_ms": summarize(e2e_vals),
        "stt_rtf": summarize(stt_rtfs),
        "tts_rtf": summarize(tts_rtfs),
        "combined_rss_gib": summarize(comb_vals),
        "budget_gb": budget.total_model_budget_gb,
        "gate": gate.model_dump(mode="json"),
        "turns": turns,
    }


def bench_gate5_onnx_ppocr() -> dict[str, Any]:
    """Cross-platform Gate 5 check using pure ONNX Runtime PP-OCRv5 (no WinRT/Tesseract)."""
    print(
        "\n=== [1b/3] Gate 5 (Cross-Platform): Live onnx-ppocr Recall (10 PNGs) ===",
        flush=True,
    )
    facts: list[tuple[str, str, str]] = [
        ("p01", "backup_port", "51492"),
        ("p02", "project_name", "CEDAR-88"),
        ("p03", "latency_budget", "135"),
        ("p04", "primary_region", "eu-west-3"),
        ("p05", "build_token", "KYOTO-42"),
        ("p06", "retention_days", "60"),
        ("p07", "owner_name", "Nadia"),
        ("p08", "queue_limit", "2048"),
        ("p09", "api_version", "v3.4"),
        ("p10", "thermal_limit", "82"),
    ]
    with tempfile.TemporaryDirectory(prefix="nadia_g5_onnx_") as tmp:
        archive_dir = Path(tmp) / "optical_archive"
        idx = OpticalMemoryIndex(archive_dir=archive_dir)
        renderer = ConversationPageRenderer(max_lines_per_page=30)
        for pid, tag, secret in facts:
            archive_conversation_turns(
                idx,
                session_id="gate5_onnx",
                turns=[
                    {
                        "role": "user",
                        "content": f"Archived note for {tag}: the exact value is {secret}.",
                    },
                    {
                        "role": "assistant",
                        "content": f"Confirmed and logged {tag} as {secret}.",
                    },
                ],
                turn_range=pid,
                page_id_prefix=pid,
                tags=[tag],
                summary="",
                renderer=renderer,
            )
        worker = SubprocessOcrWorker(engine="onnx-ppocr")
        hits = 0
        latencies_ms: list[float] = []
        transient_mbs: list[float] = []
        leaked_mbs: list[float] = []
        details: list[dict[str, Any]] = []
        for pid, tag, secret in facts:
            recalled = idx.recall_with_ocr(tag, worker=worker, session_id="gate5_onnx", limit=1)
            rec = recalled[0][1] if recalled else None
            text = rec.extracted_text if rec else ""
            found = secret.lower() in text.lower()
            if found:
                hits += 1
            if worker.last_elapsed_ms is not None:
                latencies_ms.append(worker.last_elapsed_ms)
            if rec is not None:
                transient_mbs.append(rec.transient_ram_mb)
            leaked_mbs.append(worker.last_leaked_ram_mb)
            details.append(
                {
                    "page_id": pid,
                    "tag": tag,
                    "secret": secret,
                    "found": found,
                    "elapsed_ms": worker.last_elapsed_ms,
                    "transient_ram_mb": rec.transient_ram_mb if rec else None,
                    "leaked_ram_mb": worker.last_leaked_ram_mb,
                }
            )
        peak_mb = max(transient_mbs) if transient_mbs else 0.0
        leak_mb = max(leaked_mbs) if leaked_mbs else 0.0
        gate = evaluate_optical_recall_gate("onnx-ppocr", peak_mb, leak_mb)
    print(
        f"[Gate 5 onnx-ppocr] recall={hits}/10 transient_peak={peak_mb:.1f}MB "
        f"leak_max={leak_mb:.1f}MB ocr_med={statistics.median(latencies_ms):.1f}ms "
        f"gate={'PASS' if gate.overall_pass else 'FAIL'}",
        flush=True,
    )
    return {
        "engine": "onnx-ppocr",
        "pages_tested": len(facts),
        "recall_hits": hits,
        "recall_rate": round(hits / len(facts), 3),
        "ocr_elapsed_ms": summarize(latencies_ms),
        "transient_ram_mb": summarize(transient_mbs),
        "leaked_ram_mb_max": leak_mb,
        "gate": gate.model_dump(mode="json"),
        "items": details,
    }


def main() -> None:
    vm = psutil.virtual_memory()
    g5 = bench_gate5_optical_ocr()
    g5_onnx = bench_gate5_onnx_ppocr()
    g6 = bench_gate6_voice_loop()
    g6b = bench_gate6_voice_loop_warm()

    record = {
        "schema_version": "1.2",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(),
        "power_scheme": get_power_scheme(),
        "device": {
            "os": platform.platform(),
            "machine": platform.machine(),
            "ram_total_gib": bytes_to_gib(vm.total),
            "ram_available_start_gib": bytes_to_gib(vm.available),
        },
        "gate5_optical_ocr": g5,
        "gate5_onnx_ppocr": g5_onnx,
        "gate6_voice_loop": g6,
        "gate6b_voice_loop_16gb_warm": g6b,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"\nSAVED: {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
