"""KV-cache session persistence and async save job routes for N.A.D.I.A. gateway."""

from __future__ import annotations

import asyncio
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any

import anyio
import httpx
from fastapi import FastAPI, HTTPException
from nadia_memory import KvSessionStore, SessionSaveCancelled


def register_session_routes(
    app: FastAPI,
    *,
    kv_store: KvSessionStore,
    resolved_slot_dir: Path,
    upstream_url: str | None,
) -> None:
    """Attach /nadia/sessions endpoints to the FastAPI gateway."""
    save_jobs: dict[str, dict[str, Any]] = {}
    save_cancel_events: dict[str, threading.Event] = {}
    save_tasks: set[asyncio.Task[None]] = set()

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
