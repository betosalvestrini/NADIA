"""Benchmark hardware-tiered STT (4/8/16 GB) and TTS (Piper low/medium, Kokoro) sidecars."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from nadia_voice import (
    SherpaOnnxTts,
    SubprocessSttWorker,
    VoiceSidecarManager,
    WarmSttWorker,
    infer_stt_engine,
)

ROOT = Path(__file__).resolve().parent.parent
OUT_JSON = ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_voice_upgrade.json"
TMP_DIR = Path.home() / ".nadia" / "bench_voice_tmp"

PROMPTS = [
    ("weather", "What is the current weather in Madrid?"),
    ("pugh", "Can you list Florence Pugh's MCU appearances?"),
    ("oppenheimer", "Tell me about Oppenheimer and Jean Tatlock."),
    ("capabilities", "What can you do?"),
    ("timer", "Set a timer for five minutes for tea."),
]


def _word_overlap(ref: str, hyp: str) -> float:
    r_words = re.findall(r"[a-z0-9']+", ref.lower())
    h_words = set(re.findall(r"[a-z0-9']+", hyp.lower()))
    if not r_words:
        return 0.0
    hits = sum(1 for w in r_words if w in h_words)
    return round(hits / len(r_words), 3)


def main() -> None:
    mgr = VoiceSidecarManager()
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"host": "Snapdragon X Plus (16 GB Win ARM64)", "tts": [], "stt": []}

    # 1. TTS benchmark: Piper Lessac (4 GB), Kristin (8 GB), Kokoro-82M INT8 (16 GB)
    ref_wavs: dict[str, Path] = {}
    for tts_id, tier, threads in (
        ("piper-lessac", "4gb", 2),
        ("piper-kristin-medium", "8gb", 2),
        ("kokoro-en", "12-16gb+", 4),
        ("kokoro-onnx", "12-16gb+ (full G2P)", 4),
    ):
        tdir = mgr.resolve_tts_dir(tts_id)
        if tdir is None:
            report["tts"].append({"id": tts_id, "tier": tier, "status": "missing"})
            continue
        try:
            tts = SherpaOnnxTts(model_dir=tdir, num_threads=threads)
            t_load0 = time.perf_counter()
            tts._ensure_loaded()
            load_ms = round((time.perf_counter() - t_load0) * 1000, 1)

            samples_out = []
            for key, text in PROMPTS:
                wav_out = TMP_DIR / f"{tts_id}_{key}.wav"
                _, synth_ms, audio_s, rtf = tts.synthesize_with_metrics(text, wav_out)
                if tts_id == "kokoro-onnx":
                    ref_wavs[key] = wav_out
                elif tts_id == "kokoro-en" and key not in ref_wavs:
                    ref_wavs[key] = wav_out
                elif key not in ref_wavs:
                    ref_wavs[key] = wav_out
                samples_out.append({
                    "prompt": key,
                    "synth_ms": synth_ms,
                    "audio_s": audio_s,
                    "tts_rtf": rtf,
                })
            avg_rtf = round(sum(s["tts_rtf"] for s in samples_out) / len(samples_out), 3)
            # Sample rate check from wav header
            import wave

            with wave.open(str(TMP_DIR / f"{tts_id}_weather.wav"), "rb") as wf:
                sr = wf.getframerate()
            report["tts"].append({
                "id": tts_id,
                "tier": tier,
                "engine": tts.engine,
                "sample_rate_hz": sr,
                "load_ms": load_ms,
                "avg_tts_rtf": avg_rtf,
                "samples": samples_out,
                "status": "ok",
            })
        except Exception as exc:
            report["tts"].append({"id": tts_id, "tier": tier, "status": "error", "error": str(exc)})

    # 2. STT benchmark: Moonshine Tiny (4 GB) vs Whisper Base (8 GB) vs Distil-Whisper Small (16 GB)
    # Resample ref wavs to 16 kHz mono for fair STT input.
    stt_wavs: dict[str, Path] = {}
    import wave

    import numpy as np

    for key, src in ref_wavs.items():
        with wave.open(str(src), "rb") as wf:
            sr = wf.getframerate()
            raw = wf.readframes(wf.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        if sr != 16000 and arr.size > 0:
            n_out = int(round(arr.size * 16000.0 / sr))
            arr = np.interp(
                np.linspace(0, arr.size - 1, n_out),
                np.arange(arr.size),
                arr,
            )
        dst = TMP_DIR / f"stt_in_{key}_16k.wav"
        with wave.open(str(dst), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(np.clip(arr, -32768, 32767).astype(np.int16).tobytes())
        stt_wavs[key] = dst

    for stt_id, tier in (
        ("moonshine-tiny", "4gb"),
        ("whisper-base", "8gb"),
        ("whisper-distil-small", "12-16gb+"),
        ("parakeet-tdt-0.6b-v3", "12-16gb+ (default)"),
    ):
        sdir = mgr.resolve_stt_dir(stt_id)
        if sdir is None:
            report["stt"].append({"id": stt_id, "tier": tier, "status": "missing"})
            continue
        engine = infer_stt_engine(sdir)
        # Cold transient subprocess measurement on first prompt
        cold_worker = SubprocessSttWorker(model_dir=sdir, engine=engine, num_threads=4)
        warm_worker = WarmSttWorker(model_dir=sdir, engine=engine, num_threads=4)
        cold_text, cold_m = cold_worker.transcribe_with_metrics(stt_wavs["pugh"])
        items = []
        for key, ref_text in PROMPTS:
            hyp, wm = warm_worker.transcribe_with_metrics(stt_wavs[key])
            ov = _word_overlap(ref_text, hyp)
            items.append({
                "prompt": key,
                "reference": ref_text,
                "transcript": hyp,
                "word_overlap": ov,
                "warm_elapsed_ms": round(float(wm["elapsed_s"]) * 1000, 1),
                "warm_rtf": wm["stt_rtf"],
            })
        avg_ov = round(sum(i["word_overlap"] for i in items) / len(items), 3)
        avg_rtf = round(sum(i["warm_rtf"] for i in items) / len(items), 3)
        report["stt"].append({
            "id": stt_id,
            "tier": tier,
            "engine": engine,
            "cold_subprocess_ms": round(float(cold_m["elapsed_s"]) * 1000, 1),
            "cold_transient_ram_mb": cold_m["transient_ram_mb"],
            "cold_leaked_ram_mb": cold_m["leaked_ram_mb"],
            "cold_pugh_transcript": cold_text,
            "avg_word_overlap": avg_ov,
            "avg_warm_rtf": avg_rtf,
            "items": items,
            "status": "ok",
        })

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"SAVED: {OUT_JSON}")
    print(
        "TTS:",
        [
            (x["id"], x.get("status"), x.get("sample_rate_hz"), x.get("avg_tts_rtf"))
            for x in report["tts"]
        ],
    )
    print(
        "STT:",
        [
            (
                x["id"],
                x.get("status"),
                x.get("avg_word_overlap"),
                x.get("avg_warm_rtf"),
                x.get("cold_transient_ram_mb"),
            )
            for x in report["stt"]
        ],
    )


if __name__ == "__main__":
    main()
