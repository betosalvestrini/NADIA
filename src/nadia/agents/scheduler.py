"""Lightweight stdlib schedule store & ticker for Phase 10 Persona Agent routines."""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
from typing import Any

from nadia.agents.schema import AgentSchedule
from nadia.agents.store import get_agent, list_agents, save_agent
from nadia.state_io import atomic_write_json, read_json_dict


def _schedule_state_path(nadia_home: Path | None = None) -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir and nadia_home is None:
        return Path(state_dir) / "agent_schedule_state.json"
    base = (
        Path(nadia_home)
        if nadia_home is not None
        else Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    )
    return base / "agent_schedule_state.json"


def list_all_schedules(nadia_home: Path | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for agent in list_agents(nadia_home):
        for sch in agent.schedules:
            rows.append(
                {
                    "agent_id": agent.id,
                    "agent_name": agent.name,
                    **sch.model_dump(mode="json"),
                }
            )
    return rows


def add_agent_schedule(
    agent_id: str,
    schedule: AgentSchedule,
    *,
    nadia_home: Path | None = None,
) -> AgentSchedule:
    agent = get_agent(agent_id, nadia_home=nadia_home)
    if agent is None:
        raise FileNotFoundError(f"Agent '{agent_id}' not found.")
    kept = [s for s in agent.schedules if s.id != schedule.id]
    kept.append(schedule)
    save_agent(agent.model_copy(update={"schedules": kept}), nadia_home=nadia_home)
    return schedule


def remove_agent_schedule(
    agent_id: str,
    schedule_id: str,
    *,
    nadia_home: Path | None = None,
) -> bool:
    agent = get_agent(agent_id, nadia_home=nadia_home)
    if agent is None:
        return False
    kept = [s for s in agent.schedules if s.id != schedule_id]
    if len(kept) == len(agent.schedules):
        return False
    save_agent(agent.model_copy(update={"schedules": kept}), nadia_home=nadia_home)
    return True


def find_due_schedules(
    *,
    now: dt.datetime | None = None,
    nadia_home: Path | None = None,
) -> list[dict[str, Any]]:
    """Return schedules due to fire now without duplicating runs in the same window."""
    cur = now or dt.datetime.now()
    state_path = _schedule_state_path(nadia_home)
    last_runs: dict[str, str] = dict(read_json_dict(state_path, default={}))
    due: list[dict[str, Any]] = []
    for item in list_all_schedules(nadia_home):
        if not item.get("enabled"):
            continue
        key = f"{item['agent_id']}:{item['id']}"
        expr = str(item.get("schedule") or "").strip().lower()
        last_iso = last_runs.get(key, "")
        last_dt = dt.datetime.fromisoformat(last_iso) if last_iso else None
        is_due = False
        if expr.startswith("every:"):
            try:
                sec = max(60, int(expr.split(":", 1)[1]))
            except ValueError:
                continue
            if last_dt is None or (cur - last_dt).total_seconds() >= sec:
                is_due = True
        elif expr.startswith("daily:"):
            hm = expr.split(":", 1)[1]
            try:
                hh, mm = (int(x) for x in hm.split(":", 1))
            except ValueError:
                continue
            if cur.hour == hh and cur.minute >= mm:
                if last_dt is None or last_dt.date() < cur.date():
                    is_due = True
        if is_due:
            due.append(item)
            last_runs[key] = cur.isoformat(timespec="seconds")
    if due:
        atomic_write_json(state_path, last_runs)
    return due
