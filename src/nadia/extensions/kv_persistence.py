"""Phase 2 extension contract: kvtc-poc transform-coded KV session persistence."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class KvCompressionStats:
    """Summary of an inter-turn KV-cache compression operation."""

    raw_bytes: int
    compressed_bytes: int
    compression_ratio: float


class KvPersistenceStore(Protocol):
    """Contract for RoPE-removal -> PCA -> quantization -> DEFLATE KV storage."""

    def save_session(self, session_id: str, state_path: Path) -> KvCompressionStats:
        """Compress and persist a session KV state on disk."""
        ...

    def load_session(self, session_id: str, target_path: Path) -> Path:
        """Restore a compressed session KV state for prefix-state resume."""
        ...
