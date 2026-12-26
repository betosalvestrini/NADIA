"""Phase 2 extension contract: SubTernary unified-graph speculation & MTP."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SpeculationConfig:
    """Configuration for unified memory-arena speculative decoding."""

    draft_model_id: str | None = None
    use_mtp_head: bool = False
    draft_tokens: int = 4
    transactional_kv_scratchpad: bool = True


class SpeculationEngine(Protocol):
    """Contract for Phase 2 unified-graph speculation implementations."""

    def configure(self, config: SpeculationConfig) -> dict[str, str]:
        """Return runtime arguments/env flags for unified speculation."""
        ...
