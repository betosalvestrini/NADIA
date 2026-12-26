"""OpenAI-compatible local API gateway with SSE streaming and backend RSS telemetry."""

from __future__ import annotations

import os
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx
import psutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from nadia_profiler import HardwareProfile, compute_memory_budget, probe_hardware

from nadia import __version__
from nadia.catalog.recommender import load_catalog, recommend_models
from nadia.catalog.sidecars import (
    SidecarKind,
    recommend_full_stack,
    recommend_sidecars,
)
from nadia.deploy.planner import DeploymentPlan


def _read_rss_gb(pid: int | None) -> float | None:
    if pid is None:
        return None
    try:
        return round(psutil.Process(pid).memory_info().rss / (1024**3), 3)
    except (psutil.Error, OSError):
        return None


def create_app(
    plan: DeploymentPlan | None = None,
    profile: HardwareProfile | None = None,
    upstream_url: str | None = None,
    backend_pid: int | None = None,
) -> FastAPI:
    """Create a FastAPI gateway wrapping a local N.A.D.I.A. backend process."""
    host_profile = profile if profile is not None else probe_hardware()
    mem_budget = compute_memory_budget(host_profile)
    catalog = load_catalog()
    metrics: dict[str, float | int] = {"requests": 0, "last_tok_s": 0.0}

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
            "upstream_configured": upstream_url is not None,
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

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request) -> Any:
        if not upstream_url:
            raise HTTPException(
                status_code=503,
                detail=(
                    "No upstream inference backend process is attached. Launch via "
                    "'nadia serve <model-id>' with an installed native backend binary."
                ),
            )

        payload: dict[str, Any] = await request.json()
        if (
            plan is not None
            and plan.model.supports_thinking_toggle
            and plan.thinking_disabled
            and "think" not in payload
        ):
            payload["think"] = False

        target = f"{upstream_url.rstrip('/')}/v1/chat/completions"

        # Support SSE streaming pass-through when caller requests stream: true.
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

        usage = body.get("usage") if isinstance(body, dict) else None
        if isinstance(usage, dict) and isinstance(usage.get("completion_tokens"), (int, float)):
            metrics["last_tok_s"] = round(float(usage["completion_tokens"]) / elapsed, 2)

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
