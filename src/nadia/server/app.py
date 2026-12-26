"""OpenAI-compatible local API gateway with SSE streaming, web search, optical recall & QNN."""

from __future__ import annotations

import asyncio
import json
import os
import threading
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import anyio
import httpx
import psutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from nadia_compute import run_qnn_prompt, stream_qnn_prompt
from nadia_memory import ClassLruTracker, KvSessionStore, SessionSaveCancelled
from nadia_profiler import HardwareProfile, compute_memory_budget, probe_hardware
from nadia_vision import (
    OpticalMemoryIndex,
    SubprocessOcrWorker,
    archive_conversation_turns,
    evaluate_optical_recall_gate,
)
from nadia_voice import (
    LocalVoiceOrchestrator,
    PiperOnnxTts,
    SileroVadGatekeeper,
    SubprocessSttWorker,
    VoiceSidecarManager,
)

from nadia import __version__
from nadia.catalog.recommender import load_catalog, recommend_models
from nadia.catalog.sidecars import (
    SidecarKind,
    recommend_full_stack,
    recommend_sidecars,
)
from nadia.deploy.planner import DeploymentPlan
from nadia.tools.web_search import format_search_context, search_web_live


def _read_rss_gb(pid: int | None) -> float | None:
    if pid is None:
        return None
    try:
        return round(psutil.Process(pid).memory_info().rss / (1024**3), 3)
    except (psutil.Error, OSError):
        return None


def _last_user_text(messages: list[dict[str, Any]]) -> str:
    for msg in reversed(messages):
        if msg.get("role") == "user":
            return str(msg.get("content") or "").strip()
    return ""


