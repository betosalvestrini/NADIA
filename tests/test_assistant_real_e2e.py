"""Real end-to-end tests for Phase 4.6 assistant skills, calendar connectors & state isolation."""

from __future__ import annotations

import datetime as dt
import time
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from nadia.server.app import create_app
from nadia.tools.assistant_tools import route_assistant_tool
from nadia.tools.calendar_tools import (
    CalendarSource,
    create_calendar_event,
    delete_calendar_event,
    export_ics_file,
    find_free_slots,
    import_ics_file,
    list_calendar_events,
    parse_ics_events,
    save_calendar_source,
)
from nadia.tools.daily_skills import (
    convert_timezone,
    manage_checklist,
    morning_briefing,
    search_personal_memory,
    split_bill,
)
from nadia.tools.guardrails import ToolPolicy, execute_guarded_tool, read_audit_log
from nadia.tools.web_tools import _geocode_city, clear_web_tool_caches


def test_local_calendar_crud_conflicts_free_slots_and_ics_roundtrip(tmp_path: Path) -> None:
    cal_dir = tmp_path / "cal"
    tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()

    r1 = create_calendar_event(
        "Team Sync", f"{tomorrow} 10:00", duration_minutes=60, location="Zoom", state_dir=cal_dir
    )
    assert r1.ok is True and "Team Sync" in r1.summary

    # Overlapping conflict warning
    r2 = create_calendar_event(
        "1:1 Check-in", f"{tomorrow} 10:30", duration_minutes=30, state_dir=cal_dir
    )
    assert r2.ok is True and "overlaps" in r2.summary.lower()
    assert "Team Sync" in r2.data["conflicts"]

    # Listing & free-slot calculation
    lst = list_calendar_events("tomorrow", state_dir=cal_dir)
    assert lst.ok is True and len(lst.data["events"]) == 2
    free = find_free_slots("tomorrow", duration_minutes=60, state_dir=cal_dir)
    assert "09:00-10:00" in free.data["slots"]
    assert "11:00-18:00" in free.data["slots"]

    # Export -> import into clean directory (RFC 5545 roundtrip)
    ics_path = tmp_path / "backup.ics"
    export_ics_file(ics_path, state_dir=cal_dir)
    assert "BEGIN:VEVENT" in ics_path.read_text(encoding="utf-8")

    cal_dir2 = tmp_path / "cal_copy"
    imported = import_ics_file(ics_path, state_dir=cal_dir2)
    assert imported == 2
    lst2 = list_calendar_events("tomorrow", state_dir=cal_dir2)
    assert len(lst2.data["events"]) == 2

    # Delete local event
    d_res = delete_calendar_event(r1.data["event"]["id"], state_dir=cal_dir)
    assert d_res.ok is True
    assert len(list_calendar_events("tomorrow", state_dir=cal_dir).data["events"]) == 1


def test_ics_feed_rrule_and_ssrf_block(tmp_path: Path) -> None:
    cal_dir = tmp_path / "ics_cal"
    today_s = dt.date.today().strftime("%Y%m%d")
    sample_ics = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
        "BEGIN:VEVENT\r\nUID:standup-1\r\n"
        f"DTSTART:{today_s}T093000\r\nDTEND:{today_s}T094500\r\n"
        "RRULE:FREQ=DAILY\r\nSUMMARY:Daily Standup\r\n"
        "END:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    parsed = parse_ics_events(
        sample_ics,
        window_start=dt.datetime.combine(dt.date.today(), dt.time.min),
        window_end=dt.datetime.combine(dt.date.today() + dt.timedelta(days=2), dt.time.max),
    )
    assert len(parsed) == 3

    # Remote ICS subscription (SSRF blocked on localhost)
    save_calendar_source(
        CalendarSource(name="evil", provider="ics", url="http://127.0.0.1:8080/private.ics"),
        state_dir=cal_dir,
    )
    res_evil = list_calendar_events("today", calendar="evil", state_dir=cal_dir)
    assert res_evil.data["events"] == []
    assert any("evil" in w for w in res_evil.data["warnings"])

    # Valid public ICS URL via mocked httpx.Client
    save_calendar_source(
        CalendarSource(name="team", provider="ics", url="https://example.com/team.ics"),
        state_dir=cal_dir,
    )

    class _FakeResp:
        text = sample_ics
        def raise_for_status(self) -> None:
            return None

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass
        def __enter__(self) -> _FakeClient:
            return self
        def __exit__(self, *args: object) -> None:
            return None
        def get(self, url: str) -> _FakeResp:
            return _FakeResp()

    import socket

    fake_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
    with patch.object(socket, "getaddrinfo", return_value=fake_dns), patch.object(
        httpx, "Client", _FakeClient
    ):
        res_ok = list_calendar_events("today", calendar="team", state_dir=cal_dir)
    assert len(res_ok.data["events"]) == 1
    assert res_ok.data["events"][0]["title"] == "Daily Standup"


