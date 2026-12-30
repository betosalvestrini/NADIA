"""Phase 6A FastAPI endpoints for inspecting and managing multi-model pool slots."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from nadia_profiler import HardwareProfile

from nadia.deploy.pool import ModelPoolManager, is_multi_model_capable


def register_pool_routes(
    app: FastAPI,
    *,
    host_profile: HardwareProfile,
    model_pool: ModelPoolManager | None = None,
    runtime_ctx: dict[str, Any] | None = None,
) -> None:
    """Attach `/nadia/models/pool*` routes (zero overhead when `model_pool` is None)."""

    def _require_pool() -> ModelPoolManager:
        if model_pool is None:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Multi-model pool is not enabled on this gateway instance. "
                    "Start with 'nadia serve <model> --pool ...' on >= 24 GB RAM / >= 12 GB VRAM."
                ),
            )
        return model_pool

    @app.get("/nadia/models/pool")
    async def pool_status() -> dict[str, Any]:
        if model_pool is not None:
            return model_pool.status_summary()
        cur_plan = (runtime_ctx or {}).get("plan")
        slots: list[dict[str, Any]] = []
        if cur_plan is not None:
            slots.append(
                {
                    "slot_id": "primary",
                    "model_id": cur_plan.model.id,
                    "role": "general",
                    "backend": cur_plan.backend,
                    "pinned": True,
                    "status": "ready",
                }
            )
        return {
            "multi_model_capable": is_multi_model_capable(host_profile),
            "ram_budget_gb": round(host_profile.available_ram_gb * 0.80, 2),
            "ram_used_gb": cur_plan.est_ram_gb if cur_plan is not None else 0.0,
            "ram_remaining_gb": None,
            "vram_budget_gb": None,
            "vram_used_gb": 0.0,
            "vram_remaining_gb": None,
            "slots": slots,
        }

    @app.post("/nadia/models/pool/load")
    async def pool_load(request: Request) -> dict[str, Any]:
        pool = _require_pool()
        body: dict[str, Any] = await request.json()
        model_id = str(body.get("model_id") or "").strip()
        if not model_id:
            raise HTTPException(status_code=400, detail="Provide 'model_id'.")
        role = str(body.get("role") or "general").strip().lower()
        pinned = bool(body.get("pinned", False))
        ctx_tokens = int(body["ctx_tokens"]) if body.get("ctx_tokens") else None
        kv_quant = str(body["kv_quant"]) if body.get("kv_quant") else None
        offload = str(body.get("offload") or "auto")
        try:
            slot = pool.load_slot(
                model_id,
                role=role,  # type: ignore[arg-type]
                pinned=pinned,
                ctx_override=ctx_tokens,
                kv_quant=kv_quant,
                offload=offload,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except MemoryError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {"status": "loaded", "slot": slot.model_dump(mode="json")}

    @app.post("/nadia/models/pool/pin")
    async def pool_pin(request: Request) -> dict[str, Any]:
        pool = _require_pool()
        body: dict[str, Any] = await request.json()
        slot_id = str(body.get("slot_id") or "").strip()
        pinned = bool(body.get("pinned", True))
        try:
            slot = pool.pin_slot(slot_id, pinned)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"status": "updated", "slot": slot.model_dump(mode="json")}

    @app.delete("/nadia/models/pool/{slot_id}")
    async def pool_unload(slot_id: str) -> dict[str, Any]:
        pool = _require_pool()
        ok = pool.unload_slot(slot_id)
        if not ok:
            raise HTTPException(status_code=404, detail=f"Slot '{slot_id}' not found.")
        return {"status": "unloaded", "slot_id": slot_id}
