"""Phase 3 extension contract: heterogeneous CPU/iGPU/NPU prefill dispatcher."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from nadia.hardware.models import HardwareProfile


@dataclass(frozen=True)
class ChipsetDispatchPlan:
    """Workload partition across CPU, integrated GPU, and NPU."""

    prefill_device: str
    attention_device: str
    decode_device: str
    moe_router_device: str = "cpu"


class ChipsetDispatcher(Protocol):
    """Contract for ToRc/OpenVINO/Vulkan/SYCL heterogeneous chipset scheduling."""

    def plan_dispatch(self, profile: HardwareProfile, is_moe: bool) -> ChipsetDispatchPlan:
        """Determine optimal per-phase silicon placement for the host chipset."""
        ...