def test_google_and_caldav_connectors_and_remote_write_guardrails(tmp_path: Path) -> None:
    cal_dir = tmp_path / "remote_cal"
    save_calendar_source(
        CalendarSource(name="google", provider="google", calendar_id="primary"),
        state_dir=cal_dir,
    )
    save_calendar_source(
        CalendarSource(
            name="icloud", provider="caldav", url="https://caldav.example.com/user/cal/"
        ),
        state_dir=cal_dir,
    )

    # Remote writes MUST be blocked when allow_side_effects=False
    with pytest.raises(PermissionError):
        create_calendar_event(
            "Launch", "tomorrow 14:00", calendar="google", state_dir=cal_dir, policy=ToolPolicy()
        )
    with pytest.raises(PermissionError):
        delete_calendar_event(
            "ev-1", calendar="icloud", state_dir=cal_dir, policy=ToolPolicy()
        )

    # Seed an expired OAuth token and verify auto-refresh + list + create + delete
    tok_path = cal_dir / "calendar_tokens.json"
    import json
    tok_path.write_text(
        json.dumps({
            "access_token": "old-tok",
            "refresh_token": "ref-tok",
            "client_id": "cid",
            "client_secret": "csec",
            "expires_at": time.time() - 60,
        }),
        encoding="utf-8",
    )
    calls: list[tuple[str, str]] = []

    class _Resp:
        def __init__(self, data: object = None, text: str = "") -> None:
            self._data = data
            self.text = text
        def raise_for_status(self) -> None:
            return None
        def json(self) -> object:
            return self._data

    class _FakeHttp:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass
        def __enter__(self) -> _FakeHttp:
            return self
        def __exit__(self, *args: object) -> None:
            return None
        def post(self, url: str, **kwargs: object) -> _Resp:
            calls.append(("POST", url))
            if "oauth2.googleapis.com" in url:
                return _Resp({"access_token": "fresh-tok", "expires_in": 3600})
            return _Resp({"id": "g-ev-123"})
        def get(self, url: str, **kwargs: object) -> _Resp:
            calls.append(("GET", url))
            return _Resp({
                "items": [{
                    "id": "g-1",
                    "summary": "Board Review",
                    "start": {"dateTime": f"{dt.date.today().isoformat()}T15:00:00Z"},
                    "end": {"dateTime": f"{dt.date.today().isoformat()}T16:00:00Z"},
                }]
            })
        def delete(self, url: str, **kwargs: object) -> _Resp:
            calls.append(("DELETE", url))
            return _Resp({})
        def request(self, method: str, url: str, **kwargs: object) -> _Resp:
            calls.append((method, url))
            today_s = dt.date.today().strftime("%Y%m%d")
            xml = (
                '<D:multistatus xmlns:D="DAV:" xmlns:C="urn:ietf:params:xml:ns:caldav">'
                "<D:response><D:propstat><D:prop><C:calendar-data>"
                f"BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:cd-1\nDTSTART:{today_s}T110000\n"
                f"DTEND:{today_s}T120000\nSUMMARY:Dentist\nEND:VEVENT\nEND:VCALENDAR"
                "</C:calendar-data></D:prop></D:propstat></D:response></D:multistatus>"
            )
            return _Resp(text=xml)
        def put(self, url: str, **kwargs: object) -> _Resp:
            calls.append(("PUT", url))
            return _Resp({})

    import socket

    fake_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
    with patch.object(socket, "getaddrinfo", return_value=fake_dns), patch.object(
        httpx, "Client", _FakeHttp
    ):
        g_list = list_calendar_events("today", calendar="google", state_dir=cal_dir)
        assert g_list.data["events"][0]["title"] == "Board Review"
        g_add = create_calendar_event(
            "Launch",
            "tomorrow 14:00",
            calendar="google",
            state_dir=cal_dir,
            policy=ToolPolicy(allow_side_effects=True),
        )
        assert g_add.ok is True and g_add.data["id"] == "g-ev-123"
        g_del = delete_calendar_event(
            "g-ev-123",
            calendar="google",
            state_dir=cal_dir,
            policy=ToolPolicy(allow_side_effects=True),
        )
        assert g_del.ok is True
        c_list = list_calendar_events("today", calendar="icloud", state_dir=cal_dir)
        assert c_list.data["events"][0]["title"] == "Dentist"
        c_add = create_calendar_event(
            "Flight",
            "tomorrow 08:00",
            calendar="icloud",
            state_dir=cal_dir,
            policy=ToolPolicy(allow_side_effects=True),
        )
        assert c_add.ok is True
    assert any(m == "POST" and "oauth2.googleapis.com" in u for m, u in calls)
    assert any(m == "REPORT" for m, _ in calls)
    assert any(m == "PUT" for m, _ in calls)


