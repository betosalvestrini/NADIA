"""Multi-provider calendar connector (local, ICS, Google Calendar REST v3, CalDAV).

Pure stdlib + httpx (zero heavy client-library dependencies) and COLD lazy-loaded.
Remote writes/deletes (Google Calendar / CalDAV) require `policy.allow_side_effects=True`.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import time
import urllib.parse
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Literal

import httpx
from pydantic import BaseModel

from nadia.tools.personal_tools import ToolExecutionResult
from nadia.tools.sandbox_tools import ToolPolicy, validate_public_url

CalendarProvider = Literal["local", "ics", "google", "caldav"]


class CalendarEvent(BaseModel):
    """Normalized calendar event across local, ICS, Google, and CalDAV providers."""

    id: str
    title: str
    start_iso: str
    end_iso: str
    location: str = ""
    description: str = ""
    calendar: str = "local"
    provider: CalendarProvider = "local"


class CalendarSource(BaseModel):
    """Configured calendar source saved in calendars.json."""

    name: str
    provider: CalendarProvider
    url: str = ""
    calendar_id: str = "primary"
    username: str = ""
    password_env: str = ""
    enabled: bool = True


def default_calendar_dir() -> Path:
    state_dir = os.environ.get("NADIA_STATE_DIR")
    if state_dir:
        return Path(state_dir)
    return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))


def _sources_path(state_dir: Path | None = None) -> Path:
    return (Path(state_dir) if state_dir else default_calendar_dir()) / "calendars.json"


def _local_events_path(state_dir: Path | None = None) -> Path:
    return (Path(state_dir) if state_dir else default_calendar_dir()) / "calendar_local.json"


def _tokens_path(state_dir: Path | None = None) -> Path:
    return (Path(state_dir) if state_dir else default_calendar_dir()) / "calendar_tokens.json"


def _write_json_atomic(path: Path, data: Any, *, private: bool = False) -> None:
    from nadia.state_io import atomic_write_json

    atomic_write_json(path, data, chmod_0600=private)


def _read_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_calendar_sources(state_dir: Path | None = None) -> list[CalendarSource]:
    """Load configured calendar sources, always including built-in 'local'."""
    raw = _read_json(_sources_path(state_dir), [])
    sources = [CalendarSource.model_validate(item) for item in raw] if isinstance(raw, list) else []
    if not any(s.name == "local" for s in sources):
        sources.insert(0, CalendarSource(name="local", provider="local", enabled=True))
    return sources


def save_calendar_source(source: CalendarSource, state_dir: Path | None = None) -> Path:
    """Add or update a calendar source in calendars.json."""
    existing = [s for s in load_calendar_sources(state_dir) if s.name != source.name]
    existing.append(source)
    p = _sources_path(state_dir)
    _write_json_atomic(p, [s.model_dump(mode="json") for s in existing])
    return p


def remove_calendar_source(name: str, state_dir: Path | None = None) -> bool:
    if name == "local":
        return False
    existing = load_calendar_sources(state_dir)
    kept = [s for s in existing if s.name != name]
    if len(kept) == len(existing):
        return False
    _write_json_atomic(_sources_path(state_dir), [s.model_dump(mode="json") for s in kept])
    return True


def _load_local_events(state_dir: Path | None = None) -> list[CalendarEvent]:
    raw = _read_json(_local_events_path(state_dir), [])
    if not isinstance(raw, list):
        return []
    out: list[CalendarEvent] = []
    for item in raw:
        try:
            out.append(CalendarEvent.model_validate(item))
        except Exception:
            continue
    return out


def _save_local_events(events: list[CalendarEvent], state_dir: Path | None = None) -> None:
    _write_json_atomic(
        _local_events_path(state_dir),
        [e.model_dump(mode="json") for e in events],
    )


# ---------------------------------------------------------------------------
# Natural date/time & range parsing
# ---------------------------------------------------------------------------

_WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

_MONTHS = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


def _parse_clock_time(text: str) -> tuple[int, int] | None:
    m12 = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", text, flags=re.I)
    if m12:
        hr = int(m12.group(1))
        mn = int(m12.group(2) or 0)
        ampm = m12.group(3).lower()
        if ampm == "pm" and hr < 12:
            hr += 12
        elif ampm == "am" and hr == 12:
            hr = 0
        if 0 <= hr <= 23 and 0 <= mn <= 59:
            return hr, mn
    m24 = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", text)
    if m24:
        return int(m24.group(1)), int(m24.group(2))
    return None


def parse_event_datetime(text: str, *, now: dt.datetime | None = None) -> dt.datetime:
    """Parse ISO or natural date/time strings into a naive local datetime."""
    ref = now if now is not None else dt.datetime.now()
    raw = text.strip()
    # Direct ISO match: 2026-12-28 10:00 or 2026-12-28T10:00(:00)
    m_iso = re.search(r"(\d{4}-\d{2}-\d{2})(?:[T\s]+(\d{1,2}:\d{2}(?::\d{2})?))?", raw)
    if m_iso:
        day = dt.date.fromisoformat(m_iso.group(1))
        if m_iso.group(2):
            parts = [int(x) for x in m_iso.group(2).split(":")]
            return dt.datetime(day.year, day.month, day.day, parts[0], parts[1])
        clk = _parse_clock_time(raw) or (9, 0)
        return dt.datetime(day.year, day.month, day.day, clk[0], clk[1])

    low = raw.lower()
    clk = _parse_clock_time(low) or (9, 0)
    if "tomorrow" in low:
        day = ref.date() + dt.timedelta(days=1)
        return dt.datetime(day.year, day.month, day.day, clk[0], clk[1])
    if "today" in low:
        day = ref.date()
        return dt.datetime(day.year, day.month, day.day, clk[0], clk[1])
    # Month-day parsing: "January 10", "Jan 10th, 2027", "10 January", "10th of Jan"
    month_pat = "|".join(sorted(_MONTHS.keys(), key=len, reverse=True))
    m_md = re.search(
        rf"\b(?P<mon>{month_pat})\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?"
        rf"(?:,?\s+(?P<yr>20\d{{2}}))?\b",
        low,
    )
    m_dm = (
        None
        if m_md
        else re.search(
            rf"\b(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?"
            rf"(?P<mon>{month_pat})(?:,?\s+(?P<yr>20\d{{2}}))?\b",
            low,
        )
    )
    m_named = m_md or m_dm
    if m_named:
        month_num = _MONTHS[m_named.group("mon")]
        day_num = int(m_named.group("day"))
        yr_str = m_named.group("yr")
        year = int(yr_str) if yr_str else ref.year
        try:
            cand_day = dt.date(year, month_num, day_num)
            if not yr_str and cand_day < ref.date():
                cand_day = dt.date(year + 1, month_num, day_num)
            return dt.datetime(cand_day.year, cand_day.month, cand_day.day, clk[0], clk[1])
        except ValueError:
            pass
    for name, idx in _WEEKDAYS.items():
        if name in low:
            delta = (idx - ref.weekday()) % 7
            if delta == 0 or "next " in low:
                delta = delta or 7
            day = ref.date() + dt.timedelta(days=delta)
            return dt.datetime(day.year, day.month, day.day, clk[0], clk[1])
    # Bare clock time -> today (or tomorrow if already passed)
    cand = dt.datetime(ref.year, ref.month, ref.day, clk[0], clk[1])
    return cand


def _resolve_range_window(
    range_desc: str, *, now: dt.datetime | None = None
) -> tuple[dt.datetime, dt.datetime, str]:
    ref = now if now is not None else dt.datetime.now()
    low = (range_desc or "today").strip().lower()
    if "tomorrow" in low:
        d = ref.date() + dt.timedelta(days=1)
        return (
            dt.datetime(d.year, d.month, d.day, 0, 0),
            dt.datetime(d.year, d.month, d.day, 23, 59, 59),
            f"tomorrow ({d.isoformat()})",
        )
    if "week" in low:
        d = ref.date()
        end = d + dt.timedelta(days=7)
        return (
            dt.datetime(d.year, d.month, d.day, 0, 0),
            dt.datetime(end.year, end.month, end.day, 23, 59, 59),
            "the next 7 days",
        )
    # Named month lookup (e.g., "what about the one in January")
    m_month = re.search(
        r"\b(" + "|".join(sorted(_MONTHS.keys(), key=len, reverse=True)) + r")\b",
        low,
    )
    if m_month:
        month_num = _MONTHS[m_month.group(1)]
        m_yr = re.search(r"\b(20\d{2})\b", low)
        year = int(m_yr.group(1)) if m_yr else (
            ref.year + 1 if month_num < ref.month else ref.year
        )
        start_d = dt.date(year, month_num, 1)
        if month_num == 12:
            end_d = dt.date(year, 12, 31)
        else:
            end_d = dt.date(year, month_num + 1, 1) - dt.timedelta(days=1)
        return (
            dt.datetime(start_d.year, start_d.month, start_d.day, 0, 0),
            dt.datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59),
            start_d.strftime("%B %Y"),
        )
    if "all" in low:
        start_d = ref.date() - dt.timedelta(days=1)
        end_d = ref.date() + dt.timedelta(days=120)
        return (
            dt.datetime(start_d.year, start_d.month, start_d.day, 0, 0),
            dt.datetime(end_d.year, end_d.month, end_d.day, 23, 59, 59),
            "all upcoming events (next 120 days)",
        )
    if "upcoming" in low:
        d = ref.date()
        end = d + dt.timedelta(days=30)
        return (
            dt.datetime(d.year, d.month, d.day, 0, 0),
            dt.datetime(end.year, end.month, end.day, 23, 59, 59),
            "the next 30 days",
        )
    m_iso = re.search(r"(\d{4}-\d{2}-\d{2})", low)
    if m_iso:
        d = dt.date.fromisoformat(m_iso.group(1))
        return (
            dt.datetime(d.year, d.month, d.day, 0, 0),
            dt.datetime(d.year, d.month, d.day, 23, 59, 59),
            d.isoformat(),
        )
    d = ref.date()
    return (
        dt.datetime(d.year, d.month, d.day, 0, 0),
        dt.datetime(d.year, d.month, d.day, 23, 59, 59),
        f"today ({d.isoformat()})",
    )


# ---------------------------------------------------------------------------
# Pure-Python RFC 5545 .ics parser & exporter
# ---------------------------------------------------------------------------


def _unfold_ics(text: str) -> list[str]:
    out: list[str] = []
    for raw_ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw_ln.startswith((" ", "\t")) and out:
            out[-1] += raw_ln[1:]
        else:
            out.append(raw_ln)
    return out


def _parse_ics_dt(val: str) -> dt.datetime | None:
    s = val.strip()
    m_utc = re.match(r"^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$", s)
    if m_utc:
        y, mo, d, h, mi, se = (int(x) for x in m_utc.groups())
        utc_dt = dt.datetime(y, mo, d, h, mi, se, tzinfo=dt.timezone.utc)
        return utc_dt.astimezone().replace(tzinfo=None)
    m_loc = re.match(r"^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})?$", s)
    if m_loc:
        y, mo, d, h, mi = (int(x) for x in m_loc.groups()[:5])
        se = int(m_loc.group(6) or 0)
        return dt.datetime(y, mo, d, h, mi, se)
    m_day = re.match(r"^(\d{4})(\d{2})(\d{2})$", s)
    if m_day:
        y, mo, d = (int(x) for x in m_day.groups())
        return dt.datetime(y, mo, d, 0, 0)
    return None


def parse_ics_events(
    ics_text: str,
    *,
    calendar_name: str = "ics",
    provider: CalendarProvider = "ics",
    window_start: dt.datetime | None = None,
    window_end: dt.datetime | None = None,
) -> list[CalendarEvent]:
    """Parse RFC 5545 VEVENT blocks with optional DAILY/WEEKLY RRULE expansion."""
    lines = _unfold_ics(ics_text)
    events: list[CalendarEvent] = []
    cur: dict[str, str] | None = None
    for ln in lines:
        if ln == "BEGIN:VEVENT":
            cur = {}
            continue
        if ln == "END:VEVENT" and cur is not None:
            uid = cur.get("UID") or uuid.uuid4().hex[:12]
            summary = cur.get("SUMMARY", "Untitled").replace("\\,", ",").replace("\\n", " ")
            start = _parse_ics_dt(cur.get("DTSTART", ""))
            if start is not None:
                end = _parse_ics_dt(cur.get("DTEND", "")) or (start + dt.timedelta(hours=1))
                dur = end - start
                rrule = cur.get("RRULE", "")
                starts = [start]
                if rrule and window_end is not None:
                    freq_m = re.search(r"FREQ=(DAILY|WEEKLY)", rrule, flags=re.I)
                    if freq_m:
                        step = dt.timedelta(days=1 if freq_m.group(1).upper() == "DAILY" else 7)
                        nxt = start + step
                        count = 0
                        while nxt <= window_end and count < 60:
                            starts.append(nxt)
                            nxt += step
                            count += 1
                for idx, st in enumerate(starts):
                    en = st + dur
                    if window_start and en < window_start:
                        continue
                    if window_end and st > window_end:
                        continue
                    ev_id = uid if idx == 0 else f"{uid}_{st.strftime('%Y%m%d')}"
                    events.append(
                        CalendarEvent(
                            id=ev_id,
                            title=summary,
                            start_iso=st.isoformat(timespec="minutes"),
                            end_iso=en.isoformat(timespec="minutes"),
                            location=cur.get("LOCATION", "").replace("\\,", ","),
                            description=cur.get("DESCRIPTION", "").replace("\\n", " "),
                            calendar=calendar_name,
                            provider=provider,
                        )
                    )
            cur = None
            continue
        if cur is not None and ":" in ln:
            key_raw, val = ln.split(":", 1)
            key = key_raw.split(";", 1)[0].upper()
            cur[key] = val
    return events


def _event_to_vevent(ev: CalendarEvent) -> str:
    st = dt.datetime.fromisoformat(ev.start_iso)
    en = dt.datetime.fromisoformat(ev.end_iso)
    esc = lambda s: s.replace(",", "\\,").replace("\n", "\\n")  # noqa: E731
    lines = [
        "BEGIN:VEVENT",
        f"UID:{ev.id}@nadia.local",
        f"DTSTART:{st.strftime('%Y%m%dT%H%M%S')}",
        f"DTEND:{en.strftime('%Y%m%dT%H%M%S')}",
        f"SUMMARY:{esc(ev.title)}",
    ]
    if ev.location:
        lines.append(f"LOCATION:{esc(ev.location)}")
    if ev.description:
        lines.append(f"DESCRIPTION:{esc(ev.description)}")
    lines.append("END:VEVENT")
    return "\r\n".join(lines)


def export_ics_file(path: Path, state_dir: Path | None = None) -> Path:
    """Export all local calendar events to an RFC 5545 .ics file."""
    events = _load_local_events(state_dir)
    body = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//NADIA//Local Calendar//EN",
        *[_event_to_vevent(e) for e in events],
        "END:VCALENDAR",
        "",
    ]
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\r\n".join(body), encoding="utf-8")
    return out


def import_ics_file(path: Path, state_dir: Path | None = None) -> int:
    """Import events from a local .ics file into the built-in local calendar."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    imported = parse_ics_events(text, calendar_name="local", provider="local")
    existing = _load_local_events(state_dir)
    existing_ids = {e.id for e in existing}
    added = 0
    for ev in imported:
        if ev.id not in existing_ids:
            existing.append(ev)
            existing_ids.add(ev.id)
            added += 1
    _save_local_events(existing, state_dir)
    return added


