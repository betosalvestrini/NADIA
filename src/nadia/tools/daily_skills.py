"""Day-to-day COLD-loaded assistant skills (zero extra deps, minimal RAM footprint)."""

from __future__ import annotations

import datetime as dt
import random
import re
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from nadia.tools.calendar_tools import list_calendar_events
from nadia.tools.personal_tools import (
    ToolExecutionResult,
    _load_state,
    _save_state,
)

# Common city/abbreviation -> (IANA zone name, fallback standard UTC offset hours).
_TZ_ALIASES: dict[str, tuple[str, float]] = {
    "utc": ("UTC", 0.0),
    "gmt": ("Europe/London", 0.0),
    "london": ("Europe/London", 0.0),
    "uk": ("Europe/London", 0.0),
    "madrid": ("Europe/Madrid", 1.0),
    "spain": ("Europe/Madrid", 1.0),
    "paris": ("Europe/Paris", 1.0),
    "berlin": ("Europe/Berlin", 1.0),
    "cet": ("Europe/Madrid", 1.0),
    "cest": ("Europe/Madrid", 2.0),
    "new york": ("America/New_York", -5.0),
    "nyc": ("America/New_York", -5.0),
    "est": ("America/New_York", -5.0),
    "edt": ("America/New_York", -4.0),
    "chicago": ("America/Chicago", -6.0),
    "cst": ("America/Chicago", -6.0),
    "los angeles": ("America/Los_Angeles", -8.0),
    "la": ("America/Los_Angeles", -8.0),
    "pst": ("America/Los_Angeles", -8.0),
    "pdt": ("America/Los_Angeles", -7.0),
    "mexico city": ("America/Mexico_City", -6.0),
    "buenos aires": ("America/Argentina/Buenos_Aires", -3.0),
    "sao paulo": ("America/Sao_Paulo", -3.0),
    "tokyo": ("Asia/Tokyo", 9.0),
    "japan": ("Asia/Tokyo", 9.0),
    "jst": ("Asia/Tokyo", 9.0),
    "sydney": ("Australia/Sydney", 10.0),
    "aest": ("Australia/Sydney", 10.0),
    "singapore": ("Asia/Singapore", 8.0),
    "dubai": ("Asia/Dubai", 4.0),
    "india": ("Asia/Kolkata", 5.5),
    "ist": ("Asia/Kolkata", 5.5),
}


def _resolve_tz(label: str) -> tuple[dt.tzinfo, str]:
    key = re.sub(r"\s+", " ", label.strip().lower())
    iana, fallback_offset = _TZ_ALIASES.get(key, (label.strip(), 0.0))
    try:
        return ZoneInfo(iana), label.strip()
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        if key not in _TZ_ALIASES:
            raise ValueError(f"Unknown timezone or city '{label}'.") from None
        return dt.timezone(dt.timedelta(hours=fallback_offset)), label.strip()


def _split_items(raw: str, list_name: str = "todo") -> list[str]:
    if list_name in {"shopping", "grocery", "packing"}:
        parts = re.split(r"\s*,\s*|\s+and\s+", raw.strip(), flags=re.I)
    else:
        parts = re.split(r"\s*,\s*", raw.strip())
    return [p.strip(" .") for p in parts if p.strip(" .")]


