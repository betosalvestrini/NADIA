"""Model-callable <tool_call> parser and compact prompt formatter for small 2B-4B LLMs."""

from __future__ import annotations

import json
import re
from typing import Any

from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER, ToolPolicy

_TOOL_CALL_RE = re.compile(
    r"<tool_call>\s*(?:```(?:json)?\s*)?(\{.*?\})(?:\s*```)?\s*(?:</tool_call>|$)",
    flags=re.S | re.I,
)
_STRIP_RE = re.compile(r"<tool_call>.*?(?:</tool_call>|$)", flags=re.S | re.I)


def parse_tool_call(text: str) -> tuple[str, dict[str, Any]] | None:
    """Parse a single <tool_call>{\"name\": ..., \"args\": {...}}</tool_call> directive."""
    if not text or "<tool_call" not in text.lower():
        return None
    m = _TOOL_CALL_RE.search(text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    name = obj.get("name")
    args = obj.get("args", {})
    if not isinstance(name, str) or not name.strip():
        return None
    if not isinstance(args, dict):
        return None
    return name.strip(), args


def strip_tool_call_markup(text: str) -> str:
    """Remove raw <tool_call> markup so JSON directives are never spoken aloud or leaked."""
    return re.sub(r"\s+", " ", _STRIP_RE.sub("", text)).strip()


def format_compact_tool_prompt(
    policy: ToolPolicy | None = None,
    *,
    user_query: str = "",
    tool_already_ran: bool = False,
) -> str:
    """Emit a selective Hot/Cold compact tool prompt tuned for 1B-4B local models."""
    if tool_already_ran:
        return (
            "A tool result is already provided in [TOOL RESULT]. "
            "Answer the user directly and naturally using that result—do NOT emit <tool_call> tags."
        )
    specs, _promoted = DEFAULT_TOOL_MANAGER.select_prompt_specs(user_query, policy)
    sigs = ", ".join(s.signature for s in specs)
    shown_names = {s.name for s in specs}
    cold_index = DEFAULT_TOOL_MANAGER.compact_cold_index(
        exclude_names=shown_names, policy=policy
    )
    extra_block = (
        f" Additional read-only tools (call by exact name with args={{}} if unsure): {cold_index}."
        if cold_index
        else ""
    )
    return (
        "Tools available (call ONLY when you genuinely need live info or a local file/action "
        "not already provided in [TOOL RESULT] or [WEB SEARCH FACTS]): "
        f"{sigs}.{extra_block} "
        "To call a tool, respond with ONLY: "
        '<tool_call>{"name":"TOOL_NAME","args":{...}}</tool_call> '
        'Example: <tool_call>{"name":"list_files","args":{"folder":"Downloads"}}</tool_call>. '
        "Otherwise answer the user directly with no XML tags."
    )


def format_agent_tool_prompt(
    agent: Any,
    policy: ToolPolicy | None = None,
    *,
    user_query: str = "",
    tool_already_ran: bool = False,
) -> str:
    """Emit compact <tool_call> prompt scoped strictly to an active persona agent."""
    if tool_already_ran:
        return (
            "A tool result is already provided in [TOOL RESULT]. "
            "Answer the user directly and naturally using that result—do NOT emit <tool_call> tags."
        )
    allowed = set(getattr(agent, "allowed_tools", None) or [])
    if not allowed:
        return ""
    pol = policy if policy is not None else ToolPolicy()
    from nadia.tools.lifecycle import ToolRiskTier

    specs = []
    for sp in DEFAULT_TOOL_MANAGER.specs.values():
        if not DEFAULT_TOOL_MANAGER.is_enabled(sp.name):
            continue
        is_allowed = sp.name in allowed or (
            DEFAULT_TOOL_MANAGER.is_custom(sp.name) and "create_custom_tool" in allowed
        )
        if not is_allowed:
            continue
        if (
            sp.risk_tier == ToolRiskTier.SIDE_EFFECT
            and not pol.allow_side_effects
            and sp.module_path != "nadia.connectors.runtime"
        ):
            continue
        specs.append(sp)
    if not specs:
        return ""
    _ = user_query  # reserved for future relevance ordering
    sigs = ", ".join(s.signature for s in specs)
    return (
        "Your allowed N.A.D.I.A. tools (invoke them directly when the user asks you to "
        "create, configure, look up, or inspect something): "
        f"{sigs}. "
        "To call a tool, respond with ONLY: "
        '<tool_call>{"name":"TOOL_NAME","args":{...}}</tool_call> '
        "Never pretend you created a file or output fake YAML when a real tool can do it. "
        "Otherwise answer the user directly with no XML tags."
    )