# ---------------------------------------------------------------------------
# Google Calendar REST v3 & CalDAV (RFC 4791) helpers
# ---------------------------------------------------------------------------


def build_google_oauth_url(
    client_id: str,
    redirect_uri: str = "http://127.0.0.1:8085/callback",
    scope: str = "https://www.googleapis.com/auth/calendar",
) -> str:
    params = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": scope,
            "access_type": "offline",
            "prompt": "consent",
        }
    )
    return f"https://accounts.google.com/o/oauth2/v2/auth?{params}"


def exchange_google_oauth_code(
    *,
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str = "http://127.0.0.1:8085/callback",
    state_dir: Path | None = None,
) -> dict[str, Any]:
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        resp.raise_for_status()
        tok = resp.json()
    saved = {
        **tok,
        "client_id": client_id,
        "client_secret": client_secret,
        "expires_at": time.time() + float(tok.get("expires_in", 3600)) - 60.0,
    }
    _write_json_atomic(_tokens_path(state_dir), saved, private=True)
    return saved


def _get_google_access_token(state_dir: Path | None = None) -> str:
    env_tok = os.environ.get("NADIA_GOOGLE_ACCESS_TOKEN", "").strip()
    if env_tok:
        return env_tok
    tok_path = _tokens_path(state_dir)
    data = _read_json(tok_path, {})
    if not isinstance(data, dict) or not data:
        raise RuntimeError(
            "Google Calendar token missing. Set NADIA_GOOGLE_ACCESS_TOKEN or run "
            "'nadia calendar auth-google'."
        )
    if data.get("access_token") and float(data.get("expires_at", 0)) > time.time():
        return str(data["access_token"])
    refresh = data.get("refresh_token")
    cid = data.get("client_id")
    csec = data.get("client_secret")
    if not (refresh and cid and csec):
        if data.get("access_token"):
            return str(data["access_token"])
        raise RuntimeError("Google Calendar OAuth token expired and cannot be refreshed.")
    with httpx.Client(timeout=15.0) as client:
        resp = client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "refresh_token": refresh,
                "client_id": cid,
                "client_secret": csec,
                "grant_type": "refresh_token",
            },
        )
        resp.raise_for_status()
        refreshed = resp.json()
    data["access_token"] = refreshed["access_token"]
    data["expires_at"] = time.time() + float(refreshed.get("expires_in", 3600)) - 60.0
    _write_json_atomic(tok_path, data, private=True)
    return str(data["access_token"])


