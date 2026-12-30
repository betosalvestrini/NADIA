"""Household Workspace UI routes: calendars, tasks/notes/reminders & optical memory."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import anyio
from fastapi import FastAPI, HTTPException, Request

from nadia.tools.calendar_tools import (
    CalendarSource,
    _fetch_all_events,
    build_google_oauth_url,
    create_calendar_event,
    delete_calendar_event,
    exchange_google_oauth_code,
    list_calendar_events,
    load_calendar_sources,
    merge_calendar_events,
    remove_calendar_source,
    save_calendar_source,
)
from nadia.tools.personal_tools import _load_state, _save_state, add_note, add_reminder
from nadia.ui.mascots import load_ui_prefs, save_ui_prefs


def register_ui_household_routes(
    app: FastAPI,
    *,
    nadia_home: Path | None = None,
    tool_policy: Any = None,
    optical_index: Any = None,
) -> None:
    """Register calendar, task/note/reminder, and optical-memory UI routes."""

    # --- UI Calendar Connectors Management ---
    @app.get("/nadia/ui/calendars")
    async def ui_calendars_list() -> dict[str, Any]:
        items = [s.model_dump(mode="json") for s in load_calendar_sources()]
        return {"count": len(items), "sources": items}

    @app.post("/nadia/ui/calendars")
    async def ui_calendars_connect(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        name = str(body.get("name") or "").strip()
        prov = str(body.get("provider") or "").strip().lower()
        if not name or prov not in {"ics", "google", "caldav"}:
            raise HTTPException(
                status_code=400,
                detail="Provide 'name' and provider ('ics', 'google', or 'caldav').",
            )
        src = CalendarSource(
            name=name,
            provider=prov,  # type: ignore[arg-type]
            url=str(body.get("url") or "").strip(),
            calendar_id=str(body.get("calendar_id") or "primary").strip() or "primary",
            username=str(body.get("username") or "").strip(),
            password_env=str(body.get("password_env") or "").strip(),
        )
        save_calendar_source(src)
        return {"status": "connected", "source": src.model_dump(mode="json")}

    @app.delete("/nadia/ui/calendars/{name}")
    async def ui_calendars_remove(name: str) -> dict[str, Any]:
        if not remove_calendar_source(name):
            raise HTTPException(status_code=404, detail=f"Cannot remove calendar source '{name}'.")
        return {"status": "removed", "name": name}

    @app.post("/nadia/ui/calendars/permission")
    async def ui_calendars_permission(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        allow = bool(body.get("allow_writes", False))
        prefs = load_ui_prefs(nadia_home=nadia_home)
        updated = prefs.model_copy(update={"allow_calendar_writes": allow})
        save_ui_prefs(updated, nadia_home=nadia_home)
        if tool_policy is not None:
            tool_policy.allow_side_effects = allow
        return {"status": "ok", "allow_calendar_writes": allow}

    @app.post("/nadia/ui/calendars/google/oauth-url")
    async def ui_calendars_google_oauth_url(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        client_id = str(body.get("client_id") or "").strip()
        redirect_uri = str(body.get("redirect_uri") or "http://127.0.0.1:8085/callback").strip()
        if not client_id:
            raise HTTPException(status_code=400, detail="Provide 'client_id'.")
        return {"auth_url": build_google_oauth_url(client_id, redirect_uri=redirect_uri)}

    @app.post("/nadia/ui/calendars/google/exchange")
    async def ui_calendars_google_exchange(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        client_id = str(body.get("client_id") or "").strip()
        client_secret = str(body.get("client_secret") or "").strip()
        code = str(body.get("code") or "").strip()
        redirect_uri = str(body.get("redirect_uri") or "http://127.0.0.1:8085/callback").strip()
        name = str(body.get("name") or "google").strip() or "google"
        if not (client_id and client_secret and code):
            raise HTTPException(
                status_code=400, detail="Provide 'client_id', 'client_secret', and 'code'."
            )
        try:
            await anyio.to_thread.run_sync(
                lambda: exchange_google_oauth_code(
                    code=code,
                    client_id=client_id,
                    client_secret=client_secret,
                    redirect_uri=redirect_uri,
                )
            )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"OAuth exchange failed: {exc}") from exc
        src = CalendarSource(name=name, provider="google", calendar_id="primary", enabled=True)
        save_calendar_source(src)
        return {"status": "connected", "source": src.model_dump(mode="json")}

    # --- Workspace View Endpoints: Tasks/Notes, Calendar Events & Optical Memory ---
    @app.get("/nadia/ui/tasks")
    async def ui_tasks_list() -> dict[str, Any]:
        st = _load_state()
        checklists = dict(st.get("checklists") or {})
        return {
            "todos": list(checklists.get("todo") or []),
            "shopping": list(checklists.get("shopping") or []),
            "reminders": list(st.get("reminders") or []),
            "notes": list(st.get("notes") or []),
        }

    @app.post("/nadia/ui/tasks")
    async def ui_tasks_add(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        kind = str(body.get("kind") or "todo").strip().lower()
        text = str(body.get("text") or "").strip()
        when = str(body.get("when") or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Provide non-empty 'text'.")
        if kind in {"todo", "shopping"}:
            from nadia.tools.daily_skills import manage_checklist

            res = manage_checklist("add", list_name=kind, item=text)
        elif kind == "reminder":
            res = add_reminder(text, when=when)
        elif kind == "note":
            res = add_note(text)
        else:
            raise HTTPException(
                status_code=400,
                detail="Invalid kind; use 'todo', 'shopping', 'reminder', or 'note'.",
            )
        return {"status": "ok", "ok": res.ok, "summary": res.summary}

    @app.post("/nadia/ui/tasks/toggle")
    async def ui_tasks_toggle(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        kind = str(body.get("kind") or "todo").strip().lower()
        item_id = int(body.get("id") or -1)
        st = _load_state()
        if kind in {"todo", "shopping"}:
            checklists = dict(st.get("checklists") or {})
            entries = list(checklists.get(kind) or [])
            for item in entries:
                if int(item.get("id", -1)) == item_id:
                    item["done"] = not bool(item.get("done"))
                    checklists[kind] = entries
                    st["checklists"] = checklists
                    _save_state(st)
                    return {"status": "ok", "done": bool(item["done"])}
        elif kind == "reminder":
            rems = list(st.get("reminders") or [])
            for r in rems:
                if int(r.get("id", -1)) == item_id:
                    r["done"] = not bool(r.get("done"))
                    st["reminders"] = rems
                    _save_state(st)
                    return {"status": "ok", "done": bool(r["done"])}
        else:
            raise HTTPException(status_code=400, detail=f"Cannot toggle kind '{kind}'.")
        raise HTTPException(status_code=404, detail=f"Item #{item_id} not found in '{kind}'.")

    @app.put("/nadia/ui/tasks/{kind}/{item_id}")
    async def ui_tasks_update(kind: str, item_id: int, request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        k = kind.strip().lower()
        new_text = body.get("text")
        new_when = body.get("when")
        new_done = body.get("done")
        st = _load_state()
        target: dict[str, Any] | None = None
        if k in {"todo", "shopping"}:
            checklists = dict(st.get("checklists") or {})
            entries = list(checklists.get(k) or [])
            target = next((it for it in entries if int(it.get("id", -1)) == item_id), None)
            if target is not None:
                if new_text is not None:
                    target["text"] = str(new_text).strip()
                if new_done is not None:
                    target["done"] = bool(new_done)
                checklists[k] = entries
                st["checklists"] = checklists
        elif k == "reminder":
            entries = list(st.get("reminders") or [])
            target = next((r for r in entries if int(r.get("id", -1)) == item_id), None)
            if target is not None:
                if new_text is not None:
                    target["text"] = str(new_text).strip()
                if new_when is not None:
                    target["when"] = str(new_when).strip()
                if new_done is not None:
                    target["done"] = bool(new_done)
                st["reminders"] = entries
        elif k == "note":
            entries = list(st.get("notes") or [])
            target = next((n for n in entries if int(n.get("id", -1)) == item_id), None)
            if target is not None:
                if new_text is not None:
                    target["text"] = str(new_text).strip()
                target["updated_at"] = dt.datetime.now().isoformat(timespec="seconds")
                st["notes"] = entries
        else:
            raise HTTPException(status_code=400, detail=f"Invalid kind '{kind}'.")
        if target is None:
            raise HTTPException(status_code=404, detail=f"Item #{item_id} not found in '{k}'.")
        _save_state(st)
        return {"status": "ok", "kind": k, "item": target}

    @app.delete("/nadia/ui/tasks/{kind}/{item_id}")
    async def ui_tasks_delete(kind: str, item_id: int) -> dict[str, Any]:
        k = kind.strip().lower()
        st = _load_state()
        if k in {"todo", "shopping"}:
            checklists = dict(st.get("checklists") or {})
            entries = list(checklists.get(k) or [])
            kept = [it for it in entries if int(it.get("id", -1)) != item_id]
            if len(kept) == len(entries):
                raise HTTPException(status_code=404, detail=f"Item #{item_id} not found in '{k}'.")
            checklists[k] = kept
            st["checklists"] = checklists
        elif k == "reminder":
            entries = list(st.get("reminders") or [])
            kept = [r for r in entries if int(r.get("id", -1)) != item_id]
            if len(kept) == len(entries):
                raise HTTPException(status_code=404, detail=f"Reminder #{item_id} not found.")
            st["reminders"] = kept
        elif k == "note":
            entries = list(st.get("notes") or [])
            kept = [n for n in entries if int(n.get("id", -1)) != item_id]
            if len(kept) == len(entries):
                raise HTTPException(status_code=404, detail=f"Note #{item_id} not found.")
            st["notes"] = kept
        else:
            raise HTTPException(status_code=400, detail=f"Invalid kind '{kind}'.")
        _save_state(st)
        return {"status": "deleted", "kind": k, "id": item_id}

    @app.get("/nadia/ui/calendar/events")
    async def ui_calendar_events_list(
        range_desc: str = "upcoming",
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        sources = [s.model_dump(mode="json") for s in load_calendar_sources()]
        if start_date and end_date:
            try:
                sd = dt.date.fromisoformat(start_date.strip()[:10])
                ed = dt.date.fromisoformat(end_date.strip()[:10])
                w_start = dt.datetime(sd.year, sd.month, sd.day, 0, 0)
                w_end = dt.datetime(ed.year, ed.month, ed.day, 23, 59, 59)
            except ValueError as exc:
                raise HTTPException(
                    status_code=400, detail="Invalid start_date/end_date (use YYYY-MM-DD)."
                ) from exc
            events, warnings = await anyio.to_thread.run_sync(
                lambda: _fetch_all_events(w_start, w_end)
            )
            return {
                "range": f"{sd.isoformat()}..{ed.isoformat()}",
                "events": [e.model_dump(mode="json") for e in events],
                "warnings": warnings,
                "sources": sources,
            }
        res = await anyio.to_thread.run_sync(lambda: list_calendar_events(range_desc))
        return {
            "range": res.data.get("range", range_desc),
            "events": list(res.data.get("events") or []),
            "warnings": list(res.data.get("warnings") or []),
            "sources": sources,
        }

    @app.post("/nadia/ui/calendar/events")
    async def ui_calendar_events_create(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        title = str(body.get("title") or "").strip()
        start = str(body.get("start") or "").strip()
        duration = int(body.get("duration_minutes") or 60)
        location = str(body.get("location") or "").strip()
        cal_name = str(body.get("calendar") or "local").strip() or "local"
        if not title or not start:
            raise HTTPException(status_code=400, detail="Provide 'title' and 'start'.")
        try:
            res = create_calendar_event(
                title=title,
                start=start,
                duration_minutes=duration,
                location=location,
                calendar=cal_name,
                policy=tool_policy,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {
            "status": "ok" if res.ok else "error",
            "ok": res.ok,
            "summary": res.summary,
            "event": res.data.get("event"),
            "conflicts": list(res.data.get("conflicts") or []),
        }

    @app.post("/nadia/ui/calendar/merge")
    async def ui_calendar_events_merge() -> dict[str, Any]:
        res = merge_calendar_events(date_desc="all", policy=tool_policy)
        return {"ok": res.ok, "summary": res.summary, "data": res.data}

    @app.delete("/nadia/ui/calendar/events/{event_id}")
    async def ui_calendar_events_delete(event_id: str, calendar: str = "local") -> dict[str, Any]:
        try:
            res = delete_calendar_event(event_id=event_id, calendar=calendar, policy=tool_policy)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        return {
            "status": "deleted" if res.ok else "not_found",
            "ok": res.ok,
            "summary": res.summary,
        }

    @app.get("/nadia/ui/memory")
    async def ui_memory_list() -> dict[str, Any]:
        if optical_index is None:
            return {"count": 0, "pages": []}
        pages = list(optical_index.list_pages())
        pages.reverse()
        trimmed = pages[:40]
        return {
            "count": len(pages),
            "pages": [p.model_dump(mode="json") for p in trimmed],
        }
