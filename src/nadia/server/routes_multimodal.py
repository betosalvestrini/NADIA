"""Multimodal (optical archive/OCR, voice I/O) and assistant tool routes for N.A.D.I.A."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import anyio
from fastapi import FastAPI, HTTPException, Request
from nadia_vision import (
    OpticalMemoryIndex,
    SubprocessOcrWorker,
    archive_conversation_turns,
    evaluate_optical_recall_gate,
)
from nadia_voice import (
    LocalVoiceOrchestrator,
    SherpaOnnxTts,
    SileroVadGatekeeper,
    SubprocessSttWorker,
    VoiceSidecarManager,
    infer_stt_engine,
)

from nadia.tools.assistant_tools import route_assistant_tool
from nadia.tools.guardrails import (
    DEFAULT_TOOL_MANAGER,
    ToolPolicy,
    execute_guarded_tool,
    read_audit_log,
)


def register_multimodal_routes(
    app: FastAPI,
    *,
    optical_index: OpticalMemoryIndex,
    nadia_home: Path,
    upstream_url: str | None,
    model_id: str,
    budget_gb: float,
    tool_policy: ToolPolicy | None = None,
) -> None:
    """Attach /nadia/archive*, /nadia/ocr, /nadia/recall, /nadia/voice/*, and /nadia/tools."""
    pol = tool_policy if tool_policy is not None else ToolPolicy()

    @app.get("/nadia/tools")
    async def nadia_tools_list() -> dict[str, Any]:
        rows = DEFAULT_TOOL_MANAGER.status_snapshot(policy=pol)
        hot_count = sum(1 for r in rows if r["temperature"] == "hot")
        cold_count = sum(1 for r in rows if r["temperature"] == "cold")
        cold_loaded = sum(1 for r in rows if r["temperature"] == "cold" and r["loaded"])
        return {
            "count": len(rows),
            "hot_count": hot_count,
            "cold_count": cold_count,
            "cold_loaded_count": cold_loaded,
            "tools": rows,
        }

    @app.post("/nadia/tools/unload")
    async def nadia_tools_unload() -> dict[str, Any]:
        evicted = DEFAULT_TOOL_MANAGER.unload_all_cold()
        return {"status": "ok", "unloaded": evicted, "count": len(evicted)}

    @app.get("/nadia/tools/audit")
    async def nadia_tools_audit(limit: int = 20) -> dict[str, Any]:
        entries = read_audit_log(limit=limit, policy=pol)
        return {"count": len(entries), "entries": entries}

    @app.post("/nadia/tools/run")
    async def nadia_tools_run(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        name = str(body.get("name") or "").strip()
        if name:
            args = body.get("args") or {}
            res = await anyio.to_thread.run_sync(
                lambda: execute_guarded_tool(name, dict(args), policy=pol)
            )
            return {"matched": True, "result": res.model_dump(mode="json")}
        query = str(body.get("query") or "").strip()
        if not query:
            raise HTTPException(status_code=400, detail="Provide non-empty 'query' or 'name'.")
        res = await anyio.to_thread.run_sync(route_assistant_tool, query)
        if res is None:
            return {"matched": False, "result": None}
        return {"matched": True, "result": res.model_dump(mode="json")}

    @app.post("/nadia/archive")
    async def nadia_archive(request: Request) -> dict[str, Any]:
        item: dict[str, Any] = await request.json()
        page = optical_index.archive_page(
            page_id=str(item["page_id"]),
            session_id=str(item.get("session_id", "default")),
            turn_range=str(item.get("turn_range", "0-0")),
            image_path=str(item.get("image_path", "")),
            tags=[str(t) for t in (item.get("tags") or [])],
            summary=str(item.get("summary", "")),
            source_id=item.get("source_id"),
            content_hash=item.get("content_hash"),
            confidence=item.get("confidence"),
        )
        return {"status": "archived", "page": page.model_dump(mode="json")}

    @app.post("/nadia/archive/render")
    async def nadia_archive_render(request: Request) -> dict[str, Any]:
        item: dict[str, Any] = await request.json()
        session_id = str(item.get("session_id", "default"))
        turn_range = str(item.get("turn_range", "0-0"))
        turns = item.get("turns") or item.get("text") or ""
        tags = [str(t) for t in (item.get("tags") or [])]
        summary = str(item.get("summary", ""))
        page_id_prefix = item.get("page_id")
        pages = await anyio.to_thread.run_sync(
            lambda: archive_conversation_turns(
                optical_index,
                session_id=session_id,
                turns=turns,
                turn_range=turn_range,
                page_id_prefix=str(page_id_prefix) if page_id_prefix else None,
                tags=tags,
                summary=summary,
            )
        )
        return {
            "status": "archived",
            "count": len(pages),
            "pages": [p.model_dump(mode="json") for p in pages],
        }

    @app.post("/nadia/ocr")
    async def nadia_ocr(request: Request) -> dict[str, Any]:
        item: dict[str, Any] = await request.json()
        page_id = str(item.get("page_id") or "ad-hoc")
        engine = str(item.get("engine") or "auto")
        img_str = item.get("image_path")
        if not img_str and page_id != "ad-hoc":
            matched = [p for p in optical_index.list_pages() if p.page_id == page_id]
            if not matched:
                raise HTTPException(status_code=404, detail=f"Archived page not found: {page_id}")
            img_str = matched[0].image_path
        if not img_str:
            raise HTTPException(status_code=400, detail="Provide 'page_id' or 'image_path'.")

        worker = SubprocessOcrWorker(engine=engine)
        try:
            rec = await anyio.to_thread.run_sync(worker.extract_text, Path(img_str), page_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (RuntimeError, ValueError, TimeoutError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc

        gate = evaluate_optical_recall_gate(
            engine_id=worker.last_engine or engine,
            transient_ram_mb=rec.transient_ram_mb,
            leaked_ram_mb=worker.last_leaked_ram_mb,
        )
        return {
            "status": "ok",
            "engine": worker.last_engine or engine,
            "elapsed_ms": worker.last_elapsed_ms,
            "result": rec.model_dump(mode="json"),
            "leaked_ram_mb": worker.last_leaked_ram_mb,
            "gate": gate.model_dump(mode="json"),
        }

    @app.get("/nadia/recall")
    async def nadia_recall(
        q: str,
        limit: int = 3,
        session_id: str | None = None,
        run_ocr: bool = False,
        ocr_engine: str = "auto",
    ) -> dict[str, Any]:
        clamped = max(1, min(limit, 10))
        if run_ocr:
            worker = SubprocessOcrWorker(engine=ocr_engine)
            pairs = await anyio.to_thread.run_sync(
                lambda: optical_index.recall_with_ocr(
                    q, worker=worker, session_id=session_id, limit=clamped
                )
            )
            return {
                "query": q,
                "count": len(pairs),
                "run_ocr": True,
                "pages": [
                    {
                        **p.model_dump(mode="json"),
                        "ocr": r.model_dump(mode="json") if r is not None else None,
                    }
                    for p, r in pairs
                ],
            }
        pages = optical_index.search(q, session_id=session_id, limit=clamped)
        return {
            "query": q,
            "count": len(pages),
            "run_ocr": False,
            "pages": [p.model_dump(mode="json") for p in pages],
        }

    @app.post("/nadia/voice/transcribe")
    async def nadia_voice_transcribe(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        wav_path_str = body.get("audio_path")
        if not wav_path_str:
            raise HTTPException(status_code=400, detail="Provide 'audio_path' to a WAV file.")
        stt_choice = str(body.get("engine") or "auto")
        mgr = VoiceSidecarManager()
        stt_dir = mgr.resolve_stt_dir(stt_choice)
        if stt_dir is None:
            raise HTTPException(
                status_code=503,
                detail=f"Voice STT sidecar '{stt_choice}' missing. Run 'nadia voice setup'.",
            )
        vad = SileroVadGatekeeper(model_path=mgr.resolve_vad_path())
        wav_path = Path(str(wav_path_str))
        if not wav_path.is_file():
            raise HTTPException(status_code=404, detail=f"Audio file not found: {wav_path}")

        vad_res = await anyio.to_thread.run_sync(vad.detect_speech_wav, wav_path)
        if not vad_res["has_speech"]:
            return {"speech_detected": False, "vad": vad_res, "text": "", "metrics": {}}

        worker = SubprocessSttWorker(model_dir=stt_dir, engine=infer_stt_engine(stt_dir))
        text, metrics = await anyio.to_thread.run_sync(worker.transcribe_with_metrics, wav_path)
        return {"speech_detected": True, "vad": vad_res, "text": text, "metrics": metrics}

    @app.post("/nadia/voice/synthesize")
    async def nadia_voice_synthesize(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        text = str(body.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Provide non-empty 'text'.")
        out_path = Path(str(body.get("output_path") or (nadia_home / "voice_out.wav")))
        tts_choice = str(body.get("tts") or "auto")
        voice_choice = str(body.get("voice") or "auto")
        gender_choice = str(body.get("gender") or "female")
        speed_choice = max(0.75, min(1.35, float(body.get("speed") or 1.0)))
        mgr = VoiceSidecarManager()
        from nadia_voice import resolve_voice_target

        target = resolve_voice_target(
            mgr, "16gb", voice_id=voice_choice, gender=gender_choice, tts_choice=tts_choice
        )
        tts_dir = target["tts_dir"]
        if tts_dir is None:
            raise HTTPException(
                status_code=503, detail="Voice TTS sidecar missing. Run 'nadia voice setup'."
            )
        tts = SherpaOnnxTts(
            model_dir=tts_dir,
            voice=str(target["voice"]),
            speaker_id=int(target["speaker_id"]),
            speed=speed_choice,
        )
        path, synth_ms, audio_s, rtf = await anyio.to_thread.run_sync(
            tts.synthesize_with_metrics, text, out_path
        )
        return {
            "status": "ok",
            "engine": tts.engine,
            "voice": str(target["voice"]),
            "gender": str(target["gender"]),
            "output_path": str(path),
            "synth_ms": synth_ms,
            "audio_s": audio_s,
            "tts_rtf": rtf,
        }

    @app.post("/nadia/voice/turn")
    async def nadia_voice_turn(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        wav_path_str = body.get("audio_path")
        if not wav_path_str:
            raise HTTPException(status_code=400, detail="Provide 'audio_path' to a WAV file.")
        out_path = Path(str(body.get("output_path") or (nadia_home / "voice_reply.wav")))
        llm_url = str(body.get("llm_url") or upstream_url or "http://127.0.0.1:8080")
        stt_choice = str(body.get("engine") or "auto")
        tts_choice = str(body.get("tts") or "auto")
        max_tokens = int(body.get("max_tokens", 128))

        mgr = VoiceSidecarManager()
        stt_dir = mgr.resolve_stt_dir(stt_choice)
        if stt_dir is None:
            raise HTTPException(
                status_code=503,
                detail=f"Voice STT sidecar '{stt_choice}' missing. Run 'nadia voice setup'.",
            )
        tts_dir = mgr.resolve_tts_dir(tts_choice)
        if tts_dir is None:
            raise HTTPException(
                status_code=503, detail="Voice TTS sidecar missing. Run 'nadia voice setup'."
            )
        orch = LocalVoiceOrchestrator(
            vad=SileroVadGatekeeper(model_path=mgr.resolve_vad_path()),
            stt=SubprocessSttWorker(model_dir=stt_dir, engine=infer_stt_engine(stt_dir)),
            tts=SherpaOnnxTts(model_dir=tts_dir),
            llm_base_url=llm_url,
            model_id=model_id,
            budget_gb=budget_gb,
        )
        return await anyio.to_thread.run_sync(
            orch.run_turn_detailed, Path(str(wav_path_str)), out_path, max_tokens
        )
