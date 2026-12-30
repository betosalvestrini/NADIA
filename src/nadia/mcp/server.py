"""Pure-stdlib stdio JSON-RPC 2.0 MCP Server exposing N.A.D.I.A.'s safe local tools."""

from __future__ import annotations

import json
import sys
from typing import Any

from nadia import __version__
from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER, ToolPolicy, execute_guarded_tool

_PROTOCOL_VERSION = "2024-11-05"

_EXPOSED_TOOLS: tuple[str, ...] = (
    "search_local_docs",
    "list_local_docs",
    "recall_archived_context",
    "search_personal_memory",
    "list_calendar_events",
    "list_notes",
    "list_reminders",
    "get_device_status",
    "get_weather",
    "calculate",
    "ha_list_entities",
    "ha_get_state",
)


def list_exposed_mcp_tools() -> list[dict[str, Any]]:
    specs = DEFAULT_TOOL_MANAGER.specs
    out: list[dict[str, Any]] = []
    for name in _EXPOSED_TOOLS:
        sp = specs.get(name)
        if sp is None:
            continue
        out.append(
            {
                "name": sp.name,
                "description": sp.description,
                "inputSchema": {
                    "type": "object",
                    "properties": {},
                    "additionalProperties": True,
                },
            }
        )
    return out


def handle_jsonrpc_message(
    msg: dict[str, Any],
    *,
    policy: ToolPolicy | None = None,
) -> dict[str, Any] | None:
    """Process one MCP JSON-RPC 2.0 request dict and return its response (or None)."""
    msg_id = msg.get("id")
    method = str(msg.get("method") or "")
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}

    if method == "notifications/initialized":
        return None
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": _PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "nadia-ai", "version": __version__},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {"tools": list_exposed_mcp_tools()},
        }
    if method == "tools/call":
        name = str(params.get("name") or "").strip()
        args = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        if name not in _EXPOSED_TOOLS:
            return {
                "jsonrpc": "2.0",
                "id": msg_id,
                "error": {"code": -32602, "message": f"Tool not exposed by MCP server: '{name}'"},
            }
        pol = policy if policy is not None else ToolPolicy(allow_side_effects=False)
        res = execute_guarded_tool(name, args, policy=pol)
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": res.summary}],
                "isError": not res.ok,
            },
        }
    if msg_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: '{method}'"},
    }


def serve_mcp_stdio(*, policy: ToolPolicy | None = None) -> None:
    """Serve MCP over stdin/stdout (one JSON-RPC message per line)."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue
        if not isinstance(msg, dict):
            continue
        resp = handle_jsonrpc_message(msg, policy=policy)
        if resp is not None:
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