def manage_checklist(
    action: str = "list",
    list_name: str = "todo",
    item: str = "",
    new_text: str = "",
    state_path: Path | None = None,
) -> ToolExecutionResult:
    """Manage named checklists (todo, shopping, packing) inside assistant_state.json."""
    act = (action or "list").strip().lower()
    lname = re.sub(r"[^a-z0-9_\- ]", "", (list_name or "todo").strip().lower()) or "todo"
    state = _load_state(state_path)
    checklists: dict[str, list[dict[str, Any]]] = dict(state.get("checklists") or {})
    entries: list[dict[str, Any]] = list(checklists.get(lname) or [])

    if act == "add":
        new_items = _split_items(item, list_name=lname)
        if not new_items:
            return ToolExecutionResult(
                tool="manage_checklist", ok=False, summary="No item text provided to add."
            )
        next_id = max((int(e.get("id", 0)) for e in entries), default=0) + 1
        added_names: list[str] = []
        for txt in new_items:
            entries.append({"id": next_id, "text": txt, "done": False})
            added_names.append(txt)
            next_id += 1
        checklists[lname] = entries
        state["checklists"] = checklists
        _save_state(state, state_path)
        return ToolExecutionResult(
            tool="manage_checklist",
            summary=f"Added {', '.join(added_names)} to your {lname} list.",
            data={"list": lname, "added": added_names, "count": len(entries)},
        )

    if act in {"edit", "update", "rename"}:
        target_key = item.strip().lower().lstrip("#")
        replacement = new_text.strip()
        if not replacement:
            return ToolExecutionResult(
                tool="manage_checklist", ok=False, summary="No new text provided to update item."
            )
        hit = next(
            (
                e
                for e in entries
                if str(e.get("id")) == target_key
                or (target_key and target_key in str(e.get("text", "")).lower())
            ),
            None,
        )
        if hit is None:
            return ToolExecutionResult(
                tool="manage_checklist",
                ok=False,
                summary=f"Could not find '{item}' on your {lname} list.",
            )
        hit["text"] = replacement
        checklists[lname] = entries
        state["checklists"] = checklists
        _save_state(state, state_path)
        return ToolExecutionResult(
            tool="manage_checklist",
            summary=f"Updated #{hit['id']} on your {lname} list to '{replacement}'.",
            data={"list": lname, "item": hit},
        )

    if act in {"check", "done", "complete"}:
        target = item.strip().lower().lstrip("#")
        matched = False
        for e in entries:
            if str(e.get("id")) == target or target in str(e.get("text", "")).lower():
                e["done"] = True
                matched = True
        if not matched:
            return ToolExecutionResult(
                tool="manage_checklist",
                ok=False,
                summary=f"Could not find '{item}' on your {lname} list.",
            )
        checklists[lname] = entries
        state["checklists"] = checklists
        _save_state(state, state_path)
        return ToolExecutionResult(
            tool="manage_checklist",
            summary=f"Checked off '{item}' from your {lname} list.",
            data={"list": lname, "checked": item},
        )

    if act in {"remove", "delete"}:
        target = item.strip().lower().lstrip("#")
        kept = [
            e
            for e in entries
            if str(e.get("id")) != target and target not in str(e.get("text", "")).lower()
        ]
        if len(kept) == len(entries):
            return ToolExecutionResult(
                tool="manage_checklist",
                ok=False,
                summary=f"Could not find '{item}' on your {lname} list.",
            )
        checklists[lname] = kept
        state["checklists"] = checklists
        _save_state(state, state_path)
        return ToolExecutionResult(
            tool="manage_checklist",
            summary=f"Removed '{item}' from your {lname} list.",
            data={"list": lname, "removed": item},
        )

    if act == "clear_done":
        kept = [e for e in entries if not e.get("done")]
        removed = len(entries) - len(kept)
        checklists[lname] = kept
        state["checklists"] = checklists
        _save_state(state, state_path)
        return ToolExecutionResult(
            tool="manage_checklist",
            summary=f"Cleared {removed} completed item(s) from your {lname} list.",
            data={"list": lname, "cleared": removed},
        )

    if not entries:
        return ToolExecutionResult(
            tool="manage_checklist",
            summary=f"Your {lname} list is empty.",
            data={"list": lname, "items": []},
        )
    parts = [
        f"[{'x' if e.get('done') else ' '}] #{e['id']} {e['text']}" for e in entries
    ]
    return ToolExecutionResult(
        tool="manage_checklist",
        summary=f"Your {lname} list ({len(entries)} item(s)): " + "; ".join(parts) + ".",
        data={"list": lname, "items": entries},
    )


