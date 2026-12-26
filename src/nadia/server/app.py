"""OpenAI-compatible local API gateway with SSE streaming, web search, and QNN NPU."""

from __future__ import annotations

import os
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
import psutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from nadia_compute import run_qnn_prompt
from nadia_profiler import HardwareProfile, compute_memory_budget, probe_hardware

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
) -> FastAPI:
    """Create a FastAPI gateway wrapping a local N.A.D.I.A. backend or in-process QNN NPU."""
    host_profile = profile if profile is not None else probe_hardware()
    mem_budget = compute_memory_budget(host_profile)
    catalog = load_catalog()
    metrics: dict[str, float | int] = {"requests": 0, "last_tok_s": 0.0}
    in_process_qnn = plan is not None and plan.backend == "qnn"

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
        search_hits = []
        if use_search:
            messages = list(payload.get("messages") or [])
            query = _last_user_text(messages)
            if query:
                search_hits = search_web_live(query, max_results=4)
                if search_hits:
                    ctx_msg = {
                        "role": "system",
                        "content": format_search_context(query, search_hits),
                    }
                    payload["messages"] = [ctx_msg, *messages]

        if in_process_qnn and plan is not None:
            messages = list(payload.get("messages") or [])
            sys_parts = [str(m.get("content", "")) for m in messages if m.get("role") == "system"]
            user_text = _last_user_text(messages)
            max_toks = int(payload.get("max_tokens", 128))
            result = run_qnn_prompt(
                model_dir=plan.model_path,
                prompt=user_text,
                max_tokens=max_toks,
                system_prompt="\n".join(sys_parts) if sys_parts else None,
            )
            metrics["requests"] = int(metrics["requests"]) + 1
            metrics["last_tok_s"] = result["decode_tok_s"]
            body: dict[str, Any] = {
                "id": f"chatcmpl-qnn-{int(time.time())}",
                "object": "chat.completion",
                "created": int(time.time()),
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
            return JSONResponse(status_code=200, content=body)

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
            usage = body.get("usage")
            if isinstance(usage, dict) and isinstance(usage.get("completion_tokens"), (int, float)):
                metrics["last_tok_s"] = round(float(usage["completion_tokens"]) / elapsed, 2)
            if search_hits:
                body["nadia_sources"] = [r.model_dump() for r in search_hits]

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

    @app.get("/nadia/telemetry")
    async def nadia_telemetry() -> dict[str, Any]:
        vm = psutil.virtual_memory()
        gw_rss_gb = round(psutil.Process(os.getpid()).memory_info().rss / (1024**3), 3)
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

        return {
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

    return app
