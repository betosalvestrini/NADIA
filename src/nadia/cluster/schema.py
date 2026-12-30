"""Phase 6B (Cascadia): Schemas for opt-in LAN peer-pooling."""

from __future__ import annotations

import time
from typing import Any

from pydantic import BaseModel, Field


class PeerCapability(BaseModel):
    """Advertised hardware capability of a paired LAN peer node."""

    node_id: str
    os_name: str = "unknown"
    ram_tier: str = "4gb"
    available_ram_gb: float = Field(default=0.0, ge=0)
    active_model: str | None = None
    supports_rpc: bool = False


class PeerNode(BaseModel):
    """Explicitly paired peer node allowed for remote offload or RPC splitting."""

    peer_id: str
    base_url: str
    name: str = ""
    capability: PeerCapability | None = None
    last_latency_ms: float | None = None
    healthy: bool = True
    failure_count: int = 0
    circuit_open_until: float = 0.0
    added_at: float = Field(default_factory=time.time)


class PeerTaskRequest(BaseModel):
    """Bounded Mode 1 task-offload request forwarded to an authorized LAN peer."""

    model: str = "auto"
    messages: list[dict[str, Any]] = Field(default_factory=list)
    max_tokens: int = Field(default=512, ge=1, le=4096)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)


class ClusterConfig(BaseModel):
    """Opt-in LAN clustering settings (disabled by default)."""

    enabled: bool = False
    max_payload_bytes: int = 262_144
    timeout_s: float = 45.0
    failure_threshold: int = 2
    cooldown_s: float = 30.0