def _google_list_events(
    source: CalendarSource,
    w_start: dt.datetime,
    w_end: dt.datetime,
    state_dir: Path | None = None,
) -> list[CalendarEvent]:
    token = _get_google_access_token(state_dir)
    cal_id = urllib.parse.quote(source.calendar_id or "primary", safe="")
    url = f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events"
    params = {
        "timeMin": w_start.astimezone().isoformat(),
        "timeMax": w_end.astimezone().isoformat(),
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": "50",
    }
    with httpx.Client(timeout=15.0) as client:
        resp = client.get(url, params=params, headers={"Authorization": f"Bearer {token}"})
        resp.raise_for_status()
        items = resp.json().get("items") or []
    out: list[CalendarEvent] = []
    for it in items:
        s_raw = (it.get("start") or {}).get("dateTime") or (it.get("start") or {}).get("date")
        e_raw = (it.get("end") or {}).get("dateTime") or (it.get("end") or {}).get("date")
        if not s_raw:
            continue
        out.append(
            CalendarEvent(
                id=str(it.get("id", "")),
                title=str(it.get("summary") or "Untitled"),
                start_iso=str(s_raw)[:16],
                end_iso=str(e_raw or s_raw)[:16],
                location=str(it.get("location") or ""),
                description=str(it.get("description") or ""),
                calendar=source.name,
                provider="google",
            )
        )
    return out


