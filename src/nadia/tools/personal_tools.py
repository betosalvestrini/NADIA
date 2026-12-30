"""Local state store and personal productivity tools (notes, reminders, timers, status)."""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import psutil
from pydantic import BaseModel, Field


class ToolExecutionResult(BaseModel):
    """Structured outcome from running a built-in deterministic assistant tool."""

    tool: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    ok: bool = True


def default_state_path() -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir:
        return Path(state_dir) / "assistant_state.json"
    return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "assistant_state.json"


_STATE_CACHE: dict[str, tuple[int, int, dict[str, Any]]] = {}


def _empty_state() -> dict[str, Any]:
    return {"notes": [], "reminders": [], "timers": [], "checklists": {}, "context": {}}


def _load_state(path: Path | None = None) -> dict[str, Any]:
    target = Path(path) if path else default_state_path()
    key = str(target.resolve())
    try:
        st = target.stat()
    except OSError:
        _STATE_CACHE.pop(key, None)
        return _empty_state()
    cached = _STATE_CACHE.get(key)
    if cached is not None and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
        return copy.deepcopy(cached[2])
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            data = {
                "notes": list(raw.get("notes") or []),
                "reminders": list(raw.get("reminders") or []),
                "timers": list(raw.get("timers") or []),
                "checklists": dict(raw.get("checklists") or {}),
                "context": dict(raw.get("context") or {}),
            }
            _STATE_CACHE[key] = (st.st_mtime_ns, st.st_size, data)
            return copy.deepcopy(data)
    except (OSError, ValueError):
        pass
    _STATE_CACHE.pop(key, None)
    return _empty_state()


def _save_state(state: dict[str, Any], path: Path | None = None) -> Path:
    from nadia.state_io import atomic_write_json

    target = Path(path) if path else default_state_path()
    atomic_write_json(target, state)
    key = str(target.resolve())
    try:
        st = target.stat()
        _STATE_CACHE[key] = (st.st_mtime_ns, st.st_size, copy.deepcopy(state))
    except OSError:
        _STATE_CACHE.pop(key, None)
    return target


