"""Phase 6B (Cascadia): Explicit opt-in peer registry persisted locally."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from nadia.cluster.auth import validate_peer_url
from nadia.cluster.schema import PeerCapability, PeerNode
from nadia.state_io import atomic_write_json, read_json_file, resolve_state_dir
from nadia.tools.lan_discovery import discover_lan_services


class PeerRegistry:
    """Manages explicitly paired LAN peers (never auto-joins unknown networks)."""

    def __init__(self, state_dir: Path | None = None) -> None:
        self.state_dir = resolve_state_dir(state_dir)
        self.peers_path = self.state_dir / "cluster_peers.json"

    def list_peers(self) -> list[PeerNode]:
        raw = read_json_file(self.peers_path, [])
        if not isinstance(raw, list):
            return []
        out: list[PeerNode] = []
        for item in raw:
            try:
                out.append(PeerNode.model_validate(item))
            except Exception:
                continue
        return out

    def _save_all(self, peers: list[PeerNode]) -> None:
        atomic_write_json(self.peers_path, [p.model_dump(mode="json") for p in peers])

    def add_peer(
        self,
        base_url: str,
        *,
        name: str = "",
        capability: PeerCapability | None = None,
    ) -> PeerNode:
        clean_url = validate_peer_url(base_url)
        peers = self.list_peers()
        for existing in peers:
            if existing.base_url == clean_url:
                return existing
        node = PeerNode(
            peer_id=f"peer-{uuid.uuid4().hex[:6]}",
            base_url=clean_url,
            name=name.strip() or clean_url,
            capability=capability,
        )
        peers.append(node)
        self._save_all(peers)
        return node

    def update_peer(self, node: PeerNode) -> None:
        peers = self.list_peers()
        for idx, cur in enumerate(peers):
            if cur.peer_id == node.peer_id:
                peers[idx] = node
                self._save_all(peers)
                return

    def remove_peer(self, peer_id: str) -> bool:
        peers = self.list_peers()
        kept = [p for p in peers if p.peer_id != peer_id]
        if len(kept) == len(peers):
            return False
        self._save_all(kept)
        return True

    def discover_candidate_peers(self) -> list[dict[str, Any]]:
        """Read-only LAN scan returning candidate N.A.D.I.A. peers without auto-joining."""
        services = discover_lan_services()
        return [s for s in services if s.get("service_id") in {"nadia_or_llama", "ollama"}]
