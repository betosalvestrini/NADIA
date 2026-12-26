"""Phase 2 speculation contract re-exports from standalone nadia-compute package."""

from nadia_compute import SpeculationConfig, SpeculationEngine, TransactionalKvCheckpoint

__all__ = [
    "SpeculationConfig",
    "SpeculationEngine",
    "TransactionalKvCheckpoint",
]
