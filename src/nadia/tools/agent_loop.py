"""Model-callable <tool_call> parser and compact prompt formatter for small 2B-4B LLMs."""

from __future__ import annotations

import json
import re
from typing import Any

from nadia.tools.guardrails import ToolPolicy, list_registry_specs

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


def format_compact_tool_prompt(policy: ToolPolicy | None = None) -> str:
    """Emit a compact (~120-token) tool-calling block tuned for 2B-4B local models."""
    specs = list_registry_specs(policy)
    sigs = ", ".join(s.signature for s in specs)
    return (
        "Tools available (call ONLY when you genuinely need live info or a local file/action "
        "not already provided in [TOOL RESULT] or [WEB SEARCH FACTS]): "
        f"{sigs}. "
        "To call a tool, respond with ONLY: "
        '<tool_call>{"name":"TOOL_NAME","args":{...}}</tool_call> '
        'Example: <tool_call>{"name":"list_files","args":{"folder":"Downloads"}}</tool_call>. '
        "Otherwise answer the user directly with no XML tags."
    )
