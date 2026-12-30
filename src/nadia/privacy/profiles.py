"""Phase 13 Household multi-user profiles with strict Admin/Member/Kid-safe boundaries."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from nadia.state_io import atomic_write_json, read_json_dict

KID_SAFE_TOOLS: list[str] = [
    "get_weather",
    "get_current_datetime",
    "calculate",
    "define_word",
    "add_note",
    "list_notes",
    "set_timer",
    "list_timers",
    "random_pick",
    "convert_timezone",
]


class HouseholdProfile(BaseModel):
    """Local household profile separating private chats/notes/agents per member."""

    id: str
    name: str
    role: Literal["admin", "member", "kid"] = "member"
    allowed_tools: list[str] = Field(default_factory=list)
    allow_writes: bool = False
    active: bool = False


def default_profiles_path(nadia_home: Path | None = None) -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir and nadia_home is None:
        return Path(state_dir) / "profiles.json"
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    return base / "profiles.json"


def load_profiles(nadia_home: Path | None = None) -> list[HouseholdProfile]:
    raw = read_json_dict(default_profiles_path(nadia_home), default={})
    items = raw.get("profiles") or []
    out: list[HouseholdProfile] = []
    for it in items:
        if isinstance(it, dict):
            try:
                out.append(HouseholdProfile.model_validate(it))
            except Exception:
                continue
    if not out:
        out = [
            HouseholdProfile(
                id="admin", name="Primary", role="admin", allow_writes=True, active=True
            )
        ]
    return out


def save_profile(profile: HouseholdProfile, nadia_home: Path | None = None) -> HouseholdProfile:
    items = [p for p in load_profiles(nadia_home) if p.id != profile.id]
    if profile.role == "kid" and not profile.allowed_tools:
        profile = profile.model_copy(
            update={"allowed_tools": list(KID_SAFE_TOOLS), "allow_writes": False}
        )
    if profile.active:
        items = [p.model_copy(update={"active": False}) for p in items]
    items.append(profile)
    atomic_write_json(
        default_profiles_path(nadia_home),
        {"profiles": [p.model_dump(mode="json") for p in items]},
    )
    return profile


def set_active_profile(profile_id: str, nadia_home: Path | None = None) -> HouseholdProfile | None:
    items = load_profiles(nadia_home)
    found: HouseholdProfile | None = None
    updated: list[HouseholdProfile] = []
    for p in items:
        is_hit = p.id == profile_id
        up = p.model_copy(update={"active": is_hit})
        if is_hit:
            found = up
        updated.append(up)
    if found is None:
        return None
    atomic_write_json(
        default_profiles_path(nadia_home),
        {"profiles": [p.model_dump(mode="json") for p in updated]},
    )
    return found


def delete_profile(profile_id: str, nadia_home: Path | None = None) -> bool:
    if profile_id == "admin":
        return False
    items = load_profiles(nadia_home)
    kept = [p for p in items if p.id != profile_id]
    if len(kept) == len(items):
        return False
    atomic_write_json(
        default_profiles_path(nadia_home),
        {"profiles": [p.model_dump(mode="json") for p in kept]},
    )
    return True
