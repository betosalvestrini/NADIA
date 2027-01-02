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


def toggle_agent_schedule(
    agent_id: str,
    schedule_id: str,
    enabled: bool | None = None,
    *,
    nadia_home: Path | None = None,
) -> AgentSchedule | None:
    agent = get_agent(agent_id, nadia_home=nadia_home)
    if agent is None:
        return None
    updated_sch: AgentSchedule | None = None
    new_list: list[AgentSchedule] = []
    for s in agent.schedules:
        if s.id == schedule_id:
            target_enabled = (not s.enabled) if enabled is None else bool(enabled)
            updated_sch = s.model_copy(update={"enabled": target_enabled})
            new_list.append(updated_sch)
        else:
            new_list.append(s)
    if updated_sch is None:
        return None
    save_agent(agent.model_copy(update={"schedules": new_list}), nadia_home=nadia_home)
    return updated_sch


def _mark_schedule_run(
    agent_id: str,
    schedule_id: str,
    *,
    run_at: str,
    task_id: str,
    nadia_home: Path | None = None,
) -> None:
    agent = get_agent(agent_id, nadia_home=nadia_home)
    if agent is None:
        return
    changed = False
    new_list: list[AgentSchedule] = []
    for s in agent.schedules:
        if s.id == schedule_id:
            new_list.append(s.model_copy(update={"last_run_at": run_at, "last_task_id": task_id}))
            changed = True
        else:
            new_list.append(s)
    if changed:
        save_agent(agent.model_copy(update={"schedules": new_list}), nadia_home=nadia_home)


_WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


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
            if (cur.hour, cur.minute) >= (hh, mm):
                if last_dt is None or last_dt.date() < cur.date():
                    is_due = True
        elif expr.startswith("weekly:"):
            parts = expr.split(":", 3)
            if len(parts) != 4:
                continue
            wd = _WEEKDAYS.get(parts[1])
            if wd is None:
                continue
            try:
                hh, mm = int(parts[2]), int(parts[3])
            except ValueError:
                continue
            if cur.weekday() == wd and (cur.hour, cur.minute) >= (hh, mm):
                if last_dt is None or last_dt.date() < cur.date():
                    is_due = True
        if is_due:
            due.append(item)
            last_runs[key] = cur.isoformat(timespec="seconds")
    if due:
        atomic_write_json(state_path, last_runs)
    return due


def tick_due_schedules(
    task_manager: Any,
    *,
    now: dt.datetime | None = None,
    nadia_home: Path | None = None,
    start_background: bool = True,
) -> list[Any]:
    """Check due schedules and enqueue them into the background AgentTaskManager."""
    due = find_due_schedules(now=now, nadia_home=nadia_home)
    enqueued: list[Any] = []
    run_iso = (now or dt.datetime.now()).isoformat(timespec="seconds")
    for item in due:
        try:
            task = task_manager.enqueue_task(
                item["agent_id"],
                item["prompt"],
                title=item.get("label") or item["id"],
                source="schedule",
                schedule_id=item["id"],
                start_background=start_background,
            )
            _mark_schedule_run(
                item["agent_id"],
                item["id"],
                run_at=run_iso,
                task_id=task.id,
                nadia_home=nadia_home,
            )
            enqueued.append(task)
        except Exception:
            continue
    return enqueued


def run_schedule_now(
    agent_id: str,
    schedule_id: str,
    task_manager: Any,
    *,
    nadia_home: Path | None = None,
    start_background: bool = True,
) -> Any:
    """Manually trigger an existing agent schedule immediately into the background queue."""
    agent = get_agent(agent_id, nadia_home=nadia_home)
    if agent is None:
        raise FileNotFoundError(f"Agent '{agent_id}' not found.")
    sch = next((s for s in agent.schedules if s.id == schedule_id), None)
    if sch is None:
        raise FileNotFoundError(f"Schedule '{schedule_id}' not found on agent '{agent_id}'.")
    run_iso = dt.datetime.now().isoformat(timespec="seconds")
    task = task_manager.enqueue_task(
        agent.id,
        sch.prompt,
        title=sch.label or sch.id,
        source="schedule",
        schedule_id=sch.id,
        start_background=start_background,
    )
    _mark_schedule_run(
        agent.id,
        sch.id,
        run_at=run_iso,
        task_id=task.id,
        nadia_home=nadia_home,
    )
    return task