def _caldav_list_events(
    source: CalendarSource, w_start: dt.datetime, w_end: dt.datetime
) -> list[CalendarEvent]:
    validate_public_url(source.url)
    pwd = os.environ.get(source.password_env, "") if source.password_env else ""
    auth = (source.username, pwd) if source.username else None
    body = (
        '<?xml version="1.0" encoding="utf-8" ?>'
        '<C:calendar-query xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
        "<D:prop><D:getetag/><C:calendar-data/></D:prop>"
        "<C:filter><C:comp-filter name=\"VCALENDAR\">"
        '<C:comp-filter name="VEVENT">'
        f'<C:time-range start="{w_start.strftime("%Y%m%dT%H%M%SZ")}" '
        f'end="{w_end.strftime("%Y%m%dT%H%M%SZ")}"/>'
        "</C:comp-filter></C:comp-filter></C:filter></C:calendar-query>"
    )
    with httpx.Client(timeout=15.0) as client:
        resp = client.request(
            "REPORT",
            source.url,
            content=body,
            auth=auth,
            headers={"Depth": "1", "Content-Type": "application/xml; charset=utf-8"},
        )
        resp.raise_for_status()
    root = ET.fromstring(resp.text)
    events: list[CalendarEvent] = []
    for elem in root.iter():
        if elem.tag.endswith("calendar-data") and elem.text:
            events.extend(
                parse_ics_events(
                    elem.text,
                    calendar_name=source.name,
                    provider="caldav",
                    window_start=w_start,
                    window_end=w_end,
                )
            )
    return events


def _ics_list_events(
    source: CalendarSource, w_start: dt.datetime, w_end: dt.datetime
) -> list[CalendarEvent]:
    if source.url.startswith(("http://", "https://")):
        validate_public_url(source.url)
        with httpx.Client(timeout=15.0, follow_redirects=True) as client:
            resp = client.get(source.url)
            resp.raise_for_status()
        text = resp.text
    else:
        text = Path(source.url).read_text(encoding="utf-8", errors="replace")
    return parse_ics_events(
        text,
        calendar_name=source.name,
        provider="ics",
        window_start=w_start,
        window_end=w_end,
    )


def _fetch_all_events(
    w_start: dt.datetime,
    w_end: dt.datetime,
    calendar: str = "all",
    state_dir: Path | None = None,
) -> tuple[list[CalendarEvent], list[str]]:
    events: list[CalendarEvent] = []
    warnings: list[str] = []
    for src in load_calendar_sources(state_dir):
        if not src.enabled:
            continue
        if calendar != "all" and src.name.lower() != calendar.lower():
            continue
        try:
            if src.provider == "local":
                for ev in _load_local_events(state_dir):
                    st = dt.datetime.fromisoformat(ev.start_iso)
                    en = dt.datetime.fromisoformat(ev.end_iso)
                    if en >= w_start and st <= w_end:
                        events.append(ev)
            elif src.provider == "ics":
                events.extend(_ics_list_events(src, w_start, w_end))
            elif src.provider == "google":
                events.extend(_google_list_events(src, w_start, w_end, state_dir))
            elif src.provider == "caldav":
                events.extend(_caldav_list_events(src, w_start, w_end))
        except Exception as exc:
            warnings.append(f"{src.name}: {exc}")
    events.sort(key=lambda e: e.start_iso)
    return events, warnings


# ---------------------------------------------------------------------------
# Public COLD tool functions
# ---------------------------------------------------------------------------


