"""Phase 14 Idle Auto-Hibernate controller backed by NKV3 zstd KV session snapshots."""

from __future__ import annotations

import datetime as dt
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel


class HibernateState(BaseModel):
    """Live idle-hibernate state dropping N.A.D.I.A. RAM to ~50-70 MB when sleeping."""

    hibernated: bool = False
    saved_session_id: str | None = None
    saved_at: str | None = None
    idle_timeout_s: int = 900
    last_activity_at: str | None = None


class HibernateController:
    """Coordinates graceful NKV3 snapshot + backend stop/wake without permanent threads."""

    def __init__(
        self,
        *,
        idle_timeout_s: int = 900,
        on_save_kv: Callable[[str], bool] | None = None,
        on_stop_backend: Callable[[], None] | None = None,
        on_wake_backend: Callable[[str | None], bool] | None = None,
    ) -> None:
        self._state = HibernateState(
            idle_timeout_s=max(60, int(idle_timeout_s)),
            last_activity_at=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        )
        self._on_save_kv = on_save_kv
        self._on_stop_backend = on_stop_backend
        self._on_wake_backend = on_wake_backend

    def touch(self) -> None:
        self._state.last_activity_at = dt.datetime.now(dt.timezone.utc).isoformat(
            timespec="seconds"
        )

    def status(self) -> dict[str, Any]:
        return self._state.model_dump(mode="json")

    def hibernate(self, *, session_id: str = "hibernate-last") -> dict[str, Any]:
        if self._state.hibernated:
            return {"status": "already_hibernated", **self.status()}
        saved_ok = False
        if self._on_save_kv is not None:
            try:
                saved_ok = bool(self._on_save_kv(session_id))
            except Exception:
                saved_ok = False
        if self._on_stop_backend is not None:
            try:
                self._on_stop_backend()
            except Exception:
                pass
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
        self._state.hibernated = True
        self._state.saved_session_id = session_id if saved_ok else None
        self._state.saved_at = now_iso
        return {
            "status": "hibernated",
            "kv_saved": saved_ok,
            "est_idle_ram_mb": 60,
            **self.status(),
        }

    def wake(self) -> dict[str, Any]:
        if not self._state.hibernated:
            return {"status": "already_awake", **self.status()}
        woke_ok = True
        if self._on_wake_backend is not None:
            try:
                woke_ok = bool(self._on_wake_backend(self._state.saved_session_id))
            except Exception:
                woke_ok = False
        prev_session = self._state.saved_session_id
        self._state.hibernated = False
        self._state.saved_session_id = None
        self.touch()
        return {
            "status": "awake" if woke_ok else "wake_failed",
            "restored_session_id": prev_session if woke_ok else None,
            **self.status(),
        }
