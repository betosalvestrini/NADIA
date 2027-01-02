"""Lightweight JSON persistence for Companion UI conversations (zero extra deps)."""

from __future__ import annotations

import datetime as dt
import json
import os
import uuid
from pathlib import Path
from typing import Any

MAX_CONVERSATIONS = 50


def _conversations_path(state_dir: Path | None = None) -> Path:
    if state_dir is not None:
        return Path(state_dir) / "conversations.json"
    override = os.environ.get("NADIA_STATE_DIR")
    if override:
        return Path(override) / "conversations.json"
    return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "conversations.json"


def _load_all(state_dir: Path | None = None) -> list[dict[str, Any]]:
    path = _conversations_path(state_dir)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except (OSError, ValueError):
        return []


def _save_all(items: list[dict[str, Any]], state_dir: Path | None = None) -> None:
    path = _conversations_path(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    trimmed = sorted(items, key=lambda c: str(c.get("updated_at", "")), reverse=True)[
        :MAX_CONVERSATIONS
    ]
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(trimmed, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _auto_title(messages: list[dict[str, Any]]) -> str:
    for m in messages:
        if m.get("role") == "user":
            txt = " ".join(str(m.get("content") or "").split())
            if txt:
                return (txt[:41] + "…") if len(txt) > 44 else txt
    return "New Conversation"


def list_conversations(state_dir: Path | None = None) -> list[dict[str, Any]]:
    """Return lightweight metadata list sorted newest first."""
    out: list[dict[str, Any]] = []
    for c in _load_all(state_dir):
        msgs = c.get("messages") or []
        out.append(
            {
                "id": c.get("id", ""),
                "title": c.get("title") or _auto_title(msgs),
                "message_count": len(msgs),
                "agent_id": c.get("agent_id"),
                "updated_at": c.get("updated_at", ""),
                "created_at": c.get("created_at", ""),
            }
        )
    out.sort(key=lambda c: str(c.get("updated_at", "")), reverse=True)
    return out


def create_conversation(
    title: str = "",
    *,
    agent_id: str | None = None,
    state_dir: Path | None = None,
) -> dict[str, Any]:
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    conv: dict[str, Any] = {
        "id": uuid.uuid4().hex[:10],
        "title": title.strip() or "New Conversation",
        "agent_id": (agent_id or "").strip().lower() or None,
        "messages": [],
        "created_at": now,
        "updated_at": now,
    }
    items = _load_all(state_dir)
    items.insert(0, conv)
    _save_all(items, state_dir)
    return conv


def get_conversation(conv_id: str, state_dir: Path | None = None) -> dict[str, Any] | None:
    for c in _load_all(state_dir):
        if c.get("id") == conv_id:
            return c
    return None


def save_conversation(
    conv_id: str,
    messages: list[dict[str, Any]],
    *,
    title: str | None = None,
    agent_id: str | None = None,
    state_dir: Path | None = None,
) -> dict[str, Any]:
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    items = _load_all(state_dir)
    existing = next((c for c in items if c.get("id") == conv_id), None)
    clean_msgs = [
        {"role": str(m.get("role", "user")), "content": str(m.get("content", ""))}
        for m in messages
        if m.get("role") in {"user", "assistant"}
    ]
    clean_agent = (agent_id or "").strip().lower() or None
    if existing is None:
        conv: dict[str, Any] = {
            "id": conv_id,
            "title": (title or "").strip() or _auto_title(clean_msgs),
            "agent_id": clean_agent,
            "messages": clean_msgs,
            "created_at": now,
            "updated_at": now,
        }
        items.insert(0, conv)
        _save_all(items, state_dir)
        return conv
    existing["messages"] = clean_msgs
    if agent_id is not None:
        existing["agent_id"] = clean_agent
    if title and title.strip():
        existing["title"] = title.strip()
    elif not existing.get("title") or existing.get("title") == "New Conversation":
        existing["title"] = _auto_title(clean_msgs)
    existing["updated_at"] = now
    _save_all(items, state_dir)
    return existing


def delete_conversation(conv_id: str, state_dir: Path | None = None) -> bool:
    items = _load_all(state_dir)
    kept = [c for c in items if c.get("id") != conv_id]
    if len(kept) == len(items):
        return False
    _save_all(kept, state_dir)
    return True