def list_calendar_events(
    range_desc: str = "today",
    calendar: str = "all",
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """List calendar events across local, ICS, Google, and CalDAV calendars."""
    w_start, w_end, label = _resolve_range_window(range_desc)
    events, warnings = _fetch_all_events(w_start, w_end, calendar=calendar, state_dir=state_dir)
    if not events:
        warn_s = f" (warnings: {'; '.join(warnings)})" if warnings else ""
        return ToolExecutionResult(
            tool="list_calendar_events",
            summary=f"No events scheduled for {label}.{warn_s}",
            data={"range": label, "events": [], "warnings": warnings},
        )
    parts = [
        f"{e.start_iso[11:16]}-{e.end_iso[11:16]} {e.title}"
        + (f" @ {e.location}" if e.location else "")
        + (f" [{e.calendar}]" if e.calendar != "local" else "")
        for e in events
    ]
    return ToolExecutionResult(
        tool="list_calendar_events",
        summary=f"Events for {label} ({len(events)}): " + "; ".join(parts) + ".",
        data={
            "range": label,
            "events": [e.model_dump(mode="json") for e in events],
            "warnings": warnings,
        },
    )


def create_calendar_event(
    title: str,
    start: str,
    duration_minutes: int = 60,
    location: str = "",
    calendar: str = "local",
    state_dir: Path | None = None,
    policy: ToolPolicy | None = None,
) -> ToolExecutionResult:
    """Create a calendar event (remote Google/CalDAV writes require allow_side_effects=True)."""
    pol = policy if policy is not None else ToolPolicy()
    src = next((s for s in load_calendar_sources(state_dir) if s.name == calendar), None)
    if src is None:
        return ToolExecutionResult(
            tool="create_calendar_event",
            ok=False,
            summary=f"Calendar source '{calendar}' not found.",
        )
    st = parse_event_datetime(start)
    en = st + dt.timedelta(minutes=max(5, int(duration_minutes)))

    if src.provider in {"google", "caldav"}:
        if not pol.allow_side_effects:
            raise PermissionError(
                f"Remote calendar write to '{calendar}' ({src.provider}) requires "
                "--allow-side-effects."
            )
        if src.provider == "google":
            token = _get_google_access_token(state_dir)
            cal_id = urllib.parse.quote(src.calendar_id or "primary", safe="")
            url = f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events"
            payload = {
                "summary": title,
                "location": location,
                "start": {"dateTime": st.astimezone().isoformat()},
                "end": {"dateTime": en.astimezone().isoformat()},
            }
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(url, json=payload, headers={"Authorization": f"Bearer {token}"})
                resp.raise_for_status()
                created = resp.json()
            ev_id = str(created.get("id", uuid.uuid4().hex[:8]))
        else:
            validate_public_url(src.url)
            ev_id = uuid.uuid4().hex[:12]
            ev_obj = CalendarEvent(
                id=ev_id,
                title=title,
                start_iso=st.isoformat(timespec="minutes"),
                end_iso=en.isoformat(timespec="minutes"),
                location=location,
                calendar=calendar,
                provider="caldav",
            )
            ics_doc = (
                "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//NADIA//CalDAV//EN\r\n"
                + _event_to_vevent(ev_obj)
                + "\r\nEND:VCALENDAR\r\n"
            )
            pwd = os.environ.get(src.password_env, "") if src.password_env else ""
            auth = (src.username, pwd) if src.username else None
            put_url = src.url.rstrip("/") + f"/{ev_id}.ics"
            with httpx.Client(timeout=15.0) as client:
                resp = client.put(
                    put_url, content=ics_doc, auth=auth, headers={"Content-Type": "text/calendar"}
                )
                resp.raise_for_status()
        return ToolExecutionResult(
            tool="create_calendar_event",
            summary=(
                f"Scheduled '{title}' on {calendar} ({src.provider}) for "
                f"{st.strftime('%Y-%m-%d %H:%M')}-{en.strftime('%H:%M')} (id: {ev_id})."
            ),
            data={"id": ev_id, "calendar": calendar, "provider": src.provider},
        )

    if src.provider == "ics":
        return ToolExecutionResult(
            tool="create_calendar_event",
            ok=False,
            summary=f"ICS feed '{calendar}' is read-only. Schedule on 'local' instead.",
        )

    events = _load_local_events(state_dir)
    conflicts = [
        e.title
        for e in events
        if dt.datetime.fromisoformat(e.start_iso) < en and dt.datetime.fromisoformat(e.end_iso) > st
    ]
    ev = CalendarEvent(
        id=uuid.uuid4().hex[:8],
        title=title.strip(),
        start_iso=st.isoformat(timespec="minutes"),
        end_iso=en.isoformat(timespec="minutes"),
        location=location.strip(),
        calendar="local",
        provider="local",
    )
    events.append(ev)
    _save_local_events(events, state_dir)
    warn = f" Warning: overlaps with {', '.join(conflicts)}." if conflicts else ""
    return ToolExecutionResult(
        tool="create_calendar_event",
        summary=(
            f"Scheduled '{ev.title}' on your local N.A.D.I.A. calendar on "
            f"{st.strftime('%A, %Y-%m-%d')} from {st.strftime('%H:%M')} to "
            f"{en.strftime('%H:%M')} (id: {ev.id}).{warn}"
        ),
        data={"event": ev.model_dump(mode="json"), "conflicts": conflicts},
    )


def delete_calendar_event(
    event_id: str,
    calendar: str = "local",
    state_dir: Path | None = None,
    policy: ToolPolicy | None = None,
) -> ToolExecutionResult:
    """Delete an event (remote Google/CalDAV deletes require allow_side_effects=True)."""
    pol = policy if policy is not None else ToolPolicy()
    src = next((s for s in load_calendar_sources(state_dir) if s.name == calendar), None)
    if src is None:
        return ToolExecutionResult(
            tool="delete_calendar_event", ok=False, summary=f"Calendar '{calendar}' not found."
        )
    if src.provider in {"google", "caldav"}:
        if not pol.allow_side_effects:
            raise PermissionError(
                f"Remote calendar delete on '{calendar}' ({src.provider}) requires "
                "--allow-side-effects."
            )
        if src.provider == "google":
            token = _get_google_access_token(state_dir)
            cal_id = urllib.parse.quote(src.calendar_id or "primary", safe="")
            eid = urllib.parse.quote(event_id, safe="")
            url = f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events/{eid}"
            with httpx.Client(timeout=15.0) as client:
                resp = client.delete(url, headers={"Authorization": f"Bearer {token}"})
                resp.raise_for_status()
        else:
            validate_public_url(src.url)
            pwd = os.environ.get(src.password_env, "") if src.password_env else ""
            auth = (src.username, pwd) if src.username else None
            del_url = src.url.rstrip("/") + f"/{event_id}.ics"
            with httpx.Client(timeout=15.0) as client:
                resp = client.delete(del_url, auth=auth)
                resp.raise_for_status()
        return ToolExecutionResult(
            tool="delete_calendar_event",
            summary=f"Deleted event '{event_id}' from {calendar}.",
            data={"id": event_id, "calendar": calendar},
        )

    events = _load_local_events(state_dir)
    kept = [e for e in events if e.id != event_id and e.title.lower() != event_id.lower()]
    if len(kept) == len(events):
        return ToolExecutionResult(
            tool="delete_calendar_event",
            ok=False,
            summary=f"Event '{event_id}' not found on local calendar.",
        )
    _save_local_events(kept, state_dir)
    return ToolExecutionResult(
        tool="delete_calendar_event",
        summary=f"Deleted event '{event_id}' from local calendar.",
        data={"id": event_id, "calendar": "local"},
    )


def find_free_slots(
    date_desc: str = "today",
    duration_minutes: int = 30,
    work_start_hour: int = 9,
    work_end_hour: int = 18,
    state_dir: Path | None = None,
) -> ToolExecutionResult:
    """Compute free time windows during working hours across all enabled calendars."""
    w_start, w_end, label = _resolve_range_window(date_desc)
    day = w_start.date()
    work_start = dt.datetime(day.year, day.month, day.day, work_start_hour, 0)
    work_end = dt.datetime(day.year, day.month, day.day, work_end_hour, 0)
    events, _ = _fetch_all_events(work_start, work_end, state_dir=state_dir)

    busy = sorted(
        [
            (
                max(work_start, dt.datetime.fromisoformat(e.start_iso)),
                min(work_end, dt.datetime.fromisoformat(e.end_iso)),
            )
            for e in events
        ]
    )
    need = dt.timedelta(minutes=max(10, int(duration_minutes)))
    slots: list[tuple[dt.datetime, dt.datetime]] = []
    cursor = work_start
    for bs, be in busy:
        if bs > cursor and (bs - cursor) >= need:
            slots.append((cursor, bs))
        cursor = max(cursor, be)
    if work_end > cursor and (work_end - cursor) >= need:
        slots.append((cursor, work_end))

    if not slots:
        return ToolExecutionResult(
            tool="find_free_slots",
            summary=f"No {duration_minutes}-minute free slots available on {label}.",
            data={"date": day.isoformat(), "slots": []},
        )
    slot_strs = [f"{a.strftime('%H:%M')}-{b.strftime('%H:%M')}" for a, b in slots]
    return ToolExecutionResult(
        tool="find_free_slots",
        summary=f"Free {duration_minutes}+ min slots on {label}: " + ", ".join(slot_strs) + ".",
        data={"date": day.isoformat(), "slots": slot_strs},
    )


def _google_update_event(
    source: CalendarSource,
    event_id: str,
    title: str,
    start_dt: dt.datetime,
    end_dt: dt.datetime,
    *,
    location: str = "",
    description: str = "",
    state_dir: Path | None = None,
) -> dict[str, Any]:
    token = _get_google_access_token(state_dir)
    cal_id = urllib.parse.quote(source.calendar_id or "primary", safe="")
    eid = urllib.parse.quote(event_id, safe="")
    url = f"https://www.googleapis.com/calendar/v3/calendars/{cal_id}/events/{eid}"
    payload: dict[str, Any] = {
        "summary": title,
        "start": {"dateTime": start_dt.astimezone().isoformat()},
        "end": {"dateTime": end_dt.astimezone().isoformat()},
    }
    if location:
        payload["location"] = location
    if description:
        payload["description"] = description
    with httpx.Client(timeout=15.0) as client:
        resp = client.patch(url, json=payload, headers={"Authorization": f"Bearer {token}"})
        resp.raise_for_status()
        return resp.json()


def _caldav_update_event(source: CalendarSource, ev: CalendarEvent) -> None:
    validate_public_url(source.url)
    ics_doc = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//NADIA//CalDAV//EN\r\n"
        + _event_to_vevent(ev)
        + "\r\nEND:VCALENDAR\r\n"
    )
    pwd = os.environ.get(source.password_env, "") if source.password_env else ""
    auth = (source.username, pwd) if source.username else None
    put_url = source.url.rstrip("/") + f"/{ev.id}.ics"
    with httpx.Client(timeout=15.0) as client:
        resp = client.put(
            put_url, content=ics_doc, auth=auth, headers={"Content-Type": "text/calendar"}
        )
        resp.raise_for_status()


