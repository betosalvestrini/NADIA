"""Atomic JSON store for Independent Persona Agents (`~/.nadia/agents/<id>.json`)."""

from __future__ import annotations

import os
from pathlib import Path

from nadia.agents.schema import AgentManifest
from nadia.state_io import atomic_write_json, read_json_dict


def default_agents_dir(nadia_home: Path | None = None) -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir and nadia_home is None:
        return Path(state_dir) / "agents"
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    return base / "agents"


STARTER_AGENTS: list[AgentManifest] = [
    AgentManifest(
        id="home-concierge",
        name="Home Concierge",
        persona_name="Home Concierge",
        description="Household helper for calendar, weather, shopping, recipes, and smart home.",
        mascot_id="shiba-default",
        theme_id="pumpkin-spice-mochi",
        voice_gender="female",
        system_prompt=(
            "You are Home Concierge, a warm, practical household assistant running locally. "
            "Help manage calendars, weather, shopping lists, recipes, budgets, and smart home "
            "devices honestly and concisely. Never invent events or device states."
        ),
        allowed_tools=[
            "get_weather",
            "get_current_datetime",
            "list_calendar_events",
            "find_free_slots",
            "manage_checklist",
            "save_recipe",
            "morning_briefing",
            "ha_list_entities",
            "ha_get_state",
            "ha_execute_actions",
        ],
        allowed_connectors=["homeassistant"],
        allow_writes=False,
    ),
    AgentManifest(
        id="dev-research",
        name="Dev & Research",
        persona_name="Dev & Research",
        description="Read-only technical helper for code, local docs, math, and web lookup.",
        mascot_id="shiba-latte",
        theme_id="midnight-terminal",
        accessory="visor",
        voice_gender="male",
        system_prompt=(
            "You are Dev & Research, a crisp, technically accurate local engineering assistant. "
            "Focus on code, debugging, architecture, math, and cited document/web research. "
            "Never modify smart home devices or calendars."
        ),
        preferred_slot="coding",
        allowed_tools=[
            "web_search",
            "calculate",
            "search_local_docs",
            "list_local_docs",
            "list_files",
            "read_text_file",
            "get_device_status",
            "save_research_report",
            "save_agent_artifact",
        ],
        allow_writes=False,
    ),
    AgentManifest(
        id="study-coach",
        name="Study Coach",
        persona_name="Study Coach",
        description="Focused study buddy with notes, timers, reminders, and optical recall.",
        mascot_id="shiba-default",
        theme_id="matcha-sage",
        voice_gender="female",
        system_prompt=(
            "You are Study Coach, an encouraging local tutor. Break complex ideas into clear "
            "steps, quiz the user gently, and use timers, notes, and local document/optical "
            "recall when helpful."
        ),
        allowed_tools=[
            "add_note",
            "list_notes",
            "add_reminder",
            "list_reminders",
            "set_timer",
            "list_timers",
            "search_personal_memory",
            "recall_archived_context",
            "search_local_docs",
        ],
        allow_writes=False,
    ),
]


def seed_default_agents(nadia_home: Path | None = None) -> None:
    folder = default_agents_dir(nadia_home)
    if folder.is_dir() and any(folder.glob("*.json")):
        return
    folder.mkdir(parents=True, exist_ok=True)
    for agent in STARTER_AGENTS:
        save_agent(agent, nadia_home=nadia_home)


def list_agents(nadia_home: Path | None = None, *, seed: bool = True) -> list[AgentManifest]:
    if seed:
        seed_default_agents(nadia_home)
    folder = default_agents_dir(nadia_home)
    if not folder.is_dir():
        return []
    out: list[AgentManifest] = []
    for p in sorted(folder.glob("*.json")):
        raw = read_json_dict(p, default={})
        if not raw:
            continue
        try:
            out.append(AgentManifest.model_validate(raw))
        except Exception:
            continue
    return out


def get_agent(agent_id: str, nadia_home: Path | None = None) -> AgentManifest | None:
    clean = agent_id.strip().lower()
    if not clean:
        return None
    for a in list_agents(nadia_home, seed=True):
        if a.id == clean:
            return a
    return None


def save_agent(agent: AgentManifest, nadia_home: Path | None = None) -> AgentManifest:
    folder = default_agents_dir(nadia_home)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{agent.id}.json"
    atomic_write_json(target, agent.model_dump(mode="json"))
    return agent


def delete_agent(agent_id: str, nadia_home: Path | None = None) -> bool:
    clean = agent_id.strip().lower()
    target = default_agents_dir(nadia_home) / f"{clean}.json"
    if not target.is_file():
        return False
    target.unlink()
    return True


def clone_agent(
    source_id: str,
    new_id: str,
    new_name: str = "",
    nadia_home: Path | None = None,
) -> AgentManifest:
    src = get_agent(source_id, nadia_home=nadia_home)
    if src is None:
        raise FileNotFoundError(f"Agent '{source_id}' not found.")
    cloned = src.model_copy(
        update={
            "id": new_id.strip().lower(),
            "name": new_name.strip() or f"{src.name} Copy",
            "optical_namespace": f"agent:{new_id.strip().lower()}",
        }
    )
    return save_agent(cloned, nadia_home=nadia_home)
