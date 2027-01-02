"""Runtime scoping and bounded @mention handoff resolver for Independent Persona Agents."""

from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

from nadia.agents.schema import AgentManifest
from nadia.agents.store import get_agent
from nadia.tools.guardrails import ToolPolicy

_MENTION_RE = re.compile(r"^\s*@([a-z0-9][a-z0-9_-]{0,48})\s+([\s\S]+)$", flags=re.I)


def parse_agent_mention(text: str) -> tuple[str | None, str]:
    """Extract leading `@agent-id <message>` handoff directive if present."""
    if not text:
        return None, ""
    m = _MENTION_RE.match(text)
    if not m:
        return None, text
    return m.group(1).lower(), m.group(2).strip()


def resolve_active_agent(
    requested_agent_id: str | None,
    user_query: str,
    *,
    hop_count: int = 0,
    max_hops: int = 1,
    nadia_home: Path | None = None,
    audit_path: Path | None = None,
) -> tuple[AgentManifest | None, str, bool]:
    """Resolve active persona agent and bounded @mention handoff.

    Returns (agent_or_none, cleaned_user_query, handoff_occurred).
    """
    mention_id, remainder = parse_agent_mention(user_query)
    handoff = False
    target_id = (requested_agent_id or "").strip().lower() or None

    if mention_id and hop_count < max_hops:
        mentioned = get_agent(mention_id, nadia_home=nadia_home)
        if mentioned is not None and mentioned.enabled:
            target_id = mentioned.id
            handoff = True
            _audit_handoff(
                from_agent=requested_agent_id or "default",
                to_agent=mentioned.id,
                prompt_preview=remainder[:120],
                audit_path=audit_path,
            )
            return mentioned, remainder, handoff

    if target_id:
        agent = get_agent(target_id, nadia_home=nadia_home)
        if agent is not None and agent.enabled:
            return agent, user_query, False
    return None, user_query, False


def build_agent_system_prompt(agent: AgentManifest) -> str:
    """Return invariant static system prompt prefix for the given persona agent."""
    today = dt.datetime.now().strftime("%A, %B %d, %Y")
    scope_note = (
        f"Allowed tools: {', '.join(agent.allowed_tools)}."
        if agent.allowed_tools
        else "Respond conversationally without invoking tools."
    )
    artifact_note = ""
    if "save_research_report" in (agent.allowed_tools or []):
        artifact_note = (
            " Save durable research outputs with `save_research_report` including "
            "executive summary, findings, citations, and open questions."
        )
    elif "save_agent_artifact" in (agent.allowed_tools or []):
        artifact_note = (
            " Save generated code, configs, checklists, or polished drafts with "
            "`save_agent_artifact` when the user asks for a deliverable."
        )
    return f"{agent.system_prompt.strip()}\nToday is {today}. {scope_note}{artifact_note}"


def scope_tool_policy_for_agent(agent: AgentManifest, base: ToolPolicy) -> ToolPolicy:
    """Apply least-privilege write ceiling and tool allowlist for the active persona agent."""
    return base.model_copy(
        update={
            "allow_side_effects": bool(base.allow_side_effects and agent.allow_writes),
            "allowed_tools": list(agent.allowed_tools),
            "max_tool_hops": max(base.max_tool_hops, min(int(agent.max_task_steps), 4)),
        }
    )


def filter_agent_tool_specs(agent: AgentManifest, specs: list[Any]) -> list[Any]:
    """Filter candidate tool specs to strictly those allowed by the agent manifest."""
    if not agent.allowed_tools:
        return []
    allowed = set(agent.allowed_tools)
    return [sp for sp in specs if getattr(sp, "name", "") in allowed]


def _audit_handoff(
    *,
    from_agent: str,
    to_agent: str,
    prompt_preview: str,
    audit_path: Path | None = None,
) -> None:
    try:
        target = (
            Path(audit_path)
            if audit_path is not None
            else (Path.home() / ".nadia" / "tool_audit.jsonl")
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "tool": "agent_handoff",
            "from_agent": from_agent,
            "to_agent": to_agent,
            "prompt": prompt_preview,
        }
        with target.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
    except OSError:
        pass
