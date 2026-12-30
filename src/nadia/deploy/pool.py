"""Phase 6A: Multi-model pool manager with RAM/VRAM reservations & pinned-safe LRU eviction."""

from __future__ import annotations

import os
import subprocess
import time
import uuid
from collections.abc import Callable
from typing import Any, Literal

import httpx
from nadia_memory import MemoryReservationManager
from nadia_profiler import HardwareProfile, MemoryBudget, compute_memory_budget
from pydantic import BaseModel, Field

from nadia.catalog.recommender import find_model
from nadia.deploy.downloader import resolve_model_path
from nadia.deploy.planner import create_deployment_plan

SlotRole = Literal["general", "coding", "reasoning", "vision", "custom"]
SlotStatus = Literal["starting", "ready", "stopped", "error"]


def is_multi_model_capable(profile: HardwareProfile) -> bool:
    """Return True when host has >= 24 GB RAM or a discrete GPU with >= 12 GB VRAM."""
    if profile.total_ram_gb >= 24.0:
        return True
    max_vram = max((float(a.vram_gb or 0.0) for a in profile.accelerators), default=0.0)
    return max_vram >= 12.0


def _detected_vram_budget(profile: HardwareProfile) -> float | None:
    max_vram = max((float(a.vram_gb or 0.0) for a in profile.accelerators), default=0.0)
    if max_vram <= 0.0:
        return None
    return round(max_vram * 0.85, 2)


def parse_pool_spec(raw: str) -> list[tuple[str, SlotRole]]:
    """Parse `--pool gemma-4-e2b:general,qwen3-14b-q4:coding` into `(model_id, role)` pairs."""
    valid_roles: set[str] = {"general", "coding", "reasoning", "vision", "custom"}
    out: list[tuple[str, SlotRole]] = []
    for entry in (raw or "").split(","):
        item = entry.strip()
        if not item:
            continue
        if ":" in item:
            mid, role = item.split(":", 1)
            role_clean = role.strip().lower()
        else:
            mid, role_clean = item, "general"
        if role_clean not in valid_roles:
            raise ValueError(
                f"Invalid pool slot role '{role_clean}'. Valid: {', '.join(sorted(valid_roles))}."
            )
        out.append((mid.strip(), role_clean))  # type: ignore[arg-type]
    return out


class ModelSlot(BaseModel):
    """State descriptor for one warm model slot inside `ModelPoolManager`."""

    slot_id: str
    model_id: str
    role: SlotRole = "general"
    port: int
    pid: int | None = None
    backend: str = "ik_llama"
    upstream_url: str | None = None
    reserved_ram_gb: float = Field(gt=0)
    reserved_vram_gb: float = Field(default=0.0, ge=0)
    pinned: bool = False
    ctx_tokens: int = 4096
    kv_quant: str = "q8_0"
    last_used_at: float = Field(default_factory=time.time)
    status: SlotStatus = "ready"
    reservation_id: str | None = None


def _wait_health(url: str, timeout_s: float = 60.0) -> bool:
    deadline = time.monotonic() + timeout_s
    health_url = f"{url.rstrip('/')}/health"
    while time.monotonic() < deadline:
        try:
            r = httpx.get(health_url, timeout=2.0)
            if r.status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(0.4)
    return False