def update_calendar_event(
    event_id: str,
    title: str = "",
    start: str = "",
    duration_minutes: int | None = None,
    location: str = "",
    calendar: str = "all",
    state_dir: Path | None = None,
    policy: ToolPolicy | None = None,
) -> ToolExecutionResult:
    """Update a local or connected writable calendar event (remote writes need permission)."""
    pol = policy if policy is not None else ToolPolicy()
    target_key = event_id.strip().lower()

    def _fuzzy_match(pool: list[CalendarEvent]) -> CalendarEvent | None:
        hit = next((e for e in pool if e.id.lower() == target_key), None)
        if hit is not None:
            return hit
        if target_key:
            hit = next((e for e in pool if target_key in e.title.lower()), None)
            if hit is not None:
                return hit
            q_words = set(re.findall(r"[a-z0-9]+", target_key))
            best_score = 0.0
            for ev in pool:
                ew = set(re.findall(r"[a-z0-9]+", ev.title.lower()))
                if not q_words or not ew:
                    continue
                score = len(q_words & ew) / len(q_words | ew)
                if score > best_score:
                    best_score = score
                    hit = ev
            if best_score < 0.3:
                return None
        return hit

    def _compute_updated(ev: CalendarEvent) -> tuple[str, dt.datetime, dt.datetime, str]:
        old_start = dt.datetime.fromisoformat(ev.start_iso)
        old_end = dt.datetime.fromisoformat(ev.end_iso)
        orig_dur = max(dt.timedelta(minutes=5), old_end - old_start)
        new_title = title.strip() or ev.title
        new_loc = location.strip() if location.strip() else ev.location
        if start.strip():
            new_start = parse_event_datetime(start)
            dur = (
                dt.timedelta(minutes=max(5, int(duration_minutes)))
                if duration_minutes is not None
                else orig_dur
            )
            new_end = new_start + dur
        elif duration_minutes is not None:
            new_start = old_start
            new_end = old_start + dt.timedelta(minutes=max(5, int(duration_minutes)))
        else:
            new_start, new_end = old_start, old_end
        return new_title, new_start, new_end, new_loc

    # 1. Try local calendar first when calendar is "local" or "all"
    if calendar.lower() in {"local", "all"}:
        events = _load_local_events(state_dir)
        target = _fuzzy_match(events)
        if target is not None:
            new_title, new_start, new_end, new_loc = _compute_updated(target)
            target.title = new_title
            target.start_iso = new_start.isoformat(timespec="minutes")
            target.end_iso = new_end.isoformat(timespec="minutes")
            target.location = new_loc
            _save_local_events(events, state_dir)
            return ToolExecutionResult(
                tool="update_calendar_event",
                summary=(
                    f"Updated '{target.title}' on your local calendar to "
                    f"{new_start.strftime('%A, %Y-%m-%d')} from {new_start.strftime('%H:%M')} to "
                    f"{new_end.strftime('%H:%M')} (id: {target.id})."
                ),
                data={"event": target.model_dump(mode="json")},
            )

    # 2. Search connected external calendars
    if calendar.lower() != "local":
        w_start, w_end, _ = _resolve_range_window("all")
        ext_events, _ = _fetch_all_events(
            w_start, w_end, calendar=calendar, state_dir=state_dir
        )
        remote_pool = [e for e in ext_events if e.provider != "local"]
        remote_target = _fuzzy_match(remote_pool)
        if remote_target is not None:
            if remote_target.provider == "ics":
                return ToolExecutionResult(
                    tool="update_calendar_event",
                    ok=False,
                    summary=(
                        f"'{remote_target.title}' is on read-only ICS feed "
                        f"'{remote_target.calendar}'. Connect Google Calendar OAuth or CalDAV in "
                        "Settings → Integrations and enable 'Allow Connected Calendar Writes' to "
                        "edit it directly."
                    ),
                )
            if not pol.allow_side_effects:
                raise PermissionError(
                    f"Editing '{remote_target.title}' on '{remote_target.calendar}' "
                    f"({remote_target.provider}) requires write permission. Enable "
                    "'Allow Connected Calendar Writes' in Settings → Integrations."
                )
            src = next(
                (s for s in load_calendar_sources(state_dir) if s.name == remote_target.calendar),
                None,
            )
            if src is None:
                return ToolExecutionResult(
                    tool="update_calendar_event",
                    ok=False,
                    summary=f"Calendar source '{remote_target.calendar}' not found.",
                )
            new_title, new_start, new_end, new_loc = _compute_updated(remote_target)
            if src.provider == "google":
                _google_update_event(
                    src,
                    remote_target.id,
                    new_title,
                    new_start,
                    new_end,
                    location=new_loc,
                    description=remote_target.description,
                    state_dir=state_dir,
                )
            else:
                updated_ev = CalendarEvent(
                    id=remote_target.id,
                    title=new_title,
                    start_iso=new_start.isoformat(timespec="minutes"),
                    end_iso=new_end.isoformat(timespec="minutes"),
                    location=new_loc,
                    description=remote_target.description,
                    calendar=src.name,
                    provider="caldav",
                )
                _caldav_update_event(src, updated_ev)
            return ToolExecutionResult(
                tool="update_calendar_event",
                summary=(
                    f"Updated '{new_title}' on '{src.name}' ({src.provider}) to "
                    f"{new_start.strftime('%A, %Y-%m-%d')} from {new_start.strftime('%H:%M')} to "
                    f"{new_end.strftime('%H:%M')} (id: {remote_target.id})."
                ),
                data={"id": remote_target.id, "calendar": src.name, "provider": src.provider},
            )

    return ToolExecutionResult(
        tool="update_calendar_event",
        ok=False,
        summary=f"Event '{event_id}' not found on local or connected calendars.",
    )