def test_daily_skills_and_deterministic_routing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    state_p = tmp_path / "assistant_state.json"

    # Checklists: multi-item add -> list -> check -> clear_done
    r_add = manage_checklist("add", "shopping", "oat milk and espresso beans", state_path=state_p)
    assert r_add.ok is True and r_add.data["count"] == 2
    r_chk = manage_checklist("check", "shopping", "oat milk", state_path=state_p)
    assert r_chk.ok is True
    r_clr = manage_checklist("clear_done", "shopping", state_path=state_p)
    assert r_clr.data["cleared"] == 1
    assert "espresso beans" in manage_checklist("list", "shopping", state_path=state_p).summary

    # Offline timezone conversion
    tz = convert_timezone("3:00 PM", "New York", "Madrid")
    assert tz.ok is True and tz.data["target_24h"] == "21:00"

    # Bill split
    bill = split_bill(120.0, 4, tip_percent=15.0, currency="$")
    assert bill.ok is True and bill.data["per_person"] == 34.50

    # Personal cross-store memory search
    create_calendar_event("Team Sync", "tomorrow 10:00", state_dir=tmp_path)
    mem = search_personal_memory("Team Sync", state_path=state_p, state_dir=tmp_path)
    assert mem.ok is True and "Team Sync" in mem.summary

    # Morning briefing (no network when no location supplied)
    br = morning_briefing(state_path=state_p, state_dir=tmp_path)
    assert br.ok is True and "Checklists:" in br.summary

    # Deterministic router & side-effect block
    pol = ToolPolicy(allow_side_effects=False, audit_log_path=tmp_path / "audit.jsonl")
    r_open = route_assistant_tool("Open the URL https://example.com in my browser", policy=pol)
    assert r_open is not None and r_open.ok is False and "[BLOCKED]" in r_open.summary
    assert any(e["tool"] == "open_url" and not e["allowed"] for e in read_audit_log(policy=pol))

    # Gateway /nadia/tools exposes 4 HOT + 27 COLD = 31 tools and unloads cold cleanly
    app = create_app(upstream_url="http://127.0.0.1:18081", tool_policy=pol)
    client = TestClient(app)
    info = client.get("/nadia/tools").json()
    assert info["hot_count"] == 4
    assert info["cold_count"] >= 26
    execute_guarded_tool("split_bill", {"total": 50, "people": 2}, policy=pol)
    unloaded = client.post("/nadia/tools/unload").json()
    assert "split_bill" in unloaded["unloaded"]


