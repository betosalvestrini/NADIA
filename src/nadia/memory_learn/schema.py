"""Schemas for Phase 16A lightweight adaptive personalization & deterministic corrections."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

MAX_CORE_CARD_CHARS = 500
MAX_MEMORIES_PER_PROFILE = 500


class UserCoreCard(BaseModel):
    """Compact stable user profile kept inside the invariant system prompt prefix."""

    profile_id: str = "admin"
    text: str = ""
    updated_at: str = ""

    @field_validator("text")
    @classmethod
    def _cap_text(cls, value: str) -> str:
        clean = value.strip()
        if len(clean) > MAX_CORE_CARD_CHARS:
            raise ValueError(
                f"Core user card must be <= {MAX_CORE_CARD_CHARS} characters "
                f"(got {len(clean)})."
            )
        return clean


class EpisodicMemory(BaseModel):
    """Single learned preference, fact, or reusable workflow procedure (0 MB idle RAM)."""

    id: str
    profile_id: str = "admin"
    agent_id: str = ""
    kind: Literal["preference", "fact", "procedure"] = "preference"
    text: str
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    hits: int = 0
    ttl_days: int | None = None
    pinned: bool = False
    created_at: str = ""
    last_used_at: str = ""


class CorrectionRule(BaseModel):
    """Deterministic <1 ms alias, tool default, or style override learned from corrections."""

    id: str
    profile_id: str = "admin"
    trigger_phrase: str
    rule_type: Literal["entity_alias", "tool_default", "style_rule"] = "entity_alias"
    target: str = ""
    replacement: str
    created_at: str = ""


class MemorySuggestion(BaseModel):
    """Candidate memory surfaced for explicit confirmation in 'Ask First' mode."""

    kind: Literal["preference", "fact", "procedure"] = "preference"
    text: str
    reason: str = ""
    trigger_phrase: str = ""
    rule_type: Literal["entity_alias", "tool_default", "style_rule"] | None = None
    replacement: str = ""
