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