def _title_tokens(title: str) -> set[str]:
    stop = {"with", "the", "a", "an", "to", "at", "for", "on", "my", "her", "his", "meet"}
    return {w for w in re.findall(r"[a-z0-9]+", title.lower()) if w not in stop}


def _find_overlap_group(events: list[CalendarEvent]) -> list[CalendarEvent]:
    """Return the first overlapping or duplicate-title group of 2+ events."""
    ordered = sorted(events, key=lambda e: e.start_iso)
    if len(ordered) < 2:
        return []
    # 1. Time-overlapping group
    group: list[CalendarEvent] = [ordered[0]]
    group_end = dt.datetime.fromisoformat(ordered[0].end_iso)
    for ev in ordered[1:]:
        ev_start = dt.datetime.fromisoformat(ev.start_iso)
        ev_end = dt.datetime.fromisoformat(ev.end_iso)
        if ev_start < group_end or ev.start_iso == group[0].start_iso:
            group.append(ev)
            if ev_end > group_end:
                group_end = ev_end
        elif len(group) >= 2:
            return group
        else:
            group = [ev]
            group_end = ev_end
    if len(group) >= 2:
        return group
    # 2. Exact duplicate or same-day highly similar titles
    for i in range(len(ordered)):
        a = ordered[i]
        ta = _title_tokens(a.title)
        a_day = a.start_iso[:10]
        dup_group = [a]
        for j in range(i + 1, len(ordered)):
            b = ordered[j]
            tb = _title_tokens(b.title)
            if a.title.strip().lower() == b.title.strip().lower():
                dup_group.append(b)
            elif a_day == b.start_iso[:10] and ta and tb:
                overlap = len(ta & tb) / len(ta | tb)
                if overlap >= 0.6:
                    dup_group.append(b)
        if len(dup_group) >= 2:
            return dup_group
    return []


def _choose_merged_title(
    events: list[CalendarEvent], explicit_title: str = ""
) -> tuple[str, list[str]]:
    """Pick the most descriptive title when merging overlapping events."""
    if explicit_title.strip():
        target_low = explicit_title.strip().lower()
        other_titles = [e.title for e in events if e.title.lower() != target_low]
        return explicit_title.strip(), other_titles
    unique_titles: list[str] = []
    seen_low: set[str] = set()
    for ev in events:
        t = ev.title.strip()
        if t and t.lower() not in seen_low:
            unique_titles.append(t)
            seen_low.add(t.lower())
    if not unique_titles:
        return "Merged Event", []
    if len(unique_titles) == 1:
        return unique_titles[0], []

    stop_words = {"with", "the", "a", "an", "to", "at", "for", "on", "my", "her", "his", "meet"}
    longest = max(unique_titles, key=len)
    longest_words = {
        w for w in re.findall(r"[a-z0-9]+", longest.lower()) if w not in stop_words
    }
    absorbed = True
    for t in unique_titles:
        if t == longest:
            continue
        words = {w for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in stop_words}
        if not words or not words.issubset(longest_words):
            absorbed = False
            break
    if absorbed:
        return longest, [t for t in unique_titles if t != longest]
    return " / ".join(unique_titles), unique_titles


def _find_all_duplicate_groups(events: list[CalendarEvent]) -> list[list[CalendarEvent]]:
    """Find every overlapping or duplicate-title group inside an event list."""
    remaining = sorted(events, key=lambda e: e.start_iso)
    groups: list[list[CalendarEvent]] = []
    while True:
        grp = _find_overlap_group(remaining)
        if not grp:
            break
        groups.append(grp)
        g_ids = {e.id for e in grp}
        remaining = [e for e in remaining if e.id not in g_ids]
    return groups


