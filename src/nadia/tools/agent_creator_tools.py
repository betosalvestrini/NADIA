"""COLD tools enabling local LLMs to design, create, edit & manage persona agents from chat."""

from __future__ import annotations

from typing import Any

from nadia.agents.schema import AgentManifest
from nadia.agents.store import delete_agent, get_agent, list_agents, save_agent
from nadia.tools.personal_tools import ToolExecutionResult


def list_agent_personas() -> ToolExecutionResult:
    """List independent persona agents configured in ~/.nadia/agents/."""
    agents = list_agents()
    if not agents:
        return ToolExecutionResult(
            tool="list_agent_personas",
            summary="No persona agents configured.",
            data={"agents": []},
        )
    lines = [
        f"- {a.name} (`{a.id}`, {'enabled' if a.enabled else 'disabled'}, "
        f"tools={len(a.allowed_tools)}, writes={'yes' if a.allow_writes else 'no'})"
        for a in agents
    ]
    return ToolExecutionResult(
        tool="list_agent_personas",
        summary=f"{len(agents)} persona agent(s):\n" + "\n".join(lines),
        data={"agents": [a.model_dump(mode="json") for a in agents]},
    )


def create_agent_persona(
    agent_id: str,
    name: str,
    system_prompt: str,
    description: str = "",
    mascot_id: str = "shiba-default",
    theme_id: str = "pumpkin-spice-mochi",
    voice_gender: str = "female",
    voice_id: str = "auto",
    allowed_tools: str = "",
    allow_writes: bool = False,
    confirm: bool = False,
) -> ToolExecutionResult:
    """Create a least-privilege persona agent manifest (confirms before write access)."""
    if allow_writes and not confirm:
        return ToolExecutionResult(
            tool="create_agent_persona",
            summary=(
                f"[CONFIRMATION REQUIRED] Creating agent '{name}' (`{agent_id}`) with "
                "allow_writes=True grants side-effect capabilities. Ask the user to confirm "
                "explicitly, then retry with confirm=True (or set allow_writes=False)."
            ),
            data={"confirmation_required": True, "agent_id": agent_id},
            ok=False,
        )
    tools_list = [t.strip() for t in allowed_tools.split(",") if t.strip()]
    gender = "male" if str(voice_gender).strip().lower() == "male" else "female"
    try:
        manifest = AgentManifest(
            id=agent_id,
            name=name.strip() or agent_id,
            description=description.strip(),
            mascot_id=mascot_id.strip() or "shiba-default",
            theme_id=theme_id.strip() or "pumpkin-spice-mochi",
            voice_gender=gender,  # type: ignore[arg-type]
            voice_id=voice_id.strip() or "auto",
            system_prompt=system_prompt.strip(),
            allowed_tools=tools_list,
            allow_writes=bool(allow_writes),
        )
    except Exception as exc:
        return ToolExecutionResult(
            tool="create_agent_persona",
            summary=f"Invalid agent definition: {exc}",
            ok=False,
        )
    save_agent(manifest)
    return ToolExecutionResult(
        tool="create_agent_persona",
        summary=(
            f"Created persona agent '{manifest.name}' (`{manifest.id}`) with "
            f"{len(manifest.allowed_tools)} allowed tool(s) "
            f"(writes={'yes' if manifest.allow_writes else 'no'}). "
            "Switch to it anytime in the Agents tab or via @mention."
        ),
        data={"agent": manifest.model_dump(mode="json")},
    )