class ModelPoolManager:
    """Manages multiple concurrent local model slots with zero overhead on small hosts."""

    def __init__(
        self,
        profile: HardwareProfile,
        budget: MemoryBudget | None = None,
        *,
        port_range: tuple[int, int] = (8081, 8088),
        launcher: Callable[[str, int, str, int | None, str | None], dict[str, Any]] | None = None,
    ) -> None:
        self.profile = profile
        self.budget = budget if budget is not None else compute_memory_budget(profile)
        self.port_range = port_range
        self._launcher = launcher
        safe_ram = round(max(profile.available_ram_gb * 0.80, 0.5), 2)
        self.reservations = MemoryReservationManager(
            budget_gb=safe_ram,
            vram_budget_gb=_detected_vram_budget(profile),
        )
        self._slots: dict[str, ModelSlot] = {}
        self._procs: dict[str, subprocess.Popen[bytes]] = {}

    def _allocate_port(self) -> int:
        used = {s.port for s in self._slots.values()}
        for port in range(self.port_range[0], self.port_range[1] + 1):
            if port not in used:
                return port
        raise RuntimeError(
            f"No free pool ports available in range {self.port_range[0]}-{self.port_range[1]}."
        )

    def _default_launch(
        self,
        model_id: str,
        port: int,
        offload: str,
        ctx_override: int | None,
        kv_quant: str | None,
    ) -> dict[str, Any]:
        spec = find_model(model_id)
        if spec is None:
            raise FileNotFoundError(f"Model '{model_id}' not found in catalog.")
        model_path = resolve_model_path(spec)
        plan = create_deployment_plan(
            model=spec,
            profile=self.profile,
            budget=self.budget,
            offload=offload,
            ctx_override=ctx_override,
            kv_quant=kv_quant,
            host="127.0.0.1",
            port=port,
            mode="serve",
            model_path=model_path,
        )
        if plan.binary_path is None:
            raise RuntimeError(f"Backend '{plan.backend}' server binary not installed.")
        env = dict(os.environ)
        env.update(plan.env)
        proc = subprocess.Popen(plan.command, env=env)
        url = f"http://127.0.0.1:{port}"
        if not _wait_health(url, timeout_s=90.0):
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
            raise RuntimeError(f"Slot backend for '{model_id}' failed to become healthy.")
        return {
            "pid": proc.pid,
            "proc": proc,
            "backend": plan.backend,
            "upstream_url": url,
            "ctx_tokens": plan.ctx_tokens,
            "kv_quant": plan.kv_quant,
        }

    def _evict_for(self, needed_ram_gb: float, needed_vram_gb: float = 0.0) -> list[str]:
        evicted: list[str] = []
        candidates = sorted(
            (s for s in self._slots.values() if not s.pinned),
            key=lambda s: s.last_used_at,
        )
        for slot in candidates:
            if self.reservations.can_fit(needed_ram_gb, vram_gb=needed_vram_gb):
                break
            self.unload_slot(slot.slot_id)
            evicted.append(slot.slot_id)
        return evicted

    def load_slot(
        self,
        model_id: str,
        *,
        role: SlotRole = "general",
        pinned: bool = False,
        ctx_override: int | None = None,
        kv_quant: str | None = None,
        offload: str = "auto",
    ) -> ModelSlot:
        spec = find_model(model_id)
        if spec is None:
            raise FileNotFoundError(f"Model '{model_id}' not found in catalog.")

        needed_ram = round(max(float(spec.active_ram_gb), 0.25), 3)
        needed_vram = (
            needed_ram
            if (
                self.reservations.vram_budget_gb is not None
                and offload.strip().lower() in {"auto", "dgpu"}
            )
            else 0.0
        )

        if not self.reservations.can_fit(needed_ram, vram_gb=needed_vram):
            self._evict_for(needed_ram, needed_vram)
        if not self.reservations.can_fit(needed_ram, vram_gb=needed_vram):
            raise MemoryError(
                f"Cannot load '{model_id}' ({needed_ram:.2f} GB RAM"
                + (f", {needed_vram:.2f} GB VRAM" if needed_vram > 0 else "")
                + f"): only {self.reservations.remaining_gb:.2f} GB RAM"
                + (
                    f" / {self.reservations.remaining_vram_gb:.2f} GB VRAM"
                    if self.reservations.remaining_vram_gb is not None
                    else ""
                )
                + " available after evicting unpinned slots."
            )

        port = self._allocate_port()
        res = self.reservations.reserve(
            f"slot:{model_id}",
            needed_ram,
            vram_gb=needed_vram,
            pinned=pinned,
        )
        try:
            if self._launcher is not None:
                info = self._launcher(model_id, port, offload, ctx_override, kv_quant)
            else:
                info = self._default_launch(model_id, port, offload, ctx_override, kv_quant)
        except Exception:
            self.reservations.release(res.reservation_id)
            raise

        slot_id = f"slot-{uuid.uuid4().hex[:6]}"
        proc = info.get("proc")
        if proc is not None:
            self._procs[slot_id] = proc
        slot = ModelSlot(
            slot_id=slot_id,
            model_id=model_id,
            role=role,
            port=port,
            pid=info.get("pid"),
            backend=str(info.get("backend") or "ik_llama"),
            upstream_url=str(info.get("upstream_url") or f"http://127.0.0.1:{port}"),
            reserved_ram_gb=needed_ram,
            reserved_vram_gb=needed_vram,
            pinned=pinned,
            ctx_tokens=int(info.get("ctx_tokens") or ctx_override or 4096),
            kv_quant=str(info.get("kv_quant") or kv_quant or "q8_0"),
            last_used_at=time.monotonic(),
            status="ready",
            reservation_id=res.reservation_id,
        )
        self._slots[slot_id] = slot
        return slot

    def unload_slot(self, slot_id: str) -> bool:
        slot = self._slots.pop(slot_id, None)
        if slot is None:
            return False
        proc = self._procs.pop(slot_id, None)
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if slot.reservation_id:
            self.reservations.release(slot.reservation_id)
        return True

    def pin_slot(self, slot_id: str, pinned: bool) -> ModelSlot:
        slot = self._slots.get(slot_id)
        if slot is None:
            raise KeyError(f"Slot '{slot_id}' not found.")
        updated = slot.model_copy(update={"pinned": pinned})
        self._slots[slot_id] = updated
        return updated

    def touch_slot(self, slot_id: str) -> None:
        slot = self._slots.get(slot_id)
        if slot is not None:
            self._slots[slot_id] = slot.model_copy(update={"last_used_at": time.monotonic()})

    def list_slots(self) -> list[ModelSlot]:
        return list(self._slots.values())

    def status_summary(self) -> dict[str, Any]:
        return {
            "multi_model_capable": is_multi_model_capable(self.profile),
            "ram_budget_gb": self.reservations.budget_gb,
            "ram_used_gb": self.reservations.used_gb,
            "ram_remaining_gb": self.reservations.remaining_gb,
            "vram_budget_gb": self.reservations.vram_budget_gb,
            "vram_used_gb": self.reservations.used_vram_gb,
            "vram_remaining_gb": self.reservations.remaining_vram_gb,
            "slots": [s.model_dump(mode="json") for s in self._slots.values()],
        }

    def shutdown_all(self) -> None:
        for sid in list(self._slots):
            self.unload_slot(sid)