def test_geocode_ttl_cache_avoids_duplicate_http_calls() -> None:
    clear_web_tool_caches()
    calls = 0

    class _FakeResp:
        status_code = 200
        def json(self) -> dict[str, object]:
            return {"results": [{"name": "Madrid", "latitude": 40.4, "longitude": -3.7}]}

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass
        def __enter__(self) -> _FakeClient:
            return self
        def __exit__(self, *args: object) -> None:
            return None
        def get(self, *args: object, **kwargs: object) -> _FakeResp:
            nonlocal calls
            calls += 1
            return _FakeResp()

    with patch.object(httpx, "Client", _FakeClient):
        a = _geocode_city("Madrid")
        b = _geocode_city("madrid")
    assert a == b and calls == 1
    clear_web_tool_caches()


def test_integration_setup_and_honest_unconnected_google_calendar(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nadia.tools.assistant_prompt import should_auto_web_search

    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))

    # Connector Q&A routes to integration_setup_guide and suppresses bogus web search
    for q in (
        "do you have a google calendar connector?",
        "Okay, can you set up the connector for the Google Calendar?",
    ):
        assert should_auto_web_search(q) is False
        res = route_assistant_tool(q)
        assert res is not None and res.tool == "integration_setup_guide"
        assert "https://calendar.google.com/calendar/u/0/r/settings" in res.summary

    # Unconnected Google Calendar add must NOT silently pretend it succeeded
    r_unconn = route_assistant_tool(
        "Uh Nadia, can you add an event to my Google Calendar tomorrow at 12 pm to meet my sister"
    )
    assert r_unconn is not None
    assert r_unconn.tool == "create_calendar_event"
    assert r_unconn.ok is False
    assert "isn't connected" in r_unconn.summary.lower()

    # Recall queries must not trigger bogus DuckDuckGo web search
    assert should_auto_web_search("Can you recall the last conversation we had?") is False
    assert (
        should_auto_web_search("How did you do it if I haven't given you my credentials?") is False
    )

    # Combined connect + add prompt must route to step-by-step guide with direct Google link!
    r_combo = route_assistant_tool("Can you connect to my google calendar and add an event?")
    assert r_combo is not None and r_combo.tool == "integration_setup_guide"
    assert "https://calendar.google.com/calendar/u/0/r/settings" in r_combo.summary
    assert "Customize" not in r_combo.summary

    # Pasting a public .ics URL right into chat connects automatically!
    import socket

    fake_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("142.250.185.46", 443))]
    with patch.object(socket, "getaddrinfo", return_value=fake_dns):
        r_ics = route_assistant_tool(
            "https://calendar.google.com/calendar/ical/demo/basic.ics"
        )
    assert r_ics is not None and r_ics.tool == "connect_calendar_from_chat"
    assert r_ics.ok is True
    assert "google-ics" in r_ics.summary