def merge_calendar_events(
    date_desc: str = "all",
    title: str = "",
    state_dir: Path | None = None,
    policy: ToolPolicy | None = None,
) -> ToolExecutionResult:
    """Merge local & writable remote overlaps/duplicates (remote writes require permission)."""
    pol = policy if policy is not None else ToolPolicy()
    low_desc = (date_desc or "all").strip().lower()
    has_specific_date = bool(
        any(k in low_desc for k in ("today", "tomorrow", *_WEEKDAYS.keys()))
        or re.search(r"\d{4}-\d{2}-\d{2}", low_desc)
        or re.search(
            r"\b(" + "|".join(sorted(_MONTHS.keys(), key=len, reverse=True)) + r")\b",
            low_desc,
        )
    )
    if has_specific_date:
        w_start, w_end, range_label = _resolve_range_window(date_desc)
    else:
        w_start, w_end, range_label = _resolve_range_window("all")

    # Fetch ALL enabled calendars (local + ICS + Google + CalDAV)
    all_fetched, warnings = _fetch_all_events(w_start, w_end, calendar="all", state_dir=state_dir)
    external_events = [e for e in all_fetched if e.provider != "local"]
    all_local = _load_local_events(state_dir)

    # 1. Auto-merge overlapping/duplicate groups on the writable local calendar
    merged_events: list[CalendarEvent] = []
    total_merged_from = 0
    while True:
        group: list[CalendarEvent] = []
        if has_specific_date:
            scoped = [
                e
                for e in all_local
                if dt.datetime.fromisoformat(e.end_iso) >= w_start
                and dt.datetime.fromisoformat(e.start_iso) <= w_end
            ]
            group = _find_overlap_group(scoped)
        else:
            now_min = dt.datetime.combine(dt.date.today(), dt.time.min)
            upcoming = [e for e in all_local if dt.datetime.fromisoformat(e.end_iso) >= now_min]
            group = _find_overlap_group(upcoming) or _find_overlap_group(all_local)
        if not group:
            break

        merged_ids = {e.id for e in group}
        start_dt = min(dt.datetime.fromisoformat(e.start_iso) for e in group)
        end_dt = max(dt.datetime.fromisoformat(e.end_iso) for e in group)
        merged_title, other_titles = _choose_merged_title(group, explicit_title=title)

        locations: list[str] = []
        for e in group:
            loc = e.location.strip()
            if loc and loc not in locations:
                locations.append(loc)
        descs: list[str] = []
        for e in group:
            d = e.description.strip()
            if d and d not in descs:
                descs.append(d)
        if other_titles:
            descs.append("Merged from: " + ", ".join(other_titles))

        merged_ev = CalendarEvent(
            id=uuid.uuid4().hex[:8],
            title=merged_title,
            start_iso=start_dt.isoformat(timespec="minutes"),
            end_iso=end_dt.isoformat(timespec="minutes"),
            location=", ".join(locations),
            description=" | ".join(descs),
            calendar="local",
            provider="local",
        )
        all_local = [e for e in all_local if e.id not in merged_ids]
        all_local.append(merged_ev)
        all_local.sort(key=lambda e: e.start_iso)
        merged_events.append(merged_ev)
        total_merged_from += len(group)
        if title.strip():
            break

    if merged_events:
        _save_local_events(all_local, state_dir)

    # 2. Scan external calendars (ICS / Google / CalDAV) & merge writable ones when permitted
    ext_groups = _find_all_duplicate_groups(external_events)
    ext_merged_report: list[str] = []
    ext_needs_perm: list[str] = []
    ext_readonly_report: list[str] = []
    sources_by_name = {s.name: s for s in load_calendar_sources(state_dir)}
    total_remote_merged = 0
    for grp in ext_groups:
        g0 = grp[0]
        label_txt = (
            f"{len(grp)} duplicate/overlapping events on '{g0.calendar}' ({g0.provider}): "
            f"{g0.start_iso[:16].replace('T', ' ')}-{g0.end_iso[11:16]} '{g0.title}'"
        )
        if g0.provider == "ics":
            ext_readonly_report.append(label_txt)
            continue
        if not pol.allow_side_effects:
            ext_needs_perm.append(label_txt)
            continue
        src = sources_by_name.get(g0.calendar)
        if src is None:
            ext_needs_perm.append(label_txt)
            continue
        # Perform real remote merge: update primary event, delete extra copies
        ordered_grp = sorted(grp, key=lambda e: e.start_iso)
        primary = ordered_grp[0]
        extras = ordered_grp[1:]
        m_title, other_titles = _choose_merged_title(ordered_grp, explicit_title=title)
        m_start = min(dt.datetime.fromisoformat(e.start_iso) for e in ordered_grp)
        m_end = max(dt.datetime.fromisoformat(e.end_iso) for e in ordered_grp)
        m_loc = ", ".join(
            dict.fromkeys(e.location.strip() for e in ordered_grp if e.location.strip())
        )
        m_desc_parts = [e.description.strip() for e in ordered_grp if e.description.strip()]
        if other_titles:
            m_desc_parts.append("Merged from: " + ", ".join(other_titles))
        m_desc = " | ".join(dict.fromkeys(m_desc_parts))
        if src.provider == "google":
            _google_update_event(
                src,
                primary.id,
                m_title,
                m_start,
                m_end,
                location=m_loc,
                description=m_desc,
                state_dir=state_dir,
            )
        else:
            _caldav_update_event(
                src,
                CalendarEvent(
                    id=primary.id,
                    title=m_title,
                    start_iso=m_start.isoformat(timespec="minutes"),
                    end_iso=m_end.isoformat(timespec="minutes"),
                    location=m_loc,
                    description=m_desc,
                    calendar=src.name,
                    provider="caldav",
                ),
            )
        for ex in extras:
            delete_calendar_event(ex.id, calendar=src.name, state_dir=state_dir, policy=pol)
        total_remote_merged += len(ordered_grp)
        ext_merged_report.append(
            f"Merged {len(ordered_grp)} events on '{src.name}' ({src.provider}) into "
            f"'{m_title}' ({m_start.strftime('%Y-%m-%d %H:%M')}-{m_end.strftime('%H:%M')})"
        )

    parts: list[str] = []
    if merged_events:
        last_ev = merged_events[-1]
        st_dt = dt.datetime.fromisoformat(last_ev.start_iso)
        en_dt = dt.datetime.fromisoformat(last_ev.end_iso)
        parts.append(
            f"Merged {total_merged_from} local event(s) into '{last_ev.title}' on "
            f"{st_dt.strftime('%A, %Y-%m-%d')} from {st_dt.strftime('%H:%M')} to "
            f"{en_dt.strftime('%H:%M')} (id: {last_ev.id})."
        )
    if ext_merged_report:
        parts.append("; ".join(ext_merged_report) + ".")
    if ext_needs_perm:
        parts.append(
            "Found duplicates on writable connected calendar(s): "
            + "; ".join(ext_needs_perm)
            + ". Enable 'Allow Connected Calendar Writes' in Settings → Integrations "
            "(or pass --allow-side-effects) so I can merge them directly."
        )
    if ext_readonly_report:
        parts.append(
            "Found duplicates on read-only ICS feed(s): "
            + "; ".join(ext_readonly_report)
            + ". ICS subscriptions are read-only by protocol — connect Google Calendar OAuth "
            "or CalDAV in Settings → Integrations and enable 'Allow Connected Calendar Writes' "
            "so I can modify them directly (or remove the extra copy at https://calendar.google.com)."
        )
    if parts:
        return ToolExecutionResult(
            tool="merge_calendar_events",
            ok=bool(merged_events or ext_merged_report or ext_groups),
            summary=" ".join(parts),
            data={
                "merged_count": total_merged_from + total_remote_merged,
                "remote_merged_count": total_remote_merged,
                "external_duplicate_groups": [
                    [e.model_dump(mode="json") for e in g] for g in ext_groups
                ],
                "warnings": warnings,
            },
        )

    if not all_fetched:
        return ToolExecutionResult(
            tool="merge_calendar_events",
            ok=False,
            summary=f"No events found in {range_label} to check for duplicates.",
            data={"merged_count": 0},
        )
    cur_list = "; ".join(
        f"{e.start_iso[:16].replace('T', ' ')}-{e.end_iso[11:16]} '{e.title}' [{e.calendar}]"
        for e in all_fetched[:6]
    )
    return ToolExecutionResult(
        tool="merge_calendar_events",
        ok=False,
        summary=(
            f"No duplicate or overlapping events found across {range_label}. "
            f"Checked {len(all_fetched)} event(s): {cur_list}."
        ),
        data={"merged_count": 0, "checked_count": len(all_fetched)},
    )