def add_note(text: str, state_path: Path | None = None) -> ToolExecutionResult:
    cleaned = text.strip()
    state = _load_state(state_path)
    note = {
        "id": len(state["notes"]) + 1,
        "text": cleaned,
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    state["notes"].append(note)
    _save_state(state, state_path)
    return ToolExecutionResult(
        tool="add_note",
        summary=f"Saved note #{note['id']}: {cleaned}",
        data={"note": note},
    )


def list_notes(state_path: Path | None = None) -> ToolExecutionResult:
    notes = _load_state(state_path)["notes"]
    if not notes:
        return ToolExecutionResult(
            tool="list_notes", summary="You have no saved notes.", data={"notes": []}
        )
    lines = [f"#{n['id']}: {n['text']}" for n in notes]
    return ToolExecutionResult(
        tool="list_notes",
        summary=f"You have {len(notes)} note(s): " + "; ".join(lines),
        data={"notes": notes},
    )


def update_note(
    note_ref: str,
    new_text: str,
    state_path: Path | None = None,
) -> ToolExecutionResult:
    """Update an existing local note by ID or fuzzy text match without asking confirmation."""
    cleaned_new = new_text.strip()
    if not cleaned_new:
        return ToolExecutionResult(
            tool="update_note", ok=False, summary="New note text cannot be empty."
        )
    state = _load_state(state_path)
    notes = state["notes"]
    ref = str(note_ref).strip().lstrip("#")
    target = next((n for n in notes if str(n.get("id")) == ref), None)
    if target is None and ref:
        ref_low = ref.lower()
        target = next((n for n in notes if ref_low in str(n.get("text", "")).lower()), None)
    if target is None:
        return ToolExecutionResult(
            tool="update_note", ok=False, summary=f"Note '{note_ref}' not found."
        )
    target["text"] = cleaned_new
    target["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
    _save_state(state, state_path)
    return ToolExecutionResult(
        tool="update_note",
        summary=f"Updated note #{target['id']}.",
        data={"note": target},
    )


def delete_note(note_id: int, state_path: Path | None = None) -> ToolExecutionResult:
    state = _load_state(state_path)
    before = len(state["notes"])
    state["notes"] = [n for n in state["notes"] if int(n.get("id", -1)) != note_id]
    if len(state["notes"]) == before:
        return ToolExecutionResult(
            tool="delete_note",
            ok=False,
            summary=f"Note #{note_id} not found.",
            data={"id": note_id},
        )
    _save_state(state, state_path)
    return ToolExecutionResult(
        tool="delete_note", summary=f"Deleted note #{note_id}.", data={"id": note_id}
    )


def add_reminder(text: str, when: str = "", state_path: Path | None = None) -> ToolExecutionResult:
    cleaned = text.strip()
    state = _load_state(state_path)
    rem = {
        "id": len(state["reminders"]) + 1,
        "text": cleaned,
        "when": when.strip(),
        "done": False,
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    state["reminders"].append(rem)
    _save_state(state, state_path)
    suffix = f" ({when.strip()})" if when.strip() else ""
    return ToolExecutionResult(
        tool="add_reminder",
        summary=f"Reminder #{rem['id']} saved: {cleaned}{suffix}.",
        data={"reminder": rem},
    )


def list_reminders(state_path: Path | None = None) -> ToolExecutionResult:
    rems = [r for r in _load_state(state_path)["reminders"] if not r.get("done")]
    if not rems:
        return ToolExecutionResult(
            tool="list_reminders", summary="You have no active reminders.", data={"reminders": []}
        )
    lines = [
        f"#{r['id']}: {r['text']}" + (f" ({r['when']})" if r.get("when") else "") for r in rems
    ]
    return ToolExecutionResult(
        tool="list_reminders",
        summary=f"You have {len(rems)} active reminder(s): " + "; ".join(lines),
        data={"reminders": rems},
    )


def update_reminder(
    reminder_ref: str,
    text: str = "",
    when: str = "",
    state_path: Path | None = None,
) -> ToolExecutionResult:
    """Update a reminder by ID or fuzzy text match."""
    state = _load_state(state_path)
    rems = state["reminders"]
    ref = str(reminder_ref).strip().lstrip("#")
    target = next((r for r in rems if str(r.get("id")) == ref), None)
    if target is None and ref:
        ref_low = ref.lower()
        target = next((r for r in rems if ref_low in str(r.get("text", "")).lower()), None)
    if target is None:
        return ToolExecutionResult(
            tool="update_reminder", ok=False, summary=f"Reminder '{reminder_ref}' not found."
        )
    if text.strip():
        target["text"] = text.strip()
    if when.strip():
        target["when"] = when.strip()
    target["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
    _save_state(state, state_path)
    return ToolExecutionResult(
        tool="update_reminder",
        summary=f"Updated reminder #{target['id']}: {target['text']}.",
        data={"reminder": target},
    )


def complete_reminder(reminder_id: int, state_path: Path | None = None) -> ToolExecutionResult:
    state = _load_state(state_path)
    for r in state["reminders"]:
        if int(r.get("id", -1)) == reminder_id:
            r["done"] = True
            _save_state(state, state_path)
            return ToolExecutionResult(
                tool="complete_reminder",
                summary=f"Completed reminder #{reminder_id}: {r['text']}.",
                data={"reminder": r},
            )
    return ToolExecutionResult(
        tool="complete_reminder",
        ok=False,
        summary=f"Reminder #{reminder_id} not found.",
        data={"id": reminder_id},
    )


def set_timer(
    duration_seconds: float, label: str = "", state_path: Path | None = None
) -> ToolExecutionResult:
    secs = max(1, int(round(duration_seconds)))
    now = time.time()
    state = _load_state(state_path)
    timer = {
        "id": len(state["timers"]) + 1,
        "label": label.strip(),
        "duration_seconds": secs,
        "ends_at": now + secs,
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    state["timers"].append(timer)
    _save_state(state, state_path)
    human = f"{secs // 60}m {secs % 60}s" if secs >= 60 else f"{secs}s"
    lbl = f" for '{label.strip()}'" if label.strip() else ""
    return ToolExecutionResult(
        tool="set_timer",
        summary=f"Timer #{timer['id']} set for {human}{lbl}.",
        data={"timer": timer},
    )


def list_timers(state_path: Path | None = None) -> ToolExecutionResult:
    now = time.time()
    timers = _load_state(state_path)["timers"]
    if not timers:
        return ToolExecutionResult(
            tool="list_timers", summary="You have no active timers.", data={"timers": []}
        )
    parts: list[str] = []
    enriched: list[dict[str, Any]] = []
    for t in timers:
        rem = int(round(float(t.get("ends_at", 0)) - now))
        status = f"{rem // 60}m {rem % 60}s left" if rem > 0 else "finished"
        lbl = f" ({t['label']})" if t.get("label") else ""
        parts.append(f"#{t['id']}{lbl}: {status}")
        enriched.append({**t, "remaining_seconds": max(rem, 0)})
    return ToolExecutionResult(
        tool="list_timers",
        summary="Timers: " + "; ".join(parts),
        data={"timers": enriched},
    )


def cancel_timer(timer_id: int, state_path: Path | None = None) -> ToolExecutionResult:
    """Cancel/delete a countdown timer by ID."""
    state = _load_state(state_path)
    before = len(state["timers"])
    state["timers"] = [t for t in state["timers"] if int(t.get("id", -1)) != int(timer_id)]
    if len(state["timers"]) == before:
        return ToolExecutionResult(
            tool="cancel_timer",
            ok=False,
            summary=f"Timer #{timer_id} not found.",
            data={"id": timer_id},
        )
    _save_state(state, state_path)
    return ToolExecutionResult(
        tool="cancel_timer",
        summary=f"Canceled timer #{timer_id}.",
        data={"id": timer_id},
    )


def get_device_status() -> ToolExecutionResult:
    """Inspect host battery, free RAM, and free disk space."""
    vm = psutil.virtual_memory()
    free_ram_gib = round(vm.available / (1024**3), 2)
    total_ram_gib = round(vm.total / (1024**3), 2)
    disk = psutil.disk_usage(str(Path.home().anchor or "/"))
    free_disk_gib = round(disk.free / (1024**3), 2)
    bat_txt = "unavailable"
    bat_data: dict[str, Any] = {}
    try:
        bat = psutil.sensors_battery()
        if bat is not None:
            plug = "plugged in" if bat.power_plugged else "on battery"
            bat_txt = f"{bat.percent:.0f}% ({plug})"
            bat_data = {"percent": round(bat.percent, 1), "plugged_in": bool(bat.power_plugged)}
    except Exception:
        pass
    summary = (
        f"Device status: battery {bat_txt}, RAM {free_ram_gib:.2f} / {total_ram_gib:.2f} GiB free, "
        f"disk {free_disk_gib:.2f} GiB free."
    )
    return ToolExecutionResult(
        tool="get_device_status",
        summary=summary,
        data={
            "battery": bat_data,
            "free_ram_gib": free_ram_gib,
            "total_ram_gib": total_ram_gib,
            "free_disk_gib": free_disk_gib,
        },
    )


_DURATION_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(hour|hours|hr|hrs|minute|minutes|min|mins|second|seconds|sec|secs)\b",
    flags=re.I,
)


def _parse_duration_seconds(text: str) -> float | None:
    total = 0.0
    matched = False
    for num, unit in _DURATION_RE.findall(text):
        matched = True
        v = float(num)
        u = unit.lower()
        if u.startswith(("h",)):
            total += v * 3600
        elif u.startswith(("m",)):
            total += v * 60
        else:
            total += v
    return total if matched else None