def test_screenshot_regressions_connect_merge_tasks_and_basic_tools(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nadia.tools.assistant_prompt import should_auto_web_search
    from nadia.tools.calendar_tools import update_calendar_event
    from nadia.tools.personal_tools import set_timer

    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    state_p = tmp_path / "assistant_state.json"
    pol = ToolPolicy(audit_log_path=tmp_path / "audit.jsonl")

    # Screenshot 1: "Can you help connect you to my google calendar?"
    q_conn = "Can you help connect you to my google calendar?"
    assert should_auto_web_search(q_conn) is False
    r_conn = route_assistant_tool(q_conn, state_path=state_p, policy=pol)
    assert r_conn is not None and r_conn.tool == "integration_setup_guide"
    assert "https://calendar.google.com/calendar/u/0/r/settings" in r_conn.summary

    # Screenshot 2: conflicting events + "merge it into one" / "merge the events into one"
    tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    create_calendar_event(
        "Meet with sister", f"{tomorrow} 12:00", duration_minutes=60, state_dir=tmp_path
    )
    create_calendar_event(
        "Lunch with sister at her house",
        f"{tomorrow} 12:00",
        duration_minutes=60,
        state_dir=tmp_path,
    )
    assert should_auto_web_search("merge it into one") is False
    assert should_auto_web_search("merge the events into one") is False
    ctx_msgs = [
        {"role": "user", "content": "add an event to my calendar for tomorrow at 12pm"},
        {
            "role": "assistant",
            "content": "I see that you have a conflict on tomorrow from 12:00 to 13:00.",
        },
        {"role": "user", "content": "merge it into one"},
    ]
    r_merge = route_assistant_tool("merge it into one", messages=ctx_msgs, policy=pol)
    assert r_merge is not None and r_merge.tool == "merge_calendar_events"
    assert r_merge.ok is True
    remaining = list_calendar_events("tomorrow", state_dir=tmp_path).data["events"]
    assert len(remaining) == 1
    assert remaining[0]["title"] == "Lunch with sister at her house"
    assert "Meet with sister" in remaining[0]["description"]

    # update_calendar_event reschedules cleanly
    r_upd = update_calendar_event(
        remaining[0]["id"], start=f"{tomorrow} 14:00", state_dir=tmp_path
    )
    assert r_upd.ok is True and "14:00" in r_upd.summary

    # Screenshot 3: "Can create a task to order food for my dog?"
    q_task = "Can create a task to order food for my dog?"
    assert should_auto_web_search(q_task) is False
    r_task = route_assistant_tool(q_task, state_path=state_p, policy=pol)
    assert r_task is not None and r_task.tool == "manage_checklist"
    assert "order food for my dog" in r_task.summary.lower()
    r_list = route_assistant_tool("show my tasks", state_path=state_p, policy=pol)
    assert r_list is not None and "order food for my dog" in r_list.summary.lower()
    r_done = route_assistant_tool("complete task #1", state_path=state_p, policy=pol)
    assert r_done is not None and r_done.ok is True

    # Cancel timer & random_pick (coin / dice / choose)
    set_timer(120, label="tea", state_path=state_p)
    r_ct = route_assistant_tool("cancel timer #1", state_path=state_p, policy=pol)
    assert r_ct is not None and r_ct.tool == "cancel_timer" and r_ct.ok is True
    r_coin = route_assistant_tool("flip a coin", state_path=state_p, policy=pol)
    assert r_coin is not None and r_coin.data["result"] in {"Heads", "Tails"}
    r_dice = route_assistant_tool("roll a d20", state_path=state_p, policy=pol)
    assert r_dice is not None and 1 <= int(r_dice.data["result"]) <= 20
    r_pick = route_assistant_tool("pick between pizza or sushi", state_path=state_p, policy=pol)
    assert r_pick is not None and r_pick.data["result"] in {"pizza", "sushi"}


def test_recipes_smart_edits_duplicate_merge_and_delete_confirmation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nadia.tools.assistant_prompt import should_auto_web_search
    from nadia.tools.daily_skills import save_recipe
    from nadia.tools.personal_tools import add_note, add_reminder, list_notes

    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    state_p = tmp_path / "assistant_state.json"
    pol = ToolPolicy(audit_log_path=tmp_path / "audit.jsonl")

    # 1. Recipe save rejects short teaser & stores complete ingredients + instructions
    assert should_auto_web_search("can you add an english muffin recipe to my notes?") is False
    bad = save_recipe("English Muffins", "flour", "bake it", state_path=state_p)
    assert bad.ok is False
    good = save_recipe(
        "English Muffins",
        "2 cups bread flour, 1 tsp yeast, 1 cup warm milk, 1 tbsp sugar, 1 tsp salt",
        "1. Mix dough. 2. Rise 1 hour. 3. Shape rounds. 4. Griddle 6 min per side.",
        prep_time="1h 30m",
        state_path=state_p,
    )
    assert good.ok is True
    assert "Ingredients:" in list_notes(state_path=state_p).summary
    assert "Instructions:" in list_notes(state_path=state_p).summary

    # 2. Duplicate same-title events merge cleanly; when none exist, lists actual events
    tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    create_calendar_event("Dentist", f"{tomorrow} 10:00", duration_minutes=30, state_dir=tmp_path)
    create_calendar_event("Dentist", f"{tomorrow} 15:00", duration_minutes=30, state_dir=tmp_path)
    assert should_auto_web_search("can you merge my duplicated events") is False
    r_dup = route_assistant_tool("can you merge my duplicated events", policy=pol)
    assert r_dup is not None and r_dup.tool == "merge_calendar_events" and r_dup.ok is True
    assert len(list_calendar_events("tomorrow", state_dir=tmp_path).data["events"]) == 1
    r_none = route_assistant_tool("can you merge my duplicated events", policy=pol)
    assert r_none is not None and r_none.ok is False and "Dentist" in r_none.summary

    # 3. Non-destructive edits work immediately without confirmation
    add_note("Buy milk", state_path=state_p)
    add_reminder("Call Bob", when="tomorrow", state_path=state_p)
    manage_checklist("add", "todo", "Clean desk", state_path=state_p)
    r_en = route_assistant_tool("edit note #2 to Buy oat milk", state_path=state_p, policy=pol)
    assert r_en is not None and r_en.tool == "update_note" and r_en.ok is True
    r_et = route_assistant_tool(
        "edit task #1 to Clean desk and vacuum", state_path=state_p, policy=pol
    )
    assert r_et is not None and r_et.tool == "manage_checklist" and r_et.ok is True
    r_er = route_assistant_tool(
        "update reminder #1 to Call Bob at 5pm", state_path=state_p, policy=pol
    )
    assert r_er is not None and r_er.tool == "update_reminder" and r_er.ok is True

    # 4. Bulk delete requires confirmation first; confirming deletes cleanly
    q_del = "Can you delete all my notes and todos?"
    assert should_auto_web_search(q_del) is False
    r_ask = route_assistant_tool(q_del, state_path=state_p, policy=pol)
    assert r_ask is not None and r_ask.tool == "confirm_delete" and r_ask.ok is False
    assert r_ask.data["needs_confirmation"] is True
    assert len(list_notes(state_path=state_p).data["notes"]) == 2
    msgs_confirm = [
        {"role": "user", "content": q_del},
        {"role": "assistant", "content": r_ask.summary},
        {"role": "user", "content": "yes, confirm delete"},
    ]
    r_do = route_assistant_tool(
        "yes, confirm delete", messages=msgs_confirm, state_path=state_p, policy=pol
    )
    assert r_do is not None and r_do.tool == "confirm_delete" and r_do.ok is True
    assert len(list_notes(state_path=state_p).data["notes"]) == 0


def test_external_ics_duplicate_detection_and_january_followup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nadia.tools.assistant_prompt import should_auto_web_search
    from nadia.tools.calendar_tools import _resolve_range_window, merge_calendar_events

    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    ws, we, lbl = _resolve_range_window(
        "what about the one in January", now=dt.datetime(2026, 12, 27, 21, 0)
    )
    assert ws.date() == dt.date(2027, 1, 1) and we.date() == dt.date(2027, 1, 31)
    assert "January 2027" in lbl

    cal_ctx = [
        {"role": "user", "content": "can you merge my duplicated events"},
        {"role": "assistant", "content": "I checked your calendar for duplicate events."},
    ]
    assert should_auto_web_search("did you check all the events?", messages=cal_ctx) is False
    assert should_auto_web_search("what about the one in January", messages=cal_ctx) is False

    # Seed a read-only ICS calendar with 2 duplicate January events
    save_calendar_source(
        CalendarSource(name="google-ics", provider="ics", url="https://example.com/cal.ics"),
        state_dir=tmp_path,
    )
    ics_dup = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
        "BEGIN:VEVENT\r\nUID:m1\r\nDTSTART:20270112T190000\r\nDTEND:20270112T200000\r\n"
        "SUMMARY:Cita medica\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:m2\r\nDTSTART:20270112T190000\r\nDTEND:20270112T200000\r\n"
        "SUMMARY:Cita medica\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    import socket

    fake_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]

    class _Resp:
        text = ics_dup

        def raise_for_status(self) -> None:
            return None

    class _Client:
        def __init__(self, *a: object, **kw: object) -> None:
            pass

        def __enter__(self) -> _Client:
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def get(self, url: str) -> _Resp:
            return _Resp()

    with patch.object(socket, "getaddrinfo", return_value=fake_dns), patch.object(
        httpx, "Client", _Client
    ):
        res = merge_calendar_events(date_desc="all", state_dir=tmp_path)
    assert res.ok is True
    assert "Cita medica" in res.summary
    assert "read-only" in res.summary.lower()
    assert len(res.data["external_duplicate_groups"]) == 1


