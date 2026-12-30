"""Schema and persistent registry for Phase 9 MCP (Model Context Protocol) servers."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from nadia.state_io import atomic_write_json, read_json_dict


class McpServerConfig(BaseModel):
    """Configuration for one external MCP server mounted as COLD lazy tools."""

    id: str
    name: str
    transport: Literal["stdio", "http"] = "stdio"
    command: str = ""
    args: list[str] = Field(default_factory=list)
    url: str = ""
    env_allowlist: list[str] = Field(default_factory=list)
    allow_writes: bool = False
    enabled: bool = True
    keywords: list[str] = Field(default_factory=list)


def default_mcp_registry_path(nadia_home: Path | None = None) -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir and nadia_home is None:
        return Path(state_dir) / "mcp_servers.json"
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    return base / "mcp_servers.json"


def load_mcp_servers(nadia_home: Path | None = None) -> list[McpServerConfig]:
    path = default_mcp_registry_path(nadia_home)
    raw = read_json_dict(path, default={"servers": []})
    items = raw.get("servers") or []
    out: list[McpServerConfig] = []
    for entry in items:
        if isinstance(entry, dict):
            try:
                out.append(McpServerConfig.model_validate(entry))
            except Exception:
                continue
    return out


def save_mcp_server(cfg: McpServerConfig, nadia_home: Path | None = None) -> McpServerConfig:
    path = default_mcp_registry_path(nadia_home)
    servers = [s for s in load_mcp_servers(nadia_home) if s.id != cfg.id]
    servers.append(cfg)
    atomic_write_json(path, {"servers": [s.model_dump(mode="json") for s in servers]})
    return cfg


def remove_mcp_server(server_id: str, nadia_home: Path | None = None) -> bool:
    path = default_mcp_registry_path(nadia_home)
    servers = load_mcp_servers(nadia_home)
    kept = [s for s in servers if s.id != server_id]
    if len(kept) == len(servers):
        return False
    atomic_write_json(path, {"servers": [s.model_dump(mode="json") for s in kept]})
    return True