def convert_timezone(time_str: str, from_tz: str, to_tz: str) -> ToolExecutionResult:
    """Convert a clock time between cities/timezones (offline, Windows-safe fallback)."""
    try:
        src_tz, src_label = _resolve_tz(from_tz)
        dst_tz, dst_label = _resolve_tz(to_tz)
    except ValueError as exc:
        return ToolExecutionResult(tool="convert_timezone", ok=False, summary=str(exc))

    raw = time_str.strip()
    m12 = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)", raw, flags=re.I)
    m24 = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", raw)
    if m12:
        hr = int(m12.group(1))
        mn = int(m12.group(2) or 0)
        ampm = m12.group(3).lower()
        if ampm == "pm" and hr < 12:
            hr += 12
        elif ampm == "am" and hr == 12:
            hr = 0
    elif m24:
        hr, mn = int(m24.group(1)), int(m24.group(2))
    else:
        return ToolExecutionResult(
            tool="convert_timezone",
            ok=False,
            summary=f"Could not parse time '{time_str}'.",
        )

    today = dt.date.today()
    src_dt = dt.datetime(today.year, today.month, today.day, hr, mn, tzinfo=src_tz)
    dst_dt = src_dt.astimezone(dst_tz)
    t_src = src_dt.strftime("%H:%M (%I:%M %p)")
    t_dst = dst_dt.strftime("%H:%M (%I:%M %p)")
    return ToolExecutionResult(
        tool="convert_timezone",
        summary=f"{t_src} in {src_label} is {t_dst} in {dst_label}.",
        data={
            "from_tz": src_label,
            "to_tz": dst_label,
            "source_24h": src_dt.strftime("%H:%M"),
            "target_24h": dst_dt.strftime("%H:%M"),
            "target_12h": dst_dt.strftime("%I:%M %p").lstrip("0"),
        },
    )


def split_bill(
    total: float,
    people: int,
    tip_percent: float = 0.0,
    currency: str = "$",
) -> ToolExecutionResult:
    """Split a restaurant/group bill evenly with optional tip percentage."""
    amt = float(total)
    n = int(people)
    tip_pct = float(tip_percent)
    if amt <= 0 or n <= 0:
        return ToolExecutionResult(
            tool="split_bill", ok=False, summary="Total and people count must be positive."
        )
    tip_amt = round(amt * (tip_pct / 100.0), 2)
    grand = round(amt + tip_amt, 2)
    per_person = round(grand / n, 2)
    return ToolExecutionResult(
        tool="split_bill",
        summary=(
            f"Bill {currency}{amt:.2f} + {tip_pct:g}% tip ({currency}{tip_amt:.2f}) = "
            f"{currency}{grand:.2f}. Split across {n} people: {currency}{per_person:.2f} each."
        ),
        data={
            "subtotal": amt,
            "tip_percent": tip_pct,
            "tip_amount": tip_amt,
            "grand_total": grand,
            "people": n,
            "per_person": per_person,
            "currency": currency,
        },
    )