def test_writable_google_calendar_update_and_merge_with_permission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    import socket

    from nadia.tools.calendar_tools import merge_calendar_events, update_calendar_event

    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    save_calendar_source(
        CalendarSource(name="google", provider="google", calendar_id="primary"),
        state_dir=tmp_path,
    )
    (tmp_path / "calendar_tokens.json").write_text(
        json.dumps({"access_token": "tok-123", "expires_at": time.time() + 3600}),
        encoding="utf-8",
    )
    calls: list[tuple[str, str]] = []

    class _Resp:
        def __init__(self, data: object = None) -> None:
            self._data = data

        def raise_for_status(self) -> None:
            return None

        def json(self) -> object:
            return self._data

    class _Http:
        def __init__(self, *a: object, **kw: object) -> None:
            pass

        def __enter__(self) -> _Http:
            return self

        def __exit__(self, *a: object) -> None:
            return None

        def get(self, url: str, **kw: object) -> _Resp:
            calls.append(("GET", url))
            return _Resp(
                {
                    "items": [
                        {
                            "id": "g1",
                            "summary": "Endocrinology",
                            "start": {"dateTime": "2027-01-12T19:00:00Z"},
                            "end": {"dateTime": "2027-01-12T19:15:00Z"},
                        },
                        {
                            "id": "g2",
                            "summary": "Endocrinology",
                            "start": {"dateTime": "2027-01-12T19:00:00Z"},
                            "end": {"dateTime": "2027-01-12T19:15:00Z"},
                        },
                    ]
                }
            )

        def patch(self, url: str, **kw: object) -> _Resp:
            calls.append(("PATCH", url))
            return _Resp({"id": "g1"})

        def delete(self, url: str, **kw: object) -> _Resp:
            calls.append(("DELETE", url))
            return _Resp({})

    fake_dns = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("142.250.185.46", 443))]
    with patch.object(socket, "getaddrinfo", return_value=fake_dns), patch.object(
        httpx, "Client", _Http
    ):
        # 1. Without permission -> no PATCH/DELETE; asks user to enable write permission
        r_no = merge_calendar_events(
            date_desc="all", state_dir=tmp_path, policy=ToolPolicy(allow_side_effects=False)
        )
        assert "Allow Connected Calendar Writes" in r_no.summary
        assert not any(m in {"PATCH", "DELETE"} for m, _ in calls)
        with pytest.raises(PermissionError):
            update_calendar_event(
                "Endocrinology",
                title="Endocrinology Checkup",
                state_dir=tmp_path,
                policy=ToolPolicy(allow_side_effects=False),
            )

        # 2. With permission -> merges remotely via PATCH + DELETE and updates via PATCH
        r_yes = merge_calendar_events(
            date_desc="all", state_dir=tmp_path, policy=ToolPolicy(allow_side_effects=True)
        )
        assert r_yes.ok is True and r_yes.data["remote_merged_count"] == 2
        assert any(m == "PATCH" for m, _ in calls)
        assert any(m == "DELETE" for m, _ in calls)

        r_upd = update_calendar_event(
            "Endocrinology",
            title="Endocrinology Follow-Up",
            state_dir=tmp_path,
            policy=ToolPolicy(allow_side_effects=True),
        )
        assert r_upd.ok is True and "google" in r_upd.summary
