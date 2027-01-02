"""Schemas for Phase 10 Independent Persona Agents & proactive local schedules."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

_SAFE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,48}$")


class AgentSchedule(BaseModel):
    """Lightweight recurring routine attached to a persona agent."""

    id: str
    label: str
    schedule: str  # e.g., "every:3600", "daily:07:30", or "weekly:mon:08:00"
    prompt: str
    enabled: bool = True
    last_run_at: str = ""
    last_task_id: str = ""


class AgentManifest(BaseModel):
    """Declarative ~1-2 KB persona agent sharing the single resident LLM on 4-16 GB hosts."""

    id: str
    name: str
    persona_name: str = ""
    description: str = ""
    mascot_id: str = "shiba-default"
    theme_id: str = "pumpkin-spice-mochi"
    accessory: str = "none"
    voice_id: str = "auto"
    voice_gender: Literal["female", "male"] = "female"
    voice_speed: float = Field(default=1.0, ge=0.75, le=1.35)
    system_prompt: str
    preferred_slot: str | None = None
    allowed_tools: list[str] = Field(default_factory=list)
    allowed_connectors: list[str] = Field(default_factory=list)
    allow_writes: bool = False
    allow_background: bool = True
    max_task_steps: int = Field(default=6, ge=1, le=12)
    optical_namespace: str = ""
    enable_nkv_snapshot: bool = False
    schedules: list[AgentSchedule] = Field(default_factory=list)
    enabled: bool = True

    @field_validator("id")
    @classmethod
    def _validate_id(cls, value: str) -> str:
        clean = value.strip().lower()
        if not _SAFE_ID_RE.match(clean):
            raise ValueError(f"Invalid agent id '{value}': use lowercase a-z, 0-9, '-', '_'.")
        return clean

    def display_name(self) -> str:
        return self.persona_name.strip() or self.name

    def resolved_optical_namespace(self) -> str:
        return self.optical_namespace.strip() or f"agent:{self.id}"
