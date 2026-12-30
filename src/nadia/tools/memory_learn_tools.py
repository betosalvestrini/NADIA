"""COLD LLM tools for Phase 16A adaptive user memory & deterministic corrections."""

from __future__ import annotations

from nadia.memory_learn import LearnedMemoryStore
from nadia.tools.personal_tools import ToolExecutionResult


def remember_user_preference(
    text: str,
    kind: str = "preference",
    profile_id: str = "admin",
) -> ToolExecutionResult:
    """Save a durable user preference, fact, or reusable workflow procedure."""
    store = LearnedMemoryStore()
    mem = store.add_memory(text, kind=kind, profile_id=profile_id)
    return ToolExecutionResult(
        tool="remember_user_preference",
        ok=True,
        summary=f"Remembered ({mem.kind}): {mem.text}",
        data=mem.model_dump(mode="json"),
    )


def save_workflow_procedure(
    text: str,
    profile_id: str = "admin",
) -> ToolExecutionResult:
    """Save a repeatable user workflow procedure for future recall."""
    return remember_user_preference(text, kind="procedure", profile_id=profile_id)


def add_correction_alias(
    trigger_phrase: str,
    replacement: str,
    rule_type: str = "entity_alias",
    profile_id: str = "admin",
) -> ToolExecutionResult:
    """Save a deterministic <1 ms alias, tool default, or style override rule."""
    store = LearnedMemoryStore()
    rule = store.add_correction_rule(
        trigger_phrase, replacement, rule_type=rule_type, profile_id=profile_id
    )
    return ToolExecutionResult(
        tool="add_correction_alias",
        ok=True,
        summary=f"Saved rule: '{rule.trigger_phrase}' -> '{rule.replacement}' ({rule.rule_type})",
        data=rule.model_dump(mode="json"),
    )


def list_learned_memories(
    profile_id: str = "admin",
    limit: int = 12,
) -> ToolExecutionResult:
    """List what N.A.D.I.A. has learned about the active user profile."""
    store = LearnedMemoryStore()
    items = store.list_memories(profile_id=profile_id, limit=limit)
    rules = store.list_correction_rules(profile_id=profile_id)
    if not items and not rules:
        return ToolExecutionResult(
            tool="list_learned_memories",
            ok=True,
            summary="I haven't saved any personal preferences or aliases yet.",
            data={"memories": [], "rules": []},
        )
    lines: list[str] = []
    if items:
        lines.append("Saved memories:")
        for m in items:
            lines.append(f"- [{m.id}] ({m.kind}) {m.text}")
    if rules:
        lines.append("Saved aliases/rules:")
        for r in rules:
            lines.append(f"- [{r.id}] '{r.trigger_phrase}' -> '{r.replacement}' ({r.rule_type})")
    return ToolExecutionResult(
        tool="list_learned_memories",
        ok=True,
        summary="\n".join(lines),
        data={
            "memories": [m.model_dump(mode="json") for m in items],
            "rules": [r.model_dump(mode="json") for r in rules],
        },
    )


def forget_user_memory(memory_id: str) -> ToolExecutionResult:
    """Delete a saved memory by ID (confirmation required)."""
    store = LearnedMemoryStore()
    ok = store.delete_memory(memory_id.strip())
    return ToolExecutionResult(
        tool="forget_user_memory",
        ok=ok,
        summary=(
            f"Forgot memory {memory_id}."
            if ok
            else f"No saved memory found with ID '{memory_id}'."
        ),
        data={"memory_id": memory_id, "deleted": ok},
    )
