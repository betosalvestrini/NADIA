"""Phase 6A: Deterministic task-aware router across warm `ModelPoolManager` slots."""

from __future__ import annotations

from typing import Any

from nadia_router import classify_prompt_task

from nadia.deploy.pool import ModelPoolManager, ModelSlot
from nadia.server.chat_proxy import last_user_text


def resolve_pool_slot(
    pool: ModelPoolManager,
    *,
    requested_model: str,
    messages: list[dict[str, Any]],
    task_hint: str | None = None,
    has_tools: bool = False,
) -> tuple[ModelSlot | None, str]:
    """Select the best live slot for a chat request and update LRU recency."""
    slots = [s for s in pool.list_slots() if s.status == "ready" and s.upstream_url]
    if not slots:
        return None, "no_ready_slots"

    req = (requested_model or "").strip()
    if req and req.lower() != "auto":
        for slot in slots:
            if slot.slot_id == req or slot.model_id == req:
                pool.touch_slot(slot.slot_id)
                return slot, "explicit_model"

    if task_hint and task_hint.strip():
        target_role = task_hint.strip().lower()
        reason = f"task_hint:{target_role}"
    else:
        decision = classify_prompt_task(last_user_text(messages), has_tools=has_tools)
        target_role = decision.task
        reason = f"auto:{target_role}"

    for slot in slots:
        if slot.role == target_role:
            pool.touch_slot(slot.slot_id)
            return slot, reason

    for slot in slots:
        if slot.role == "general":
            pool.touch_slot(slot.slot_id)
            return slot, f"fallback_general:{target_role}"

    chosen = slots[0]
    pool.touch_slot(chosen.slot_id)
    return chosen, f"fallback_first:{target_role}"
