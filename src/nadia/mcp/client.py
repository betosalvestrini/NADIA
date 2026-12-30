"""Pure-stdlib JSON-RPC 2.0 MCP client (stdio subprocess & SSRF-guarded HTTP)."""

from __future__ import annotations

import json
import os
import subprocess
from typing import Any

import httpx

from nadia.mcp.schema import McpServerConfig
from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER, ToolRiskTier
from nadia.tools.lifecycle import LazyToolSpec, ToolTemperature
from nadia.tools.personal_tools import ToolExecutionResult
from nadia.tools.sandbox_tools import validate_public_url

_PROTOCOL_VERSION = "2024-11-05"


def _filtered_env(env_allowlist: list[str]) -> dict[str, str]:
    base_keys = ("PATH", "PATHEXT", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE")
    env: dict[str, str] = {}
    for k in (*base_keys, *env_allowlist):
        if k in os.environ:
            env[k] = os.environ[k]
    return env


def _stdio_exchange(
    cfg: McpServerConfig,
    requests: list[dict[str, Any]],
    *,
    timeout_s: float = 10.0,
) -> list[dict[str, Any]]:
    if not cfg.command.strip():
        raise ValueError(f"MCP stdio server '{cfg.id}' has empty command.")
    proc = subprocess.Popen(
        [cfg.command, *cfg.args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=_filtered_env(cfg.env_allowlist),
    )
    try:
        payload = "\n".join(json.dumps(r) for r in requests) + "\n"
        stdout, stderr = proc.communicate(input=payload, timeout=timeout_s)
    except subprocess.TimeoutExpired as exc:
        proc.kill()
        raise TimeoutError(f"MCP server '{cfg.id}' timed out after {timeout_s:.1f}s") from exc
    responses: list[dict[str, Any]] = []
    for line in (stdout or "").splitlines():
        s = line.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict) and ("result" in obj or "error" in obj):
                responses.append(obj)
        except json.JSONDecodeError:
            continue
    if not responses and stderr:
        raise RuntimeError(f"MCP server '{cfg.id}' error: {stderr.strip()[:240]}")
    return responses


def _http_exchange(
    cfg: McpServerConfig,
    req_obj: dict[str, Any],
    *,
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    if not cfg.url.strip():
        raise ValueError(f"MCP HTTP server '{cfg.id}' has empty URL.")
    validate_public_url(cfg.url.strip())
    with httpx.Client(timeout=timeout_s, follow_redirects=False) as client:
        resp = client.post(
            cfg.url.strip(),
            json=req_obj,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        resp.raise_for_status()
        data = resp.json()
        return data if isinstance(data, dict) else {"error": {"message": "Non-object response"}}


def list_mcp_tools(cfg: McpServerConfig, *, timeout_s: float = 10.0) -> list[dict[str, Any]]:
    """Query an MCP server for its advertised tool definitions."""
    init_req = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": _PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "nadia-ai", "version": "1.0.0"},
        },
    }
    list_req = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
    if cfg.transport == "stdio":
        resps = _stdio_exchange(cfg, [init_req, list_req], timeout_s=timeout_s)
        list_resp = next((r for r in resps if r.get("id") == 2), None)
    else:
        _http_exchange(cfg, init_req, timeout_s=timeout_s)
        list_resp = _http_exchange(cfg, list_req, timeout_s=timeout_s)
    if not list_resp:
        return []
    if "error" in list_resp:
        raise RuntimeError(str(list_resp["error"]))
    tools = (list_resp.get("result") or {}).get("tools") or []
    return [t for t in tools if isinstance(t, dict) and t.get("name")]


def call_mcp_tool(
    cfg: McpServerConfig,
    tool_name: str,
    arguments: dict[str, Any] | None = None,
    *,
    timeout_s: float = 15.0,
) -> ToolExecutionResult:
    """Invoke a single tool on an external MCP server with guardrails."""
    if not cfg.enabled:
        return ToolExecutionResult(
            tool=f"mcp_{cfg.id}_{tool_name}",
            summary=f"MCP server '{cfg.id}' is disabled.",
            ok=False,
        )
    init_req = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": _PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "nadia-ai", "version": "1.0.0"},
        },
    }
    call_req = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": dict(arguments or {})},
    }
    try:
        if cfg.transport == "stdio":
            resps = _stdio_exchange(cfg, [init_req, call_req], timeout_s=timeout_s)
            resp = next((r for r in resps if r.get("id") == 2), None)
        else:
            _http_exchange(cfg, init_req, timeout_s=timeout_s)
            resp = _http_exchange(cfg, call_req, timeout_s=timeout_s)
    except Exception as exc:
        return ToolExecutionResult(
            tool=f"mcp_{cfg.id}_{tool_name}",
            summary=f"MCP call failed ({cfg.id}/{tool_name}): {exc}",
            ok=False,
        )
    if not resp:
        return ToolExecutionResult(
            tool=f"mcp_{cfg.id}_{tool_name}",
            summary=f"MCP server '{cfg.id}' returned no response for '{tool_name}'.",
            ok=False,
        )
    if "error" in resp:
        return ToolExecutionResult(
            tool=f"mcp_{cfg.id}_{tool_name}",
            summary=f"MCP error: {resp['error']}",
            ok=False,
        )
    result = resp.get("result") or {}
    content = result.get("content") or []
    text_parts = [
        str(c.get("text") or "") for c in content if isinstance(c, dict) and c.get("type") == "text"
    ]
    summary = "\n".join(p for p in text_parts if p).strip() or json.dumps(result)[:1200]
    return ToolExecutionResult(
        tool=f"mcp_{cfg.id}_{tool_name}",
        summary=summary,
        data={"server": cfg.id, "mcp_tool": tool_name, "isError": bool(result.get("isError"))},
        ok=not bool(result.get("isError")),
    )


def mount_mcp_tools(
    cfg: McpServerConfig,
    tool_defs: list[dict[str, Any]],
    *,
    manager: Any = None,
) -> list[str]:
    """Mount discovered MCP tools as COLD lazy-loaded tools (0 idle prompt bloat)."""
    mgr = manager if manager is not None else DEFAULT_TOOL_MANAGER
    mounted: list[str] = []
    for td in tool_defs:
        raw_name = str(td.get("name") or "").strip()
        if not raw_name:
            continue
        reg_name = f"mcp_{cfg.id}_{raw_name}".replace("-", "_")
        desc = str(td.get("description") or f"MCP tool {raw_name} from {cfg.name}")
        risk = ToolRiskTier.READ_ONLY if not cfg.allow_writes else ToolRiskTier.SIDE_EFFECT
        kws = list(cfg.keywords) or [cfg.id.lower(), raw_name.replace("_", " ").lower()]
        spec = LazyToolSpec(
            name=reg_name,
            risk_tier=risk,
            temperature=ToolTemperature.COLD,
            module_path="nadia.mcp.client",
            attr_name="call_mcp_tool",
            signature=f"{reg_name}(arguments: dict = {{}})",
            description=f"[MCP:{cfg.name}] {desc}"[:180],
            keywords=kws,
            idle_ttl_s=90.0,
        )

        def _make_fn(_cfg: McpServerConfig = cfg, _tn: str = raw_name):
            def _call(**kwargs: Any) -> ToolExecutionResult:
                args = kwargs.get("arguments")
                if not isinstance(args, dict):
                    args = dict(kwargs)
                return call_mcp_tool(_cfg, _tn, args)

            return _call

        mgr.register_custom_spec(spec, _make_fn())
        mounted.append(reg_name)
    return mounted
