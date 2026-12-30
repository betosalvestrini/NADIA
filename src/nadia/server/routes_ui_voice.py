"""Focused FastAPI routes for Companion UI voice I/O & lightweight multi-voice presets."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import anyio
from fastapi import FastAPI, HTTPException, Request, Response
from nadia_voice import (
    SIDECAR_SPECS,
    SherpaOnnxTts,
    SileroVadGatekeeper,
    SubprocessSttWorker,
    VoiceSidecarManager,
    WarmSttWorker,
    infer_stt_engine,
    list_voice_presets,
    resolve_voice_target,
    select_voice_profile,
)

from nadia.ui.mascots import load_ui_prefs

_MAX_AUDIO_BYTES = 10 * 1024 * 1024


def _resolve_tier_voice_dirs(
    mgr: VoiceSidecarManager,
    ram_tier: str,
    *,
    stt_choice: str = "auto",
    tts_choice: str = "auto",
) -> tuple[Path | None, Path | None, dict[str, Any]]:
    prof = select_voice_profile(ram_tier)
    stt_dir = (
        (mgr.resolve_stt_dir(prof["stt_id"]) or mgr.resolve_stt_dir("auto"))
        if stt_choice.strip().lower() == "auto"
        else mgr.resolve_stt_dir(stt_choice)
    )
    tts_dir = (
        (mgr.resolve_tts_dir(prof["tts_id"]) or mgr.resolve_tts_dir("auto"))
        if tts_choice.strip().lower() == "auto"
        else mgr.resolve_tts_dir(tts_choice)
    )
    return stt_dir, tts_dir, prof


def register_ui_voice_routes(
    app: FastAPI,
    *,
    nadia_home: Path,
    ram_tier: str,
    warm_enabled: bool,
    cached_stt: dict[str, Any],
    cached_tts: dict[str, Any],
) -> None:
    """Register `/nadia/voice/*` endpoints for Companion UI."""

    @app.post("/nadia/voice/transcribe-bytes")
    async def ui_voice_transcribe_bytes(request: Request) -> dict[str, Any]:
        raw = await request.body()
        if not raw:
            raise HTTPException(status_code=400, detail="Empty audio payload.")
        if len(raw) > _MAX_AUDIO_BYTES:
            raise HTTPException(status_code=413, detail="Audio upload exceeds 10 MiB limit.")

        stt_choice = request.query_params.get("engine", "auto")
        mgr = VoiceSidecarManager()
        stt_dir, _, _ = _resolve_tier_voice_dirs(mgr, ram_tier, stt_choice=stt_choice)
        if stt_dir is None:
            raise HTTPException(
                status_code=503,
                detail="Voice STT sidecar missing. Run 'nadia voice setup'.",
            )
        vad = SileroVadGatekeeper(model_path=mgr.resolve_vad_path())
        engine_name = infer_stt_engine(stt_dir)

        def _run() -> dict[str, Any]:
            with tempfile.TemporaryDirectory(prefix="nadia_ui_stt_") as tmp:
                wav_path = Path(tmp) / "mic.wav"
                wav_path.write_bytes(raw)
                vad_res = vad.detect_speech_wav(wav_path)
                if not vad_res.get("has_speech"):
                    return {
                        "speech_detected": False,
                        "vad": vad_res,
                        "text": "",
                        "metrics": {},
                        "engine": stt_dir.name,
                    }
                if warm_enabled:
                    if cached_stt["dir"] != stt_dir or cached_stt["worker"] is None:
                        cached_stt["worker"] = WarmSttWorker(
                            model_dir=stt_dir, engine=engine_name
                        )
                        cached_stt["dir"] = stt_dir
                    worker = cached_stt["worker"]
                else:
                    worker = SubprocessSttWorker(model_dir=stt_dir, engine=engine_name)
                text, metrics = worker.transcribe_with_metrics(wav_path)
                return {
                    "speech_detected": True,
                    "vad": vad_res,
                    "text": text,
                    "metrics": metrics,
                    "engine": stt_dir.name,
                }

        return await anyio.to_thread.run_sync(_run)

    @app.get("/nadia/voice/voices")
    async def ui_voice_list() -> dict[str, Any]:
        mgr = VoiceSidecarManager()
        prefs = load_ui_prefs(nadia_home=nadia_home)
        return {
            "ram_tier": ram_tier,
            "current": {
                "voice_id": prefs.voice_id,
                "voice_gender": prefs.voice_gender,
                "voice_speed": prefs.voice_speed,
            },
            "voices": list_voice_presets(mgr, ram_tier=ram_tier),
        }

    @app.post("/nadia/voice/install")
    async def ui_voice_install(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        sidecar = str(body.get("sidecar") or "").strip().lower()
        spec = SIDECAR_SPECS.get(sidecar)
        if spec is None or spec.get("kind") != "tts":
            raise HTTPException(status_code=400, detail=f"Unknown TTS sidecar: '{sidecar}'.")
        mgr = VoiceSidecarManager()
        installed_path = await anyio.to_thread.run_sync(mgr.ensure_sidecar, sidecar)
        return {"status": "installed", "sidecar": sidecar, "path": str(installed_path)}

    @app.post("/nadia/voice/speak")
    async def ui_voice_speak(request: Request) -> Response:
        body: dict[str, Any] = await request.json()
        text = str(body.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Provide non-empty 'text'.")
        prefs = load_ui_prefs(nadia_home=nadia_home)
        tts_choice = str(body.get("tts") or "auto")
        voice_choice = str(body.get("voice") or prefs.voice_id or "auto")
        gender_choice = str(body.get("gender") or prefs.voice_gender or "female")
        raw_speed = body.get("speed")
        speed_choice = max(
            0.75, min(1.35, float(raw_speed if raw_speed is not None else prefs.voice_speed))
        )
        mgr = VoiceSidecarManager()
        target = resolve_voice_target(
            mgr, ram_tier, voice_id=voice_choice, gender=gender_choice, tts_choice=tts_choice
        )
        tts_dir = target["tts_dir"]
        if tts_dir is None:
            sid = target["tts_sidecar"]
            raise HTTPException(
                status_code=503,
                detail=(
                    f"Voice '{sid}' not installed. Install it via Customize -> Voice "
                    f"or 'nadia voice setup --voice {sid}'."
                ),
            )
        chosen_voice = str(target["voice"])
        chosen_sid = int(target["speaker_id"])

        def _synth() -> tuple[bytes, str, float, float]:
            if warm_enabled:
                if cached_tts["dir"] != tts_dir or cached_tts["engine"] is None:
                    cached_tts["engine"] = SherpaOnnxTts(model_dir=tts_dir, warmup=True)
                    cached_tts["dir"] = tts_dir
                tts = cached_tts["engine"]
            else:
                tts = SherpaOnnxTts(model_dir=tts_dir)
            with tempfile.TemporaryDirectory(prefix="nadia_ui_tts_") as tmp:
                out_wav = Path(tmp) / "reply.wav"
                path, synth_ms, _audio_s, rtf = tts.synthesize_with_metrics(
                    text,
                    out_wav,
                    voice=chosen_voice,
                    speed=speed_choice,
                    speaker_id=chosen_sid,
                )
                return path.read_bytes(), str(tts.engine), float(synth_ms), float(rtf)

        wav_bytes, engine_used, synth_ms, rtf = await anyio.to_thread.run_sync(_synth)
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={
                "X-NADIA-TTS-Engine": engine_used,
                "X-NADIA-TTS-Voice": chosen_voice,
                "X-NADIA-TTS-RTF": f"{rtf:.3f}",
                "X-NADIA-TTS-MS": f"{synth_ms:.1f}",
                "Cache-Control": "no-store",
            },
        )
