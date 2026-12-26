"""Phase 4 extension contract: Cascadia-style OpenVINO LAN peer pooling."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PeerNode:
    """Discovered legacy machine participating in a local N.A.D.I.A. LAN pool."""

    node_id: str
    host: str
    port: int
    available_ram_gb: float
    backend: str = "openvino"


class ClusterCoordinator(Protocol):
    """Contract for decentralized LAN pooling across multiple 4-8 GB nodes."""

    def discover_peers(self) -> list[PeerNode]:
        """Discover reachable peer nodes on the local network."""
        ...