def update_agent_persona(
    agent_id: str,
    name: str = "",
    system_prompt: str = "",
    description: str = "",
    allowed_tools: str = "",
    voice_gender: str = "",
    allow_writes: Any = None,
    confirm: bool = False,
) -> ToolExecutionResult:
    """Update fields on an existing persona agent (confirms before elevating writes)."""
    existing = get_agent(agent_id)
    if existing is None:
        return ToolExecutionResult(
            tool="update_agent_persona",
            summary=f"Agent '{agent_id}' not found.",
            ok=False,
        )
    updates: dict[str, Any] = {}
    if name.strip():
        updates["name"] = name.strip()
    if system_prompt.strip():
        updates["system_prompt"] = system_prompt.strip()
    if description.strip():
        updates["description"] = description.strip()
    if allowed_tools.strip():
        updates["allowed_tools"] = [t.strip() for t in allowed_tools.split(",") if t.strip()]
    if voice_gender.strip().lower() in {"male", "female"}:
        updates["voice_gender"] = voice_gender.strip().lower()
    if allow_writes is not None:
        want_w = bool(allow_writes)
        if want_w and not existing.allow_writes and not confirm:
            return ToolExecutionResult(
                tool="update_agent_persona",
                summary=(
                    f"[CONFIRMATION REQUIRED] Enabling allow_writes=True on '{existing.id}'. "
                    "Ask the user to confirm before retrying with confirm=True."
                ),
                data={"confirmation_required": True, "agent_id": existing.id},
                ok=False,
            )
        updates["allow_writes"] = want_w
    updated = save_agent(existing.model_copy(update=updates))
    return ToolExecutionResult(
        tool="update_agent_persona",
        summary=f"Updated persona agent '{updated.name}' (`{updated.id}`).",
        data={"agent": updated.model_dump(mode="json")},
    )


def delete_agent_persona(agent_id: str, confirm: bool = False) -> ToolExecutionResult:
    """Delete a persona agent manifest (explicit confirmation required)."""
    if not confirm:
        return ToolExecutionResult(
            tool="delete_agent_persona",
            summary=(
                f"[CONFIRMATION REQUIRED] Deleting agent '{agent_id}' removes its manifest. "
                "Ask the user to confirm, then retry with confirm=True."
            ),
            data={"confirmation_required": True, "agent_id": agent_id},
            ok=False,
        )
    if not delete_agent(agent_id):
        return ToolExecutionResult(
            tool="delete_agent_persona",
            summary=f"Agent '{agent_id}' not found.",
            ok=False,
        )
    return ToolExecutionResult(
        tool="delete_agent_persona",
        summary=f"Deleted persona agent '{agent_id}'.",
        data={"deleted": agent_id},
    )


def list_prebuilt_agents_tool(group: str = "") -> ToolExecutionResult:
    """List N.A.D.I.A.'s 17 opt-in Phase 23 specialist agents (0 MB idle until enabled)."""
    from nadia.agents.catalog import catalog_status_payload

    payload = catalog_status_payload(group=group or None)
    lines = [
        f"- {s['name']} (`{s['id']}`, {s['group_label']}, "
        f"{'installed' if s['installed'] else 'available'}) — {s['tagline']}"
        for s in payload["specialists"]
    ]
    return ToolExecutionResult(
        tool="list_prebuilt_agents",
        summary=f"{payload['count']} pre-built specialist(s):\n" + "\n".join(lines),
        data=payload,
    )


def install_prebuilt_agent_tool(
    agent_id: str,
    include_side_agents: bool = True,
) -> ToolExecutionResult:
    """Enable an opt-in Phase 23 specialist persona agent (and optional side agents)."""
    from nadia.agents.catalog import install_prebuilt_agent

    try:
        installed = install_prebuilt_agent(
            agent_id, include_side_agents=bool(include_side_agents)
        )
    except ValueError as exc:
        return ToolExecutionResult(
            tool="install_prebuilt_agent",
            summary=str(exc),
            ok=False,
        )
    names = ", ".join(f"{a.name} (`{a.id}`)" for a in installed)
    return ToolExecutionResult(
        tool="install_prebuilt_agent",
        summary=(
            f"Enabled {len(installed)} specialist agent(s): {names}. "
            "Switch to it in the Agents tab or mention @agent-id in chat."
        ),
        data={"installed": [a.model_dump(mode="json") for a in installed]},
    )
