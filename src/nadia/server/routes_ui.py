"""Companion UI, customizable mascot pack, theme, prefs & browser-voice gateway routes."""

from __future__ import annotations

import mimetypes
import tempfile
from pathlib import Path
from typing import Any

import anyio
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from nadia_profiler import HardwareProfile
from nadia_voice import (
    SherpaOnnxTts,
    SileroVadGatekeeper,
    SubprocessSttWorker,
    VoiceSidecarManager,
    WarmSttWorker,
    infer_stt_engine,
    select_voice_profile,
)

from nadia.ui.mascots import (
    BUILTIN_ACCESSORIES,
    BUILTIN_THEMES,
    UiPreferences,
    discover_mascot_packs,
    load_mascot_pack,
    load_ui_prefs,
    resolve_pack_asset,
    save_ui_prefs,
)

_STATIC_DIR = Path(__file__).resolve().parent.parent / "ui" / "static"
_ALLOWED_STATIC_EXTS: set[str] = {".css", ".js", ".svg", ".png", ".html", ".json"}
_MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MiB safety cap for mic uploads


def _resolve_tier_voice_dirs(
    mgr: VoiceSidecarManager,
    ram_tier: str,
    stt_choice: str = "auto",
    tts_choice: str = "auto",
) -> tuple[Path | None, Path | None, dict[str, Any]]:
    prof = select_voice_profile(ram_tier)
    if stt_choice.strip().lower() == "auto":
        stt_dir = mgr.resolve_stt_dir(prof["stt_id"]) or mgr.resolve_stt_dir("auto")
    else:
        stt_dir = mgr.resolve_stt_dir(stt_choice)
    if tts_choice.strip().lower() == "auto":
        tts_dir = mgr.resolve_tts_dir(prof["tts_id"]) or mgr.resolve_tts_dir("auto")
    else:
        tts_dir = mgr.resolve_tts_dir(tts_choice)
    return stt_dir, tts_dir, prof


def register_ui_routes(
    app: FastAPI,
    *,
    host_profile: HardwareProfile,
    nadia_home: Path,
) -> None:
    """Attach Companion UI, mascot pack APIs, prefs, and browser-voice routes."""
    ram_tier = host_profile.ram_tier.value
    warm_enabled = host_profile.total_ram_gb >= 11.5
    cached_stt: dict[str, Any] = {"dir": None, "worker": None}
    cached_tts: dict[str, Any] = {"dir": None, "engine": None}

    @app.get("/", include_in_schema=False)
    async def ui_root_redirect() -> RedirectResponse:
        return RedirectResponse(url="/ui")

    @app.get("/ui", include_in_schema=False)
    async def ui_index() -> HTMLResponse:
        index_path = _STATIC_DIR / "index.html"
        if not index_path.is_file():
            raise HTTPException(status_code=404, detail="Companion UI assets missing.")
        return HTMLResponse(
            content=index_path.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/ui/static/{filename}", include_in_schema=False)
    async def ui_static_file(filename: str) -> FileResponse:
        if not filename or "/" in filename or "\\" in filename or ".." in filename:
            raise HTTPException(status_code=403, detail="Forbidden static asset path.")
        if Path(filename).suffix.lower() not in _ALLOWED_STATIC_EXTS:
            raise HTTPException(status_code=403, detail="Disallowed static asset extension.")
        root = _STATIC_DIR.resolve()
        candidate = (root / filename).resolve()
        if root not in candidate.parents or not candidate.is_file():
            raise HTTPException(status_code=404, detail=f"Static asset not found: {filename}")
        media_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        return FileResponse(
            candidate,
            media_type=media_type,
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/nadia/ui/mascots")
    async def ui_mascots_list() -> dict[str, Any]:
        packs = discover_mascot_packs(nadia_home=nadia_home)
        items = [
            {
                "id": p.id,
                "name": p.name,
                "author": p.author,
                "version": p.version,
                "description": p.description,
                "builtin": p.builtin,
                "sprite_mode": p.sprite_mode,
                "persona_name": p.persona_name,
                "default_theme": p.default_theme,
                "default_accessory": p.default_accessory,
            }
            for p in packs
        ]
        return {"count": len(items), "mascots": items}

    @app.get("/nadia/ui/mascots/{pack_id}")
    async def ui_mascot_detail(pack_id: str) -> dict[str, Any]:
        pack = load_mascot_pack(pack_id, nadia_home=nadia_home)
        if pack is None:
            raise HTTPException(status_code=404, detail=f"Mascot pack not found: {pack_id}")
        return pack.model_dump(mode="json")

    @app.get("/nadia/ui/mascots/{pack_id}/asset/{filename}")
    async def ui_mascot_asset(pack_id: str, filename: str) -> FileResponse:
        try:
            asset_path = resolve_pack_asset(pack_id, filename, nadia_home=nadia_home)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        media_type = mimetypes.guess_type(asset_path.name)[0] or "application/octet-stream"
        return FileResponse(asset_path, media_type=media_type)

    @app.get("/nadia/ui/themes")
    async def ui_themes() -> dict[str, Any]:
        return {
            "themes": [t.model_dump(mode="json") for t in BUILTIN_THEMES],
            "accessories": BUILTIN_ACCESSORIES,
        }

    @app.get("/nadia/ui/prefs")
    async def ui_get_prefs() -> dict[str, Any]:
        return load_ui_prefs(nadia_home=nadia_home).model_dump(mode="json")

    @app.post("/nadia/ui/prefs")
    async def ui_save_prefs(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        current = load_ui_prefs(nadia_home=nadia_home).model_dump(mode="json")
        current.update({k: v for k, v in body.items() if k in UiPreferences.model_fields})
        prefs = UiPreferences.model_validate(current)
        saved = save_ui_prefs(prefs, nadia_home=nadia_home)
        return saved.model_dump(mode="json")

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

    @app.post("/nadia/voice/speak")
    async def ui_voice_speak(request: Request) -> Response:
        body: dict[str, Any] = await request.json()
        text = str(body.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Provide non-empty 'text'.")
        tts_choice = str(body.get("tts") or "auto")
        mgr = VoiceSidecarManager()
        _, tts_dir, _ = _resolve_tier_voice_dirs(mgr, ram_tier, tts_choice=tts_choice)
        if tts_dir is None:
            raise HTTPException(
                status_code=503,
                detail="Voice TTS sidecar missing. Run 'nadia voice setup'.",
            )

        def _synth() -> tuple[bytes, str, float, float]:
            if warm_enabled:
                if cached_tts["dir"] != tts_dir or cached_tts["engine"] is None:
                    cached_tts["engine"] = SherpaOnnxTts(model_dir=tts_dir)
                    cached_tts["dir"] = tts_dir
                tts = cached_tts["engine"]
            else:
                tts = SherpaOnnxTts(model_dir=tts_dir)
            with tempfile.TemporaryDirectory(prefix="nadia_ui_tts_") as tmp:
                out_wav = Path(tmp) / "reply.wav"
                path, synth_ms, _audio_s, rtf = tts.synthesize_with_metrics(text, out_wav)
                return path.read_bytes(), str(tts.engine), float(synth_ms), float(rtf)

        wav_bytes, engine_used, synth_ms, rtf = await anyio.to_thread.run_sync(_synth)
        return Response(
            content=wav_bytes,
            media_type="audio/wav",
            headers={
                "X-NADIA-TTS-Engine": engine_used,
                "X-NADIA-TTS-RTF": f"{rtf:.3f}",
                "X-NADIA-TTS-MS": f"{synth_ms:.1f}",
                "Cache-Control": "no-store",
            },
        )
