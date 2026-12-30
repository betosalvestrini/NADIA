"""Phase 6B (Cascadia): Health-scored peer coordinator with circuit-breaker local fallback."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from typing import Any

import httpx

from nadia.cluster.registry import PeerRegistry
from nadia.cluster.schema import ClusterConfig, PeerNode


class PeerCoordinator:
    """Routes Mode 1 remote offload requests to healthy LAN peers with safe fallback."""

    def __init__(
        self,
        registry: PeerRegistry,
        *,
        token: str,
        config: ClusterConfig | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.registry = registry
        self.token = token
        self.config = config if config is not None else ClusterConfig(enabled=True)
        self._transport = transport

    def select_peer(self) -> PeerNode | None:
        """Pick the lowest-latency healthy peer whose circuit breaker is closed."""
        now = time.time()
        eligible = [
            p
            for p in self.registry.list_peers()
            if p.healthy and p.circuit_open_until <= now
        ]
        if not eligible:
            return None
        eligible.sort(
            key=lambda p: (
                p.last_latency_ms if p.last_latency_ms is not None else 9999.0,
                p.failure_count,
            )
        )
        return eligible[0]

    def _record_success(self, peer: PeerNode, latency_ms: float) -> None:
        updated = peer.model_copy(
            update={
                "healthy": True,
                "failure_count": 0,
                "circuit_open_until": 0.0,
                "last_latency_ms": round(latency_ms, 1),
            }
        )
        self.registry.update_peer(updated)

    def _record_failure(self, peer: PeerNode) -> None:
        fails = peer.failure_count + 1
        open_until = (
            time.time() + self.config.cooldown_s
            if fails >= self.config.failure_threshold
            else 0.0
        )
        updated = peer.model_copy(
            update={
                "failure_count": fails,
                "circuit_open_until": open_until,
                "healthy": fails < self.config.failure_threshold,
            }
        )
        self.registry.update_peer(updated)

    def forward_chat(
        self,
        payload: dict[str, Any],
        *,
        local_fallback: Callable[[], dict[str, Any]],
    ) -> tuple[dict[str, Any], str]:
        """Try an authorized Mode 1 LAN peer offload; transparently fall back locally on error."""
        encoded = json.dumps(payload).encode("utf-8")
        if len(encoded) > self.config.max_payload_bytes:
            return local_fallback(), "local_fallback:payload_too_large"

        peer = self.select_peer()
        if peer is None:
            return local_fallback(), "local_fallback:no_healthy_peer"

        target = f"{peer.base_url.rstrip('/')}/nadia/peer/chat"
        headers = {
            "Authorization": f"Bearer {self.token}",
            "X-NADIA-Peer-Token": self.token,
        }
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=self.config.timeout_s, transport=self._transport) as client:
                resp = client.post(target, json=payload, headers=headers)
                resp.raise_for_status()
                body = resp.json()
            self._record_success(peer, (time.perf_counter() - t0) * 1000.0)
            return body, f"peer:{peer.peer_id}"
        except (httpx.HTTPError, ValueError):
            self._record_failure(peer)
            return local_fallback(), f"local_fallback:peer_error:{peer.peer_id}"