def create_app(
    plan: DeploymentPlan | None = None,
    profile: HardwareProfile | None = None,
    upstream_url: str | None = None,
    backend_pid: int | None = None,
    web_search_enabled: bool = False,
    optical_recall_enabled: bool = False,
    optical_archive_dir: Path | None = None,
    slot_save_dir: Path | None = None,
    kv_store_dir: Path | None = None,
) -> FastAPI:
    """Create a FastAPI gateway wrapping a local N.A.D.I.A. backend or in-process QNN NPU."""
    host_profile = profile if profile is not None else probe_hardware()
    mem_budget = compute_memory_budget(host_profile)
    catalog = load_catalog()
    metrics: dict[str, float | int] = {"requests": 0, "last_tok_s": 0.0}
    in_process_qnn = plan is not None and plan.backend == "qnn"
    qnn_lock = asyncio.Lock()
    optical_index = OpticalMemoryIndex(optical_archive_dir)
    nadia_home = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    resolved_slot_dir = slot_save_dir or (plan.slot_save_path if plan else None) or (
        nadia_home / "kv_slots"
    )
    kv_store = KvSessionStore(kv_store_dir or (nadia_home / "kv_sessions"))
    kv_store.cleanup_stale_tmp_files()
    save_jobs: dict[str, dict[str, Any]] = {}
    save_cancel_events: dict[str, threading.Event] = {}
    save_tasks: set[asyncio.Task[None]] = set()
    moe_tracker = ClassLruTracker(storage_class=host_profile.storage_class)

    app = FastAPI(
        title="N.A.D.I.A. Local Inference Gateway",
        version=__version__,
        description=(
            "Hardware-aware OpenAI-compatible gateway for 4-16 GB local LLM deployment."
        ),
    )

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "ram_tier": host_profile.ram_tier.value,
            "active_model": plan.model.id if plan else None,
            "active_backend": plan.backend if plan else None,
            "upstream_configured": upstream_url is not None or in_process_qnn,
            "web_search_enabled": web_search_enabled,
            "optical_recall_enabled": optical_recall_enabled,
            "backend_pid": backend_pid,
        }

    @app.get("/v1/models")
    async def list_v1_models() -> dict[str, Any]:
        now = int(time.time())
        if plan is not None:
            data = [
                {
                    "id": plan.model.id,
                    "object": "model",
                    "created": now,
                    "owned_by": "nadia-local",
                    "meta": {
                        "backend": plan.backend,
                        "ctx_tokens": plan.ctx_tokens,
                        "kv_quant": plan.kv_quant,
                    },
                }
            ]
        else:
            recs = recommend_models(host_profile, catalog=catalog)
            data = [
                {
                    "id": rec.model.id,
                    "object": "model",
                    "created": now,
                    "owned_by": "nadia-catalog",
                    "meta": {
                        "status": rec.status.value,
                        "est_tok_s_formula": rec.est_tok_s,
                        "backend": rec.recommended_backend,
                    },
                }
                for rec in recs
            ]
        return {"object": "list", "data": data}

    @app.get("/nadia/search")
    async def nadia_search(q: str, max_results: int = 4) -> dict[str, Any]:
        results = search_web_live(q, max_results=max(1, min(max_results, 8)))
        return {
            "query": q,
            "count": len(results),
            "results": [r.model_dump() for r in results],
        }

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

    def _build_voice_components(
        stt_engine: str = "moonshine",
    ) -> tuple[VoiceSidecarManager, SileroVadGatekeeper, SubprocessSttWorker, PiperOnnxTts]:
        mgr = VoiceSidecarManager()
        vad = SileroVadGatekeeper(model_path=mgr.resolve_vad_path())
        stt_dir = mgr.resolve_stt_dir(stt_engine)
        if stt_dir is None:
            raise HTTPException(
                status_code=503,
                detail=f"Voice STT sidecar '{stt_engine}' not installed. Run 'nadia voice setup'.",
            )
        tts_dir = mgr.resolve_tts_dir()
        if tts_dir is None:
            raise HTTPException(
                status_code=503,
                detail="Voice TTS sidecar not installed. Run 'nadia voice setup'.",
            )
        return vad, stt_dir, tts_dir, mgr  # type: ignore[return-value]

    @app.post("/nadia/voice/transcribe")
    async def nadia_voice_transcribe(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        wav_path_str = body.get("audio_path")
        if not wav_path_str:
            raise HTTPException(status_code=400, detail="Provide 'audio_path' to a WAV file.")
        stt_engine = str(body.get("engine") or "moonshine")
        mgr = VoiceSidecarManager()
        stt_dir = mgr.resolve_stt_dir(stt_engine)
        if stt_dir is None:
            raise HTTPException(
                status_code=503,
                detail=f"Voice STT sidecar '{stt_engine}' missing. Run 'nadia voice setup'.",
            )
        vad = SileroVadGatekeeper(model_path=mgr.resolve_vad_path())
        wav_path = Path(str(wav_path_str))
        if not wav_path.is_file():
            raise HTTPException(status_code=404, detail=f"Audio file not found: {wav_path}")

        vad_res = await anyio.to_thread.run_sync(vad.detect_speech_wav, wav_path)
        if not vad_res["has_speech"]:
            return {"speech_detected": False, "vad": vad_res, "text": "", "metrics": {}}

        worker = SubprocessSttWorker(model_dir=stt_dir, engine=stt_engine)
        text, metrics = await anyio.to_thread.run_sync(worker.transcribe_with_metrics, wav_path)
        return {"speech_detected": True, "vad": vad_res, "text": text, "metrics": metrics}

    @app.post("/nadia/voice/synthesize")
    async def nadia_voice_synthesize(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        text = str(body.get("text") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Provide non-empty 'text'.")
        out_path = Path(str(body.get("output_path") or (nadia_home / "voice_out.wav")))
        mgr = VoiceSidecarManager()
        tts_dir = mgr.resolve_tts_dir()
        if tts_dir is None:
            raise HTTPException(
                status_code=503, detail="Voice TTS sidecar missing. Run 'nadia voice setup'."
            )
        tts = PiperOnnxTts(model_dir=tts_dir)
        path, synth_ms, audio_s, rtf = await anyio.to_thread.run_sync(
            tts.synthesize_with_metrics, text, out_path
        )
        return {
            "status": "ok",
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
        stt_engine = str(body.get("engine") or "moonshine")
        max_tokens = int(body.get("max_tokens", 96))

        vad, stt_dir, tts_dir, _ = _build_voice_components(stt_engine)
        orch = LocalVoiceOrchestrator(
            vad=vad,  # type: ignore[arg-type]
            stt=SubprocessSttWorker(model_dir=stt_dir, engine=stt_engine),  # type: ignore[arg-type]
            tts=PiperOnnxTts(model_dir=tts_dir),  # type: ignore[arg-type]
            llm_base_url=llm_url,
            model_id=plan.model.id if plan else "local",
            budget_gb=mem_budget.total_model_budget_gb,
        )
        return await anyio.to_thread.run_sync(
            orch.run_turn_detailed, Path(str(wav_path_str)), out_path, max_tokens
        )

    @app.get("/nadia/sessions")
    async def nadia_sessions_list() -> dict[str, Any]:
        sessions = kv_store.list_sessions()
        return {
            "count": len(sessions),
            "sessions": [s.model_dump(mode="json") for s in sessions],
        }

    @app.get("/nadia/sessions/jobs/{job_id}")
    async def nadia_session_job_status(job_id: str) -> dict[str, Any]:
        job = save_jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Save job not found: {job_id}")
        return dict(job)

    @app.delete("/nadia/sessions/jobs/{job_id}")
    async def nadia_session_job_cancel(job_id: str) -> dict[str, Any]:
        ev = save_cancel_events.get(job_id)
        job = save_jobs.get(job_id)
        if ev is None or job is None:
            raise HTTPException(status_code=404, detail=f"Save job not found: {job_id}")
        ev.set()
        if job.get("status") in {"queued", "running"}:
            job["status"] = "cancelling"
        return {"status": "cancelling", "job_id": job_id}

    @app.post("/nadia/sessions/{session_id}/save")
    async def nadia_session_save(
        session_id: str,
        level: int = 1,
        codec: str = "lossless",
        compression: str = "auto",
        async_save: bool = False,
        rank_ratio: float = 0.25,
        bits: int = 4,
        k_rank_ratio: float | None = None,
        v_rank_ratio: float | None = None,
        k_bits: int | None = None,
        v_bits: int | None = None,
        sink_tokens: int = 8,
        recent_tokens: int = 64,
    ) -> dict[str, Any]:
        if not upstream_url:
            raise HTTPException(
                status_code=503,
                detail="KV slot persistence requires an upstream llama-server backend.",
            )
        clamped_level = max(1, min(int(level), 9))
        codec_mode = codec.strip().lower()
        if codec_mode not in {"lossless", "kvtc"}:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported codec '{codec}'. Use 'lossless' or 'kvtc'.",
            )
        filename = f"{session_id}.bin"
        target = f"{upstream_url.rstrip('/')}/slots/0?action=save"
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.post(target, json={"filename": filename})
        if resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"Upstream slot save failed ({resp.status_code}): {resp.text[:200]}",
            )
        raw_slot = Path(resolved_slot_dir) / filename
        if not raw_slot.exists():
            raise HTTPException(
                status_code=500,
                detail=f"Expected slot file not found after save: {raw_slot}",
            )

        def _do_save(
            slot_path: Path,
            progress_cb: Any = None,
            cancel_event: threading.Event | None = None,
        ) -> Any:
            if codec_mode == "kvtc":
                return kv_store.save_kvtc_slot_file(
                    session_id,
                    slot_path,
                    rank_ratio=rank_ratio,
                    bits=bits,
                    level=clamped_level,
                    remove_raw=True,
                    k_rank_ratio=k_rank_ratio,
                    v_rank_ratio=v_rank_ratio,
                    k_bits=k_bits,
                    v_bits=v_bits,
                    sink_tokens=sink_tokens,
                    recent_tokens=recent_tokens,
                    progress_cb=progress_cb,
                    cancel_event=cancel_event,
                )
            return kv_store.save_slot_file(
                session_id,
                slot_path,
                level=clamped_level,
                remove_raw=True,
                compression=compression,
                progress_cb=progress_cb,
                cancel_event=cancel_event,
            )

        if async_save:
            job_id = uuid.uuid4().hex[:12]
            job_raw = Path(resolved_slot_dir) / f"{session_id}.{job_id}.raw.bin"
            os.replace(raw_slot, job_raw)
            cancel_ev = threading.Event()
            job_info: dict[str, Any] = {
                "job_id": job_id,
                "session_id": session_id,
                "codec": codec_mode,
                "status": "queued",
                "progress": 0.0,
                "stage": "queued",
                "stats": None,
                "error": None,
                "created_ts": round(time.time(), 3),
                "finished_ts": None,
            }
            save_jobs[job_id] = job_info
            save_cancel_events[job_id] = cancel_ev

            def _on_progress(prog: float, stage: str) -> None:
                job_info["progress"] = prog
                job_info["stage"] = stage

            async def _runner() -> None:
                job_info["status"] = "running"
                try:
                    stats = await anyio.to_thread.run_sync(
                        _do_save, job_raw, _on_progress, cancel_ev
                    )
                    job_info["status"] = "completed"
                    job_info["progress"] = 1.0
                    job_info["stage"] = "done"
                    job_info["stats"] = stats.model_dump(mode="json")
                except SessionSaveCancelled:
                    job_info["status"] = "cancelled"
                    job_info["stage"] = "cancelled"
                except Exception as exc:
                    job_info["status"] = "failed"
                    job_info["stage"] = "failed"
                    job_info["error"] = str(exc)
                finally:
                    job_raw.unlink(missing_ok=True)
                    job_info["finished_ts"] = round(time.time(), 3)

            task = asyncio.create_task(_runner())
            save_tasks.add(task)
            task.add_done_callback(save_tasks.discard)
            return {"status": "queued", "job_id": job_id, "session_id": session_id}

        try:
            stats = await anyio.to_thread.run_sync(_do_save, raw_slot, None, None)
        except (ValueError, ImportError) as exc:
            raw_slot.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"status": "saved", "stats": stats.model_dump(mode="json")}

    @app.delete("/nadia/sessions/{session_id}")
    async def nadia_session_delete(session_id: str) -> dict[str, Any]:
        if not kv_store.delete_session(session_id):
            raise HTTPException(status_code=404, detail=f"Saved KV session not found: {session_id}")
        return {"status": "deleted", "session_id": session_id}

    @app.post("/nadia/sessions/{session_id}/restore")
    async def nadia_session_restore(session_id: str) -> dict[str, Any]:
        if not upstream_url:
            raise HTTPException(
                status_code=503,
                detail="KV slot restore requires an upstream llama-server backend.",
            )
        filename = f"{session_id}.bin"
        raw_slot = Path(resolved_slot_dir) / filename
        try:
            _, decompress_ms = kv_store.restore_slot_file(session_id, raw_slot)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        try:
            target = f"{upstream_url.rstrip('/')}/slots/0?action=restore"
            async with httpx.AsyncClient(timeout=60.0) as client:
                resp = await client.post(target, json={"filename": filename})
        finally:
            raw_slot.unlink(missing_ok=True)
        if resp.status_code != 200:
            raise HTTPException(
                status_code=502,
                detail=f"Upstream slot restore failed ({resp.status_code}): {resp.text[:200]}",
            )
        return {"status": "restored", "session_id": session_id, "decompress_ms": decompress_ms}

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request) -> Any:
        if not upstream_url and not in_process_qnn:
            raise HTTPException(
                status_code=503,
                detail=(
                    "No upstream inference backend process is attached. Launch via "
                    "'nadia serve <model-id>' with an installed native backend binary."
                ),
            )

        payload: dict[str, Any] = await request.json()
        use_search = bool(payload.pop("web_search", web_search_enabled))
        use_optical = bool(payload.pop("optical_recall", optical_recall_enabled))
        use_optical_ocr = bool(payload.pop("optical_ocr", False))
        recalled_pages = []
        search_hits = []
        messages = list(payload.get("messages") or [])
        user_query = _last_user_text(messages)
        context_blocks: list[str] = []

        if use_optical and user_query:
            if use_optical_ocr:
                ocr_worker = SubprocessOcrWorker(engine="auto")
                pairs = await anyio.to_thread.run_sync(
                    lambda: optical_index.recall_with_ocr(
                        user_query, worker=ocr_worker, limit=3
                    )
                )
                recalled_pages = [p for p, _ in pairs]
                snippet_lines = [
                    f"- {r.extracted_text.strip()}"
                    if (r is not None and r.extracted_text.strip())
                    else f"- {p.summary}"
                    for p, r in pairs
                    if (r is not None and r.extracted_text.strip()) or p.summary
                ]
            else:
                recalled_pages = optical_index.search(user_query, limit=3)
                snippet_lines = [f"- {p.summary}" for p in recalled_pages if p.summary]
            if recalled_pages and snippet_lines:
                snippet_block = "Archived snippets:\n" + "\n".join(snippet_lines)
                updated = list(messages)
                for i in range(len(updated) - 1, -1, -1):
                    if updated[i].get("role") == "user":
                        orig = str(updated[i].get("content") or "")
                        updated[i] = {
                            **updated[i],
                            "content": f"{snippet_block}\n\n{orig}",
                        }
                        messages = updated
                        break

        if use_search and user_query:
            search_hits = search_web_live(user_query, max_results=4)
            if search_hits:
                context_blocks.append(format_search_context(user_query, search_hits))

        if context_blocks:
            ctx_msg = {"role": "system", "content": "\n\n".join(context_blocks)}
            payload["messages"] = [ctx_msg, *messages]
        elif recalled_pages:
            payload["messages"] = messages

        if in_process_qnn and plan is not None:
            qnn_messages = list(payload.get("messages") or [])
            max_toks = int(payload.get("max_tokens", 128))
            completion_id = f"chatcmpl-qnn-{int(time.time())}"
            created_ts = int(time.time())

            if payload.get("stream") is True:
                async def _qnn_sse_stream() -> AsyncIterator[bytes]:
                    async with qnn_lock:
                        it = stream_qnn_prompt(
                            model_dir=plan.model_path,
                            messages=qnn_messages,
                            max_tokens=max_toks,
                        )
                        while True:
                            ev = await anyio.to_thread.run_sync(lambda: next(it, None))
                            if ev is None:
                                break
                            if ev["event"] == "token":
                                chunk = {
                                    "id": completion_id,
                                    "object": "chat.completion.chunk",
                                    "created": created_ts,
                                    "model": plan.model.id,
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": {"content": ev["delta"]},
                                            "finish_reason": None,
                                        }
                                    ],
                                }
                                yield f"data: {json.dumps(chunk)}\n\n".encode()
                            elif ev["event"] == "done":
                                m = ev["metrics"]
                                metrics["requests"] = int(metrics["requests"]) + 1
                                metrics["last_tok_s"] = m["decode_tok_s"]
                                final_chunk: dict[str, Any] = {
                                    "id": completion_id,
                                    "object": "chat.completion.chunk",
                                    "created": created_ts,
                                    "model": plan.model.id,
                                    "choices": [
                                        {
                                            "index": 0,
                                            "delta": {},
                                            "finish_reason": "stop",
                                        }
                                    ],
                                    "nadia_timings": m,
                                }
                                if search_hits:
                                    final_chunk["nadia_sources"] = [
                                        r.model_dump() for r in search_hits
                                    ]
                                if recalled_pages:
                                    final_chunk["nadia_recalled_pages"] = [
                                        p.model_dump(mode="json") for p in recalled_pages
                                    ]
                                yield f"data: {json.dumps(final_chunk)}\n\n".encode()
                        yield b"data: [DONE]\n\n"

                return StreamingResponse(_qnn_sse_stream(), media_type="text/event-stream")

            async with qnn_lock:
                result = await anyio.to_thread.run_sync(
                    lambda: run_qnn_prompt(
                        model_dir=plan.model_path,
                        messages=qnn_messages,
                        max_tokens=max_toks,
                    )
                )
            metrics["requests"] = int(metrics["requests"]) + 1
            metrics["last_tok_s"] = result["decode_tok_s"]
            body: dict[str, Any] = {
                "id": completion_id,
                "object": "chat.completion",
                "created": created_ts,
                "model": plan.model.id,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": result["text"]},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": result["prompt_tokens"],
                    "completion_tokens": result["completion_tokens"],
                    "total_tokens": result["prompt_tokens"] + result["completion_tokens"],
                },
                "nadia_timings": result,
            }
            if search_hits:
                body["nadia_sources"] = [r.model_dump() for r in search_hits]
            if recalled_pages:
                body["nadia_recalled_pages"] = [
                    p.model_dump(mode="json") for p in recalled_pages
                ]
            return JSONResponse(status_code=200, content=body)

        payload.setdefault("cache_prompt", True)
        if (
            plan is not None
            and plan.model.supports_thinking_toggle
            and plan.thinking_disabled
            and "think" not in payload
        ):
            payload["think"] = False

        assert upstream_url is not None
        target = f"{upstream_url.rstrip('/')}/v1/chat/completions"

        if payload.get("stream") is True:
            async def _stream_proxy() -> AsyncIterator[bytes]:
                metrics["requests"] = int(metrics["requests"]) + 1
                async with httpx.AsyncClient(timeout=300.0) as client:
                    async with client.stream("POST", target, json=payload) as resp:
                        async for chunk in resp.aiter_bytes():
                            yield chunk

            return StreamingResponse(_stream_proxy(), media_type="text/event-stream")

        start = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=300.0) as client:
                resp = await client.post(target, json=payload)
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Upstream backend request failed: {exc}",
            ) from exc

        elapsed = max(time.perf_counter() - start, 1e-6)
        metrics["requests"] = int(metrics["requests"]) + 1

        try:
            body = resp.json()
        except ValueError as exc:
            raise HTTPException(
                status_code=502,
                detail="Upstream backend returned non-JSON response.",
            ) from exc

        if isinstance(body, dict):
            timings = body.get("timings")
            pred_tps = (
                timings.get("predicted_per_second")
                if isinstance(timings, dict)
                else None
            )
            usage = body.get("usage")
            if isinstance(pred_tps, (int, float)) and pred_tps > 0:
                metrics["last_tok_s"] = round(float(pred_tps), 2)
            elif isinstance(usage, dict) and isinstance(
                usage.get("completion_tokens"), (int, float)
            ):
                metrics["last_tok_s"] = round(float(usage["completion_tokens"]) / elapsed, 2)
            if search_hits:
                body["nadia_sources"] = [r.model_dump() for r in search_hits]
            if recalled_pages:
                body["nadia_recalled_pages"] = [
                    p.model_dump(mode="json") for p in recalled_pages
                ]

        return JSONResponse(status_code=resp.status_code, content=body)

    @app.get("/nadia/probe")
    async def nadia_probe() -> dict[str, Any]:
        return {
            "hardware": host_profile.model_dump(mode="json"),
            "memory_budget": mem_budget.model_dump(mode="json"),
        }

    @app.get("/nadia/recommendations")
    async def nadia_recommendations(
        task: str | None = None,
        include_incompatible: bool = False,
    ) -> dict[str, Any]:
        recs = recommend_models(
            host_profile,
            catalog=catalog,
            task=task,
            include_incompatible=include_incompatible,
        )
        return {
            "ram_tier": host_profile.ram_tier.value,
            "count": len(recs),
            "estimate_note": "est_tok_s values are formula estimates, not measured benchmarks.",
            "recommendations": [r.model_dump(mode="json") for r in recs],
        }

    @app.get("/nadia/sidecars")
    async def nadia_sidecars(
        kind: str | None = None,
        include_incompatible: bool = False,
    ) -> dict[str, Any]:
        kind_enum = SidecarKind(kind.strip().lower()) if kind else None
        recs = recommend_sidecars(
            host_profile,
            kind=kind_enum,
            include_incompatible=include_incompatible,
        )
        return {
            "ram_tier": host_profile.ram_tier.value,
            "count": len(recs),
            "sidecars": [r.model_dump(mode="json") for r in recs],
        }

    @app.get("/nadia/stack")
    async def nadia_stack(task: str | None = None) -> dict[str, Any]:
        return recommend_full_stack(host_profile, task=task).model_dump(mode="json")

    @app.get("/nadia/moe-telemetry")
    async def nadia_moe_telemetry() -> dict[str, Any]:
        snap = moe_tracker.sample_process(backend_pid)
        return {
            "is_moe": bool(plan and plan.model.requires_moe_streaming),
            "offload_mode": plan.offload_mode if plan else None,
            **snap.model_dump(mode="json"),
        }

    @app.get("/nadia/telemetry")
    async def nadia_telemetry() -> dict[str, Any]:
        vm = psutil.virtual_memory()
        gw_rss_gb = round(psutil.Process(os.getpid()).memory_info().rss / (1024**3), 3)
        if in_process_qnn:
            # In-process QNN shares the gateway PID; avoid double-counting RSS.
            backend_rss_gb: float | None = gw_rss_gb
            total_rss_gb = gw_rss_gb
        else:
            backend_rss_gb = _read_rss_gb(backend_pid)
            total_rss_gb = round(gw_rss_gb + (backend_rss_gb or 0.0), 3)
        avail_gb = round(vm.available / (1024**3), 2)
        try:
            swap = psutil.swap_memory()
            swap_used_mb: float | None = round(swap.used / (1024**2), 2)
            swap_percent: float | None = swap.percent
            swap_pressure_warning = avail_gb < 0.75 or swap.percent >= 85.0
        except (RuntimeError, OSError):
            swap_used_mb = None
            swap_percent = None
            swap_pressure_warning = avail_gb < 0.75

        payload_out: dict[str, Any] = {
            "gateway_rss_mb": round(gw_rss_gb * 1024, 2),
            "backend_rss_gb": backend_rss_gb,
            "total_rss_gb": total_rss_gb,
            "system_available_ram_gb": avail_gb,
            "system_ram_percent": vm.percent,
            "swap_used_mb": swap_used_mb,
            "swap_percent": swap_percent,
            "swap_pressure_warning": swap_pressure_warning,
            "active_backend": plan.backend if plan else None,
            "active_model": plan.model.id if plan else None,
            "requests_served": metrics["requests"],
            "last_tok_s": metrics["last_tok_s"],
        }
        if plan is not None and plan.model.requires_moe_streaming:
            payload_out["moe_telemetry"] = moe_tracker.sample_process(backend_pid).model_dump(
                mode="json"
            )
        return payload_out

    return app