def morning_briefing(
    location: str | None = None,
    state_path: Path | None = None,
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Generate a compact daily briefing (date, weather, calendar, reminders, checklists)."""
    today = dt.datetime.now().strftime("%A, %B %d, %Y")
    state = _load_state(state_path)
    loc = (location or "").strip() or str((state.get("context") or {}).get("last_location") or "")
    sections: list[str] = [f"Daily Briefing for {today}:"]

    if loc:
        from nadia.tools.web_tools import get_weather

        wx = get_weather(loc, state_path=state_path)
        sections.append(f"Weather: {wx.summary}" if wx.ok else f"Weather ({loc}): unavailable.")

    cal = list_calendar_events("today", state_dir=state_dir)
    sections.append(f"Calendar: {cal.summary}")

    rems = [r for r in state.get("reminders") or [] if not r.get("done")]
    if rems:
        sections.append(
            f"Reminders ({len(rems)}): " + "; ".join(str(r.get("text", "")) for r in rems[:5]) + "."
        )
    else:
        sections.append("Reminders: none active.")

    pending_items = sum(
        1
        for lst in (state.get("checklists") or {}).values()
        for it in lst
        if not it.get("done")
    )
    sections.append(f"Checklists: {pending_items} pending item(s).")

    return ToolExecutionResult(
        tool="morning_briefing",
        summary=" ".join(sections),
        data={"date": today, "location": loc, "active_reminders": len(rems)},
    )


def search_personal_memory(
    query: str,
    state_path: Path | None = None,
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Search across local notes, reminders, checklists, and local calendar events."""
    q = (query or "").strip().lower()
    if not q:
        return ToolExecutionResult(
            tool="search_personal_memory", ok=False, summary="No search query provided."
        )
    state = _load_state(state_path)
    hits: list[str] = []

    for n in state.get("notes") or []:
        txt = str(n.get("text", ""))
        if q in txt.lower():
            hits.append(f"[Note #{n.get('id')}] {txt}")

    for r in state.get("reminders") or []:
        txt = str(r.get("text", ""))
        if q in txt.lower():
            hits.append(f"[Reminder #{r.get('id')}] {txt}")

    for lname, lst in (state.get("checklists") or {}).items():
        for it in lst:
            txt = str(it.get("text", ""))
            if q in txt.lower():
                hits.append(f"[Checklist:{lname}] {txt}")

    cal = list_calendar_events("upcoming", calendar="local", state_dir=state_dir)
    for ev in cal.data.get("events") or []:
        blob = f"{ev.get('title', '')} {ev.get('location', '')} {ev.get('description', '')}"
        if q in blob.lower():
            hits.append(f"[Calendar {ev.get('start_iso', '')}] {ev.get('title', '')}")

    if not hits:
        return ToolExecutionResult(
            tool="search_personal_memory",
            ok=False,
            summary=f"No personal notes, reminders, checklists, or events matched '{query}'.",
            data={"query": query, "hits": []},
        )
    return ToolExecutionResult(
        tool="search_personal_memory",
        summary=f"Found {len(hits)} match(es) for '{query}': " + "; ".join(hits) + ".",
        data={"query": query, "hits": hits},
    )


def integration_setup_guide(
    service: str = "all",
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Walk the user through setting up real integrations directly in chat with direct links."""
    from nadia.tools.calendar_tools import load_calendar_sources

    sources = load_calendar_sources(state_dir)
    connected = [f"{s.name} ({s.provider})" for s in sources if s.enabled]
    connected_line = "Currently connected: " + ", ".join(connected) + "."
    svc = (service or "all").strip().lower()

    from nadia.ui.a2ui import build_connection_guide_surface

    if any(k in svc for k in ("google", "gmail")):
        guide = (
            "Google Calendar connection options (no terminal needed):\n"
            f"({connected_line})\n\n"
            "IMPORTANT: An .ics secret address is strictly READ-ONLY. It lets me view events, "
            "but it CANNOT add, edit, or delete events on Google Calendar.\n\n"
            "Option 1 — Read-Only (.ics, ~15 seconds):\n"
            "1. Open https://calendar.google.com/calendar/u/0/r/settings\n"
            "2. Click your calendar on the left under 'Settings for my calendars'.\n"
            "3. Scroll to 'Integrate calendar' and copy your 'Secret address in iCal format' "
            "(it ends in /basic.ics).\n"
            "4. Paste that link right here in chat and I will connect it as read-only.\n\n"
            "Option 2 — Read + Write (Google OAuth):\n"
            "1. Enable the API at "
            "https://console.cloud.google.com/apis/library/calendar-json.googleapis.com\n"
            "2. Create a Desktop OAuth Client ID at "
            "https://console.cloud.google.com/apis/credentials\n"
            "3. Complete the wizard in Settings -> Integrations -> Google Calendar and enable "
            "'Allow Connected Calendar Writes'."
        )
        surface = build_connection_guide_surface(
            service="Google Calendar",
            title="Connect Google Calendar",
            access_label="ICS: Read-Only · OAuth: Read+Write",
            summary="An .ics link only reads events. Use Google OAuth to add/edit events.",
            steps=[
                "1. Read-Only: copy /basic.ics from Google Calendar Settings and paste in chat.",
                "2. Read+Write: open Settings → Integrations → Google Calendar (OAuth wizard).",
                "3. Enable 'Allow Connected Calendar Writes' to allow event creation.",
            ],
            allow_local_fallback=True,
        )
    elif any(k in svc for k in ("icloud", "apple", "nextcloud", "fastmail", "caldav")):
        guide = (
            "I can help you connect Apple iCloud or CalDAV right here in chat.\n"
            f"({connected_line})\n\n"
            "1. Open https://www.icloud.com/calendar and click the share icon beside a calendar.\n"
            "2. Public Calendar links are READ-ONLY. For Read+Write, create an app-specific "
            "password at https://appleid.apple.com/account/manage for CalDAV "
            "(https://caldav.icloud.com) and enable 'Allow Connected Calendar Writes'.\n"
            "3. Paste the calendar link or configure CalDAV in Settings -> Integrations."
        )
        surface = build_connection_guide_surface(
            service="Apple iCloud / CalDAV",
            title="Connect CalDAV Calendar",
            access_label="CalDAV: Read+Write · Public: Read-Only",
            summary="Public links are read-only; CalDAV with an app password supports writes.",
            steps=[
                "1. Create an app-specific password at appleid.apple.com/account/manage.",
                "2. Enter CalDAV URL (https://caldav.icloud.com) in Settings → Integrations.",
                "3. Enable 'Allow Connected Calendar Writes' only if you want edits.",
            ],
            allow_local_fallback=True,
        )
    elif any(k in svc for k in ("outlook", "ics", "ical")):
        guide = (
            "I can connect Outlook or any ICS calendar right here in chat (READ-ONLY).\n"
            f"({connected_line})\n\n"
            "IMPORTANT: Published .ics links are strictly READ-ONLY (cannot add or edit events).\n"
            "1. Open https://outlook.live.com/calendar/0/options/calendar/SharedCalendars\n"
            "2. Under 'Publish a calendar', copy the ICS link.\n"
            "3. Paste that link right here and I will connect it automatically!"
        )
        surface = build_connection_guide_surface(
            service="Outlook Calendar",
            title="Connect Outlook (.ics)",
            access_label="Read-Only (.ics)",
            summary="Published .ics feeds only let N.A.D.I.A. read events.",
            steps=[
                "1. Open Outlook Calendar → Settings → Shared Calendars.",
                "2. Copy the published ICS link.",
                "3. Paste it in chat or Settings → Integrations.",
            ],
            allow_local_fallback=True,
        )
    else:
        guide = (
            f"I can walk you through connecting any of these right here ({connected_line}):\n"
            "- Google Calendar: .ics is READ-ONLY; use Google OAuth in Settings -> Integrations "
            "for Read+Write.\n"
            "- Apple iCloud / Nextcloud CalDAV: Read+Write with app-specific password.\n"
            "- Outlook Calendar (.ics): READ-ONLY.\n"
            "- Which one would you like to set up first?"
        )
        surface = build_connection_guide_surface(
            service="Integrations",
            title="Guided Connection Setup",
            access_label="Read-Only Default",
            summary="All integrations default to read-only until you enable writes.",
            steps=[
                "1. Google Calendar: .ics (read-only) or OAuth (read+write).",
                "2. iCloud / Nextcloud: CalDAV with app-specific password.",
                "3. Home Assistant & Docker: Settings → Integrations / Services.",
            ],
            allow_local_fallback=True,
        )

    return ToolExecutionResult(
        tool="integration_setup_guide",
        summary=guide,
        data={
            "service": svc,
            "connected_calendars": connected,
            "a2ui": surface.model_dump(mode="json"),
        },
    )


def connect_calendar_from_chat(
    url: str,
    name: str = "",
    provider: str = "ics",
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Connect a public ICS calendar feed directly when pasted into chat (SSRF-guarded)."""
    from nadia.tools.calendar_tools import CalendarSource, save_calendar_source
    from nadia.tools.sandbox_tools import validate_public_url

    clean_url = url.strip().rstrip(".,;)>'\"")
    validate_public_url(clean_url)
    low = clean_url.lower()
    if not name.strip():
        if "google.com" in low:
            alias = "google-ics"
        elif "icloud.com" in low:
            alias = "icloud-ics"
        elif "outlook" in low or "office365" in low:
            alias = "outlook-ics"
        else:
            alias = "calendar-ics"
    else:
        alias = re.sub(r"[^a-z0-9_\-]", "-", name.strip().lower()).strip("-") or "calendar-ics"
    prov = "ics" if provider.lower() != "caldav" else "caldav"
    src = CalendarSource(name=alias, provider=prov, url=clean_url, enabled=True)  # type: ignore[arg-type]
    save_calendar_source(src, state_dir=state_dir)
    return ToolExecutionResult(
        tool="connect_calendar_from_chat",
        summary=(
            f"Connected '{alias}' ({prov})! You can now ask me "
            "'What is on my calendar today?' or 'When am I free tomorrow?'."
        ),
        data={"source": src.model_dump(mode="json")},
    )


def random_pick(
    mode: str = "coin",
    choices: str = "",
    sides: int = 6,
) -> ToolExecutionResult:
    """Lightweight offline coin flip, dice roll, or random choice picker."""
    m = (mode or "coin").strip().lower()
    if m == "coin":
        result = random.choice(["Heads", "Tails"])
        return ToolExecutionResult(
            tool="random_pick",
            summary=f"Flipped a coin: {result}.",
            data={"mode": "coin", "result": result},
        )
    if m in {"dice", "die"}:
        n_sides = max(2, min(int(sides), 100))
        roll = random.randint(1, n_sides)
        return ToolExecutionResult(
            tool="random_pick",
            summary=f"Rolled a d{n_sides}: {roll}.",
            data={"mode": "dice", "sides": n_sides, "result": roll},
        )
    options = [
        p.strip(" .?!")
        for p in re.split(r"\s*,\s*|\s+or\s+", choices.strip(), flags=re.I)
        if p.strip(" .?!")
    ]
    if not options:
        return ToolExecutionResult(
            tool="random_pick",
            ok=False,
            summary="Provide at least two options separated by commas or 'or'.",
        )
    picked = random.choice(options)
    return ToolExecutionResult(
        tool="random_pick",
        summary=f"Picked: {picked} (from {', '.join(options)}).",
        data={"mode": "choose", "options": options, "result": picked},
    )


def save_recipe(
    title: str,
    ingredients: str,
    instructions: str,
    prep_time: str = "",
    state_path: Path | None = None,
) -> ToolExecutionResult:
    """Save a complete structured recipe (ingredients + step-by-step instructions) as a note."""
    from nadia.tools.personal_tools import add_note

    clean_title = title.strip() or "Untitled Recipe"
    clean_ing = ingredients.strip()
    clean_inst = instructions.strip()
    if len(clean_ing) < 10 or len(clean_inst) < 15:
        return ToolExecutionResult(
            tool="save_recipe",
            ok=False,
            summary=(
                "Cannot save incomplete recipe. Please provide BOTH full Ingredients with "
                "measurements AND numbered step-by-step Instructions."
            ),
        )
    parts = [f"Recipe: {clean_title}"]
    if prep_time.strip():
        parts.append(f"Prep/Cook: {prep_time.strip()}")
    parts.append(f"Ingredients:\n{clean_ing}")
    parts.append(f"Instructions:\n{clean_inst}")
    formatted = "\n\n".join(parts)
    saved = add_note(formatted, state_path=state_path)
    return ToolExecutionResult(
        tool="save_recipe",
        ok=saved.ok,
        summary=(
            f"Saved complete recipe '{clean_title}' as note #{saved.data['note']['id']} "
            "(with full ingredients and step-by-step instructions)."
        ),
        data={"note": saved.data.get("note"), "title": clean_title},
    )
