"""Built-in everyday assistant tool router and public compatibility re-exports."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from nadia.tools.personal_tools import (
    ToolExecutionResult,
    _load_state,
    _parse_duration_seconds,
    _save_state,
    add_note,
    add_reminder,
    cancel_timer,
    complete_reminder,
    default_state_path,
    delete_note,
    get_device_status,
    list_notes,
    list_reminders,
    list_timers,
    set_timer,
    update_note,
    update_reminder,
)
from nadia.tools.web_tools import (
    _convert_units,
    _eval_ast,
    _geocode_city,
    _infer_recent_location,
    _remember_location,
    calculate,
    convert_currency,
    days_until,
    define_word,
    get_current_datetime,
    get_news_headlines,
    get_weather,
)

__all__ = [
    "ToolExecutionResult",
    "_convert_units",
    "_eval_ast",
    "_geocode_city",
    "_infer_recent_location",
    "_load_state",
    "_parse_duration_seconds",
    "_remember_location",
    "_save_state",
    "add_note",
    "add_reminder",
    "calculate",
    "cancel_timer",
    "complete_reminder",
    "convert_currency",
    "days_until",
    "default_state_path",
    "define_word",
    "delete_note",
    "get_current_datetime",
    "get_device_status",
    "get_news_headlines",
    "get_weather",
    "list_available_tools",
    "list_notes",
    "list_reminders",
    "list_timers",
    "route_assistant_tool",
    "set_timer",
]


_CONNECT_INTENT_RE = re.compile(
    r"\b(connect|link|sync|set\s*up|setup|configure|integrate|authorize|pair)\b"
    r".{0,45}\b(google\s+calendar|icloud|outlook|caldav|calendar|connector|integration|"
    r"credentials)\b",
    re.I,
)
_HAS_CONNECTOR_RE = re.compile(
    r"\b(do you (?:have|support)|how (?:do i|can i|to) (?:connect|link|sync|set\s*up)|"
    r"give you my credentials)\b"
    r".{0,45}\b(google\s+calendar|icloud|outlook|caldav|calendar|connector|integration|"
    r"credentials)\b",
    re.I,
)
_MERGE_INTENT_RE = re.compile(
    r"\b(?:merge|combine|consolidate|deduplicate)\b.{0,35}"
    r"\b(?:events?|meetings?|duplicates?|duplicated|overlapping|them|it|both|into\s+one|"
    r"calendar)\b",
    re.I,
)


def _is_delete_confirmed(low: str, messages: list[dict[str, Any]] | None) -> bool:
    if any(p in low for p in ("confirm delete", "yes, confirm", "yes delete", "confirmed")):
        return True
    if messages and len(messages) >= 2:
        prev = str(messages[-2].get("content") or "").lower()
        if ("confirm delete" in prev or "are you sure you want to" in prev) and any(
            w in low for w in ("yes", "confirm", "go ahead", "do it", "proceed")
        ):
            return True
    return False


def _resolve_ha_pronoun(messages: list[dict[str, Any]] | None) -> str:
    if not messages:
        return ""
    for msg in reversed(messages[:-1]):
        txt = str(msg.get("content") or "")
        if msg.get("role") == "assistant":
            m_eid = re.search(r"\(([a-z_]+\.[a-z0-9_]+)\)", txt)
            if m_eid:
                return m_eid.group(1).split(".", 1)[-1].replace("_", " ")
    for msg in reversed(messages[:-1]):
        if msg.get("role") == "user":
            m_prev = re.search(
                r"\b(?:turn\s+(?:on|off)|switch\s+(?:on|off)|toggle)\s+(.+?)[?.!]*$",
                str(msg.get("content") or ""),
                flags=re.I,
            )
            if m_prev:
                return m_prev.group(1).strip()
    return ""


def _extract_ha_actions(
    raw_text: str, messages: list[dict[str, Any]] | None = None
) -> list[tuple[str, str]]:
    """Extract one or more (action, target) Home Assistant commands from natural text."""
    clauses = re.split(r"\s+(?:and|then)\s+|\s*[,;]\s*", raw_text.strip(), flags=re.I)
    actions: list[tuple[str, str]] = []
    last_action: str | None = None
    pronoun_resolved = _resolve_ha_pronoun(messages)

    for clause in clauses:
        seg = clause.strip(" .,!?")
        if not seg:
            continue
        seg = re.sub(
            r"^(?:ok|okay|hey|hi|please|also|can\s+you|could\s+you|would\s+you)\s+",
            "",
            seg,
            flags=re.I,
        ).strip()
        m_act = re.search(
            r"\b(turn\s+on|turn\s+off|switch\s+on|switch\s+off|toggle)\s+(.+)$",
            seg,
            flags=re.I,
        )
        m_split = re.search(
            r"\b(?:turn|switch)\s+(.+?)\s+(on|off)(?:\s+please)?$",
            seg,
            flags=re.I,
        )
        act: str | None = None
        target_str = ""
        if m_act:
            verb_low = m_act.group(1).lower()
            act = (
                "turn_on"
                if "on" in verb_low
                else ("turn_off" if "off" in verb_low else "toggle")
            )
            target_str = m_act.group(2).strip()
        elif m_split:
            act = "turn_on" if m_split.group(2).lower() == "on" else "turn_off"
            target_str = m_split.group(1).strip()
        elif last_action is not None:
            act = last_action
            target_str = seg
        else:
            continue

        target_clean = re.sub(r"\bplease\b", "", target_str, flags=re.I).strip(" .,!?")
        if not target_clean:
            continue
        if target_clean.lower() in {"it", "them", "that", "that one", "this"} and pronoun_resolved:
            target_clean = pronoun_resolved
        last_action = act
        actions.append((act, target_clean))

    return actions


def route_assistant_tool(
    user_text: str,
    state_path: Path | None = None,
    messages: list[dict[str, Any]] | None = None,
    policy: Any = None,
    llm_resolver: Any = None,
) -> ToolExecutionResult | None:
    """Deterministically match everyday assistant requests to built-in context-aware tools."""
    # When an active persona agent applies a strict tool allowlist, skip deterministic
    # global shortcuts so disallowed tools can never fire outside the agent's scope.
    if policy is not None and getattr(policy, "allowed_tools", None) is not None:
        return None
    raw = user_text.strip()
    low = raw.lower()
    if not raw:
        return None

    # 0. Policy-guarded safe local file, webpage, and browser tools (even 1B-3B & NPU obey rails)
    m_open_url = re.search(
        r"\bopen\s+(?:the\s+)?(?:url|link|website|page)?\s*(https?://\S+)",
        raw,
        flags=re.I,
    )
    if m_open_url:
        from nadia.tools.guardrails import execute_guarded_tool

        url = m_open_url.group(1).rstrip(".,;)?'\"")
        return execute_guarded_tool("open_url", {"url": url}, policy=policy)

    # 0a. Pasted .ics feed URL -> connect calendar automatically right from chat!
    m_ics_url = re.search(r"(https?://\S+\.ics(?:\?\S*)?)", raw, flags=re.I)
    if m_ics_url:
        from nadia.tools.guardrails import execute_guarded_tool

        return execute_guarded_tool(
            "connect_calendar_from_chat",
            {"url": m_ics_url.group(1).rstrip(".,;)>'\"")},
            policy=policy,
        )

    # 0a2. Smart Home / Home Assistant deterministic control (only when configured)
    _ha_url_env = ""
    try:
        import os

        _ha_url_env = os.environ.get("HA_URL", "").strip()
    except Exception:
        _ha_url_env = ""
    _has_ha_conn = bool(_ha_url_env)
    if not _has_ha_conn:
        try:
            from nadia.connectors.store import get_connector

            _has_ha_conn = get_connector("homeassistant") is not None
        except Exception:
            _has_ha_conn = False
    if _has_ha_conn:
        from nadia.tools.homeassistant_tools import (
            ha_control_by_name,
            ha_execute_actions,
            ha_list_entities,
        )

        _ha_target_text = raw
        m_ha_list_cat = re.search(
            r"\b(?:list|show|what|which)\b.*\b(lights?|lamps?|tvs?|televisions?|"
            r"speakers?|sensors?|switches?|plugs?|fans?|locks?|devices?|entities)\b",
            low,
        )
        if m_ha_list_cat and (
            "homeassistant" in low
            or "home assistant" in low
            or re.search(
                r"\b(?:my|all|the)\s+(lights?|lamps?|tvs?|sensors?|switches?|devices?)\b", low
            )
        ):
            cat_tok = m_ha_list_cat.group(1).lower()
            dom_filter = "" if cat_tok in {"device", "devices", "entity", "entities"} else cat_tok
            return ha_list_entities(domain=dom_filter)
        if ("homeassistant" in low or "home assistant" in low) and messages:
            prev_users = [
                str(m.get("content") or "")
                for m in messages[:-1]
                if m.get("role") == "user"
            ]
            if prev_users:
                _ha_target_text = prev_users[-1]
        _ha_actions = _extract_ha_actions(_ha_target_text, messages)
        if _ha_actions:
            return ha_execute_actions(_ha_actions, policy=policy, llm_resolver=llm_resolver)
        m_ha_status = re.search(
            r"\bis\s+(?:my|the)\s+(.+?)\s+(?:on|off)\b",
            _ha_target_text,
            flags=re.I,
        )
        if m_ha_status:
            return ha_control_by_name(
                "status", m_ha_status.group(1).strip(), policy=policy, llm_resolver=llm_resolver
            )

    # 0a2. Integration / connector setup guidance (MUST run before m_cal_add!)
    if _CONNECT_INTENT_RE.search(low) or _HAS_CONNECTOR_RE.search(low):
        from nadia.tools.daily_skills import integration_setup_guide

        return integration_setup_guide(service=raw)

    # 0b. Phase 4.6 COLD day-to-day skills & multi-provider calendar routing
    if any(p in low for p in ("daily briefing", "morning briefing", "what's my day look like")):
        m_loc = re.search(r"\bfor\s+([A-Za-z\s,'\-]{2,35})$", raw, flags=re.I)
        loc = m_loc.group(1).strip(" ?.!,'") if m_loc else None
        from nadia.tools.daily_skills import morning_briefing

        return morning_briefing(location=loc, state_path=state_path)

    m_mem = re.search(
        r"\b(?:search\s+my\s+(?:notes(?:\s+and\s+calendar)?|calendar|memory|reminders)|"
        r"find\s+anything\s+about)\s+(?:for\s+)?(.+)",
        raw,
        flags=re.I,
    )
    if m_mem:
        from nadia.tools.daily_skills import search_personal_memory

        q = m_mem.group(1).strip(" ?.!'\"")
        q = re.sub(r"\s+in\s+my\s+(?:notes|calendar|memory|reminders).*$", "", q, flags=re.I)
        return search_personal_memory(q, state_path=state_path)

    m_bill = re.search(
        r"\bsplit\s+(\$|€|£|¥)?\s*(\d+(?:,\d{3})*(?:\.\d+)?)\s*"
        r"(?:between|among|by|for)\s+(\d+)\s*(?:people|persons|friends|ways)?",
        raw,
        flags=re.I,
    )
    if m_bill:
        from nadia.tools.daily_skills import split_bill

        cur = m_bill.group(1) or "$"
        total_amt = float(m_bill.group(2).replace(",", ""))
        ppl = int(m_bill.group(3))
        m_tip = re.search(r"(\d+(?:\.\d+)?)\s*%\s*tip", raw, flags=re.I)
        tip_pct = float(m_tip.group(1)) if m_tip else 0.0
        return split_bill(total_amt, ppl, tip_percent=tip_pct, currency=cur)

    m_tz = re.search(
        r"(?:what(?:'s| is)\s+|convert\s+)?"
        r"(\d{1,2}(?::\d{2})?\s*(?:am|pm)|\b[01]?\d:[0-5]\d\b)\s+"
        r"([a-zA-Z ]{2,20}?)\s+(?:time\s+)?(?:in|to)\s+([a-zA-Z ]{2,20})[?.!]*$",
        raw,
        flags=re.I,
    )
    if m_tz:
        from nadia.tools.daily_skills import convert_timezone

        res_tz = convert_timezone(m_tz.group(1), m_tz.group(2).strip(), m_tz.group(3).strip())
        if res_tz.ok:
            return res_tz

    # Checklists (shopping / todo / packing)
    m_chk_add = re.match(
        r"^(?:add|put)\s+(.+?)\s+(?:to|on)\s+(?:my\s+)?"
        r"(shopping|grocery|todo|to-do|packing)\s+list\b",
        raw,
        flags=re.I,
    )
    if m_chk_add:
        from nadia.tools.daily_skills import manage_checklist

        ln = m_chk_add.group(2).lower().replace("to-do", "todo")
        return manage_checklist("add", list_name=ln, item=m_chk_add.group(1), state_path=state_path)

    m_chk_done = re.match(
        r"^(?:check off|mark done|cross off)\s+(.+?)\s+(?:from|on)\s+(?:my\s+)?"
        r"(shopping|grocery|todo|to-do|packing)\s+list\b",
        raw,
        flags=re.I,
    )
    if m_chk_done:
        from nadia.tools.daily_skills import manage_checklist

        ln = m_chk_done.group(2).lower().replace("to-do", "todo")
        return manage_checklist(
            "check", list_name=ln, item=m_chk_done.group(1), state_path=state_path
        )

    m_chk_list = re.search(
        r"\b(?:show|list|read|what(?:'s| is)\s+on)\s+(?:my\s+)?"
        r"(shopping|grocery|todo|to-do|packing)\s+list\b",
        raw,
        flags=re.I,
    )
    if m_chk_list:
        from nadia.tools.daily_skills import manage_checklist

        ln = m_chk_list.group(1).lower().replace("to-do", "todo")
        return manage_checklist("list", list_name=ln, state_path=state_path)

    # Natural task / to-do routing ("Can create a task to order food for my dog?")
    m_task_add = re.search(
        r"\b(?:create|add|make|new)\s+(?:me\s+)?(?:a\s+)?(?:task|to-?do(?:\s+item)?)"
        r"\s*(?:to|for|:|-)?\s+(.+)$",
        raw,
        flags=re.I,
    )
    if m_task_add:
        from nadia.tools.daily_skills import manage_checklist

        task_txt = m_task_add.group(1).strip(" ?.!")
        if task_txt:
            return manage_checklist("add", list_name="todo", item=task_txt, state_path=state_path)

    if re.search(
        r"\b(?:show|list|view|read|check|what(?:'s| are))\s+(?:all\s+)?(?:my\s+)?"
        r"(?:tasks|to-?dos?)\b",
        low,
    ):
        from nadia.tools.daily_skills import manage_checklist

        return manage_checklist("list", list_name="todo", state_path=state_path)

    m_task_done = re.search(
        r"\b(?:complete|finish|check\s+off|mark\s+done|done\s+with)\s+(?:the\s+)?"
        r"(?:task|to-?do)\s+#?(.+)$",
        raw,
        flags=re.I,
    )
    if m_task_done:
        from nadia.tools.daily_skills import manage_checklist

        return manage_checklist(
            "check",
            list_name="todo",
            item=m_task_done.group(1).strip(" ?.!'"),
            state_path=state_path,
        )

    # Delete-only verification guardrail (bulk delete + confirmed follow-up)
    if re.search(
        r"\b(?:delete|clear|remove|wipe)\s+(?:all\s+)?(?:my\s+)?"
        r"(notes?|to-?dos?|tasks?|reminders?|events?)\b",
        low,
    ) and ("all " in low or "everything" in low or "wipe" in low):
        if not _is_delete_confirmed(low, messages):
            return ToolExecutionResult(
                tool="confirm_delete",
                ok=False,
                summary=(
                    "Are you sure you want to permanently delete the requested items? "
                    "Reply 'yes, confirm delete' to proceed (nothing has been deleted yet)."
                ),
                data={"needs_confirmation": True, "request": raw},
            )
        st = _load_state(state_path)
        cleared: list[str] = []
        if "note" in low:
            st["notes"] = []
            cleared.append("notes")
        if "todo" in low or "to-do" in low or "task" in low:
            ch = dict(st.get("checklists") or {})
            ch["todo"] = []
            st["checklists"] = ch
            cleared.append("tasks")
        if "reminder" in low:
            st["reminders"] = []
            cleared.append("reminders")
        _save_state(st, state_path)
        return ToolExecutionResult(
            tool="confirm_delete",
            ok=True,
            summary=f"Confirmed and deleted all {', '.join(cleared) or 'requested items'}.",
            data={"deleted": cleared},
        )

    # Confirm pending bulk delete when user replies "yes, confirm delete"
    if _is_delete_confirmed(low, messages) and messages and len(messages) >= 2:
        prev_u = " ".join(
            str(m.get("content") or "").lower()
            for m in messages[-4:-1]
            if m.get("role") == "user"
        )
        if any(w in prev_u for w in ("delete all", "clear all", "wipe")):
            st = _load_state(state_path)
            cleared = []
            if "note" in prev_u:
                st["notes"] = []
                cleared.append("notes")
            if "todo" in prev_u or "to-do" in prev_u or "task" in prev_u:
                ch = dict(st.get("checklists") or {})
                ch["todo"] = []
                st["checklists"] = ch
                cleared.append("tasks")
            if "reminder" in prev_u:
                st["reminders"] = []
                cleared.append("reminders")
            _save_state(st, state_path)
            return ToolExecutionResult(
                tool="confirm_delete",
                ok=True,
                summary=f"Confirmed and deleted all {', '.join(cleared) or 'requested items'}.",
                data={"deleted": cleared},
            )

    # Non-destructive edits execute immediately without confirmation
    m_edit_note = re.match(
        r"^(?:edit|update|change|modify)\s+(?:my\s+)?note\s+#?(.+?)\s+(?:to|with)\s+(.+)$",
        raw,
        flags=re.I,
    )
    if m_edit_note:
        return update_note(m_edit_note.group(1), m_edit_note.group(2), state_path=state_path)

    m_edit_task = re.match(
        r"^(?:edit|update|change|rename)\s+(?:my\s+)?(?:task|to-?do)\s+#?(.+?)\s+to\s+(.+)$",
        raw,
        flags=re.I,
    )
    if m_edit_task:
        from nadia.tools.daily_skills import manage_checklist

        return manage_checklist(
            "edit",
            list_name="todo",
            item=m_edit_task.group(1).strip(),
            new_text=m_edit_task.group(2).strip(),
            state_path=state_path,
        )

    m_edit_rem = re.match(
        r"^(?:edit|update|change)\s+(?:my\s+)?reminder\s+#?(.+?)\s+to\s+(.+)$",
        raw,
        flags=re.I,
    )
    if m_edit_rem:
        return update_reminder(
            m_edit_rem.group(1).strip(), text=m_edit_rem.group(2).strip(), state_path=state_path
        )

    m_task_del = re.search(
        r"\b(?:delete|remove)\s+(?:the\s+)?(?:task|to-?do)\s+#?(.+)$",
        raw,
        flags=re.I,
    )
    if m_task_del:
        from nadia.tools.daily_skills import manage_checklist

        return manage_checklist(
            "remove",
            list_name="todo",
            item=m_task_del.group(1).strip(" ?.!'"),
            state_path=state_path,
        )

    # Calendar follow-up routing ("did you check all the events?", "what about the one in January?")
    _recent_cal_blob = " ".join(str(m.get("content") or "") for m in (messages or [])[-6:]).lower()
    _in_cal_ctx = any(
        w in _recent_cal_blob for w in ("calendar", "event", "meeting", "duplicate", "overlap")
    )
    if _in_cal_ctx and (
        re.search(r"\b(check\s+all|all\s+(?:the\s+|my\s+)?events)\b", low)
        or re.search(
            r"\bwhat\s+about\b.*\b(january|february|march|april|may|june|july|august|"
            r"september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)\b",
            low,
        )
    ):
        from nadia.tools.guardrails import execute_guarded_tool

        if any(w in _recent_cal_blob for w in ("duplicate", "merge", "overlap")):
            desc = "all" if "all" in low else raw
            return execute_guarded_tool(
                "merge_calendar_events", {"date_desc": desc}, policy=policy
            )
        from nadia.tools.calendar_tools import list_calendar_events

        return list_calendar_events(range_desc="all" if "all" in low else raw)

    # Calendar conflict merge & reschedule routing
    if _MERGE_INTENT_RE.search(low):
        recent_ctx = " ".join(str(m.get("content") or "") for m in (messages or [])[-6:]).lower()
        cal_words = ("event", "meeting", "calendar", "conflict", "overlap", "duplicate", "schedule")
        if any(w in low for w in ("event", "meeting", "calendar", "duplicate")) or any(
            w in recent_ctx for w in cal_words
        ):
            from nadia.tools.guardrails import execute_guarded_tool

            hint = "upcoming"
            for probe in (low, recent_ctx):
                if "tomorrow" in probe:
                    hint = "tomorrow"
                    break
                if "today" in probe:
                    hint = "today"
                    break
                m_iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", probe)
                if m_iso:
                    hint = m_iso.group(1)
                    break
            return execute_guarded_tool(
                "merge_calendar_events", {"date_desc": hint}, policy=policy
            )

    m_cal_upd = re.match(
        r"^(?:reschedule|move|rename|update)\s+(?:the\s+)?(?:event|meeting)\s+"
        r"['\"]?([^'\"]+?)['\"]?\s+(?:to\s+)(.+)$",
        raw,
        flags=re.I,
    )
    if m_cal_upd:
        from nadia.tools.guardrails import execute_guarded_tool

        ev_ref = m_cal_upd.group(1).strip()
        target_val = m_cal_upd.group(2).strip(" .")
        is_time = bool(
            re.search(
                r"\b(today|tomorrow|monday|tuesday|wednesday|thursday|friday|saturday|sunday|"
                r"\d{4}-\d{2}-\d{2}|\d{1,2}(?::\d{2})?\s*(?:am|pm)|[01]?\d:[0-5]\d)\b",
                target_val,
                flags=re.I,
            )
        )
        upd_args = (
            {"event_id": ev_ref, "start": target_val}
            if is_time and not low.startswith("rename")
            else {"event_id": ev_ref, "title": target_val}
        )
        return execute_guarded_tool("update_calendar_event", upd_args, policy=policy)

    # Calendar CRUD & free-slot queries
    if re.search(r"\b(when am i free|free slots?|availability|open slots?)\b", low):
        from nadia.tools.calendar_tools import find_free_slots

        m_dur = re.search(r"(\d+)\s*(?:min|minute|minutes|hour|hours|hr)\b", low)
        dur = int(m_dur.group(1)) if m_dur else 30
        if m_dur and ("hour" in m_dur.group(0) or "hr" in m_dur.group(0)):
            dur *= 60
        return find_free_slots(date_desc=raw, duration_minutes=dur)

    m_cal_add = re.search(
        r"\b(?:schedule|book|create|add)\s+(?:an?\s+)?(?:meeting|event|call|appointment)\b(.+)$",
        raw,
        flags=re.I,
    )
    if m_cal_add:
        from nadia.tools.calendar_tools import load_calendar_sources
        from nadia.tools.guardrails import execute_guarded_tool

        # If user explicitly targets a remote calendar provider that isn't connected, be honest!
        for label, prov, help_url in (
            ("google calendar", "google", "https://calendar.google.com/calendar/u/0/r/settings"),
            ("icloud", "caldav", "https://www.icloud.com/calendar"),
            ("caldav", "caldav", "https://www.icloud.com/calendar"),
            (
                "outlook",
                "ics",
                "https://outlook.live.com/calendar/0/options/calendar/SharedCalendars",
            ),
        ):
            if label in low:
                sources = load_calendar_sources()
                has_prov = any(s.enabled and s.provider == prov for s in sources)
                if not has_prov:
                    from nadia.ui.a2ui import build_connection_guide_surface

                    ics_connected = any(
                        s.enabled and s.provider == "ics" and label.split()[0] in s.name.lower()
                        for s in sources
                    )
                    if ics_connected:
                        summary_msg = (
                            f"Your {label.title()} is connected via a read-only .ics feed, "
                            "which CANNOT add, edit, or delete events. "
                            "To write events to Google Calendar, complete the Google OAuth wizard "
                            "in Settings -> Integrations and enable "
                            "'Allow Connected Calendar Writes' — or ask me to add it to your "
                            "local N.A.D.I.A. calendar."
                        )
                        surf = build_connection_guide_surface(
                            service=label.title(),
                            title=f"{label.title()} is Read-Only (.ics)",
                            access_label="Read-Only (.ics)",
                            summary="An .ics link cannot write events. Connect OAuth for writes.",
                            steps=[
                                "1. Open Settings → Integrations → Google Calendar.",
                                "2. Complete the OAuth wizard (do NOT use a /basic.ics link).",
                                "3. Enable 'Allow Connected Calendar Writes'.",
                            ],
                            allow_local_fallback=True,
                        )
                    else:
                        summary_msg = (
                            f"Your {label.title()} isn't connected with write access yet, so I "
                            f"didn't add this event there. For read-only viewing, copy an .ics "
                            f"link from {help_url}. For adding/editing events, use the OAuth or "
                            "CalDAV wizard in Settings -> Integrations — or say 'add it to my "
                            "local calendar'."
                        )
                        surf = build_connection_guide_surface(
                            service=label.title(),
                            title=f"Connect {label.title()}",
                            access_label="Write Access Not Configured",
                            summary="Connect OAuth/CalDAV for writes, or save locally.",
                            steps=[
                                f"1. Read-only: paste an .ics link from {help_url}.",
                                "2. Read+Write: configure OAuth/CalDAV in Settings → Integrations.",
                                "3. Local: ask me to add it to your local calendar.",
                            ],
                            allow_local_fallback=True,
                        )
                    return ToolExecutionResult(
                        tool="create_calendar_event",
                        ok=False,
                        summary=summary_msg,
                        data={
                            "missing_provider": prov,
                            "ics_read_only": ics_connected,
                            "help_url": help_url,
                            "blocked": False,
                            "a2ui": surf.model_dump(mode="json"),
                        },
                    )

        body_cal = m_cal_add.group(1).strip(" .")
        # Strip leading filler like "to my calendar", "on my google calendar"
        body_cal = re.sub(
            r"^\s*(?:to|on|in)\s+(?:my\s+)?(?:google\s+|local\s+|icloud\s+|outlook\s+)?calendar"
            r"[?.!,\s]*",
            "",
            body_cal,
            flags=re.I,
        ).strip()
        # Only match real surrounding quotes (double quotes or whitespace-bounded single quotes),
        # never apostrophes inside contractions/possessives like "I'll ... Anna's".
        m_quoted = re.search(
            r'"([^"]+)"|(?<![A-Za-z0-9])\'([^\']+)\'(?![A-Za-z0-9])', body_cal
        )
        m_dur = re.search(r"\bfor\s+(\d+)\s*(min|minute|minutes|hour|hours|hr)\b", body_cal, re.I)
        dur_m = 60
        if m_dur:
            dur_m = int(m_dur.group(1))
            if m_dur.group(2).lower().startswith("h"):
                dur_m *= 60
        if m_quoted:
            title_cal = (m_quoted.group(1) or m_quoted.group(2) or "").strip()
            when_cal = body_cal.replace(m_quoted.group(0), " ").strip()
        else:
            m_lead_date = re.match(
                r"^(?:for|on)\s+((?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
                r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|"
                r"nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+20\d{2})?"
                r"(?:\s+at\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?)?)[.,;\s]+(.+)$",
                body_cal,
                flags=re.I,
            )
            if m_lead_date:
                when_cal = m_lead_date.group(1).strip()
                title_cal = m_lead_date.group(2).strip(" ,.") or "Untitled Event"
            else:
                m_split = re.split(
                    r"\s+(?=(?:today|tomorrow|next\s+\w+|monday|tuesday|wednesday|thursday|"
                    r"friday|saturday|sunday|on\s+\d{4}-|\d{4}-\d{2}-\d{2}|at\s+\d|"
                    r"(?:on|for)\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)))",
                    body_cal,
                    maxsplit=1,
                    flags=re.I,
                )
                title_cal = m_split[0].strip(" ,") or "Untitled Event"
                when_cal = m_split[1] if len(m_split) > 1 else "today 09:00"
        return execute_guarded_tool(
            "create_calendar_event",
            {"title": title_cal, "start": when_cal, "duration_minutes": dur_m},
            policy=policy,
        )

    m_cal_del = re.match(
        r"^(?:delete|cancel|remove)\s+(?:the\s+)?(?:event|meeting)\s+['\"]?([^'\"?.]+)['\"]?$",
        raw,
        flags=re.I,
    )
    if m_cal_del:
        from nadia.tools.guardrails import execute_guarded_tool

        return execute_guarded_tool(
            "delete_calendar_event",
            {"event_id": m_cal_del.group(1).strip()},
            policy=policy,
        )

    if any(
        p in low
        for p in (
            "on my calendar",
            "my calendar",
            "my schedule",
            "any meetings",
            "what events",
            "show events",
        )
    ):
        from nadia.tools.calendar_tools import list_calendar_events

        return list_calendar_events(range_desc=raw)

    m_list = re.search(
        r"\b(?:list|show|what(?:'s| are)?)\s+(?:the\s+)?files\s+(?:in|inside)\s+(?:my\s+)?"
        r"(downloads|documents|desktop)\b",
        raw,
        flags=re.I,
    )
    if m_list:
        from nadia.tools.guardrails import execute_guarded_tool

        return execute_guarded_tool(
            "list_files", {"folder": m_list.group(1).title()}, policy=policy
        )

    m_read = re.match(
        r"^(?:read|open|show|cat)\s+(?:the\s+)?file\s+(.+)$",
        raw,
        flags=re.I,
    )
    if m_read:
        from nadia.tools.guardrails import execute_guarded_tool

        target_path = m_read.group(1).strip(" \"'?.")
        return execute_guarded_tool("read_text_file", {"path": target_path}, policy=policy)

    m_fetch = re.search(
        r"\b(?:fetch|read|get|summarize)\s+(?:the\s+)?(?:webpage|page|url|website|site)?\s*"
        r"(?:at\s+)?(https?://\S+)",
        raw,
        flags=re.I,
    )
    if m_fetch:
        from nadia.tools.guardrails import execute_guarded_tool

        url = m_fetch.group(1).rstrip(".,;)?'\"")
        return execute_guarded_tool("fetch_webpage", {"url": url}, policy=policy)

    m_wx = re.search(
        r"(?:weather|temperature|forecast)(?:\s+(?:like|right now|today|tomorrow))*\s+"
        r"(?:in|for|at)\s+([a-zA-Z\s,'\-]{2,40})",
        raw,
        flags=re.I,
    )
    if m_wx:
        city = re.sub(
            r"\b(right now|today|tomorrow|currently|please)\b", "", m_wx.group(1), flags=re.I
        )
        city = city.strip(" ?.!,'")
        if city:
            return get_weather(city, state_path=state_path)

    wx_followup_terms = (
        "umbrella",
        "going to rain",
        "will it rain",
        "rain today",
        "rain tomorrow",
        "snow today",
        "need a jacket",
        "need a coat",
        "hourly forecast",
        "hourly rain",
        "what about tomorrow",
        "weather tomorrow",
        "tomorrow's weather",
    )
    if any(t in low for t in wx_followup_terms):
        city = _infer_recent_location(messages, state_path=state_path)
        if city:
            return get_weather(city, state_path=state_path)

    confirm_terms = (
        "can you do that",
        "do that for me",
        "yes please",
        "go ahead",
        "check that for me",
    )
    if any(t in low for t in confirm_terms) and messages:
        recent_blob = " ".join(str(m.get("content") or "") for m in messages[-4:-1]).lower()
        if any(w in recent_blob for w in ("weather", "rain", "umbrella", "forecast", "hourly")):
            city = _infer_recent_location(messages, state_path=state_path)
            if city:
                return get_weather(city, state_path=state_path)

    if "what day is tomorrow" in low or "how many days until" in low:
        return days_until(raw)
    m_time_city = re.search(
        r"what(?:'s| is)?\s+(?:the\s+)?time\s+in\s+([a-zA-Z\s,'\-]{2,40})", raw, flags=re.I
    )
    if m_time_city:
        return get_current_datetime(m_time_city.group(1).strip(" ?.!,'"))
    time_phrases = (
        "what time is it",
        "current time",
        "what day is today",
        "what is today's date",
        "today's date",
        "what date is it",
    )
    if any(p in low for p in time_phrases):
        return get_current_datetime()

    m_fx = re.search(
        r"(\d+(?:,\d{3})*(?:\.\d+)?)\s*"
        r"(\$|€|£|¥|usd|eur|gbp|jpy|cad|aud|chf|mxn|brl|inr|dollars?|euros?|pounds?|yen)"
        r"\s+(?:to|in)\s+"
        r"(\$|€|£|¥|usd|eur|gbp|jpy|cad|aud|chf|mxn|brl|inr|dollars?|euros?|pounds?|yen)\b",
        raw,
        flags=re.I,
    )
    if m_fx:
        amt = float(m_fx.group(1).replace(",", ""))
        return convert_currency(amt, m_fx.group(2), m_fx.group(3))

    m_def = re.match(
        r"^(?:define|what does|meaning of)\s+([a-zA-Z\-']+)(?:\s+mean)?\??$",
        raw.strip(),
        flags=re.I,
    )
    if m_def:
        return define_word(m_def.group(1))

    if any(p in low for p in ("in the news", "top headlines", "latest news", "news today")):
        m_topic = re.search(r"news\s+(?:about|on|for)\s+([a-zA-Z0-9\s]{2,30})", raw, flags=re.I)
        topic = m_topic.group(1).strip(" ?.") if m_topic else None
        return get_news_headlines(topic=topic)

    if re.search(r"\bconvert\b", low) or re.search(
        r"-?\d+(?:\.\d+)?\s*°?\s*(?:c|f|celsius|fahrenheit|km|mi|miles|kg|lb|lbs|cm|in|m|ft|gb|gib)\s+(?:to|in)\s+",
        low,
    ):
        res = calculate(raw)
        if res.ok:
            return res
    if re.search(r"-?\d+(?:\.\d+)?\s*%\s+of\s+-?\d+", low):
        return calculate(raw)
    if re.match(r"^(?:calculate|compute)\s+", low):
        return calculate(raw)
    # Word-problem subtraction ("has 8 GB ... uses 2.5 GB and ... uses 1.75 GB ... remain/left?")
    m_total = re.search(r"\bhas\s+(\d+(?:\.\d+)?)\b", low)
    if m_total and any(w in low for w in ("remain", "remains", "remaining", "left", "free")):
        used_vals = re.findall(r"\buse[sd]?\s+(\d+(?:\.\d+)?)\b", low)
        if used_vals:
            expr = " - ".join([m_total.group(1), *used_vals])
            return calculate(expr)

    m_note = re.match(
        r"^(?:take a note|add a note|save a note|note that|remember that)\s*[:,\-]?\s*(.+)",
        raw,
        flags=re.I,
    )
    if m_note:
        return add_note(m_note.group(1).strip(" ."), state_path=state_path)
    if re.search(r"\b(list|show|read|get)\s+(?:my\s+)?notes\b", low):
        return list_notes(state_path=state_path)
    m_del_note = re.search(r"\bdelete\s+note\s+#?(\d+)\b", low)
    if m_del_note:
        return delete_note(int(m_del_note.group(1)), state_path=state_path)

    m_rem = re.match(r"^remind me(?:\s+to)?\s+(.+)", raw, flags=re.I)
    if m_rem:
        body = m_rem.group(1).strip(" .")
        return add_reminder(body, state_path=state_path)
    if re.search(r"\b(list|show|read|check|get)\s+(?:my\s+)?reminders\b", low):
        return list_reminders(state_path=state_path)
    m_done_rem = re.search(r"\b(?:complete|finish|done)\s+reminder\s+#?(\d+)\b", low)
    if m_done_rem:
        return complete_reminder(int(m_done_rem.group(1)), state_path=state_path)

    if re.search(r"\b(?:set|start)\s+(?:a\s+|an\s+)?(?:timer|alarm)\b", low) or re.search(
        r"\bwake\s+me\s+(?:up\s+)?in\b", low
    ):
        secs = _parse_duration_seconds(raw)
        if secs:
            m_lbl = re.search(r"\bfor\s+([a-zA-Z][\w\s]{1,30})$", raw, flags=re.I)
            lbl = m_lbl.group(1).strip(" .") if m_lbl else ""
            if lbl and _parse_duration_seconds(lbl):
                lbl = ""
            return set_timer(secs, label=lbl, state_path=state_path)
    if re.search(r"\b(list|show|check|get)\s+(?:my\s+)?timers\b", low):
        return list_timers(state_path=state_path)
    m_cancel_timer = re.search(r"\b(?:cancel|delete|stop|remove)\s+timer\s+#?(\d+)\b", low)
    if m_cancel_timer:
        return cancel_timer(int(m_cancel_timer.group(1)), state_path=state_path)

    # Lightweight everyday random helpers (coin flip, dice roll, random choice)
    if re.search(r"\b(?:flip|toss)\s+(?:a\s+)?coin\b", low):
        from nadia.tools.daily_skills import random_pick

        return random_pick(mode="coin")
    m_dice = re.search(r"\broll\s+(?:a\s+)?(?:d(\d+)|dice|die)\b", low)
    if m_dice:
        from nadia.tools.daily_skills import random_pick

        sides = int(m_dice.group(1)) if m_dice.group(1) else 6
        return random_pick(mode="dice", sides=sides)
    m_pick = re.search(r"\b(?:pick|choose)\s+(?:randomly\s+)?(?:between|from)\s+(.+)$", raw, re.I)
    if m_pick:
        from nadia.tools.daily_skills import random_pick

        return random_pick(mode="choose", choices=m_pick.group(1))

    status_phrases = (
        "battery level",
        "how much battery",
        "my battery",
        "how much ram is free",
        "free ram",
        "free disk",
        "disk space",
    )
    if any(p in low for p in status_phrases):
        return get_device_status()

    return None


def list_available_tools() -> list[dict[str, Any]]:
    """Return metadata describing all built-in everyday assistant tools."""
    return [
        {
            "name": "get_weather",
            "description": "Live weather, rain chance, umbrella advice & tomorrow forecast.",
        },
        {
            "name": "get_current_datetime / days_until",
            "description": "Current local/world date & time plus offline countdown date math.",
        },
        {
            "name": "convert_currency",
            "description": "Live currency conversion via open.er-api.com (no API key).",
        },
        {
            "name": "define_word",
            "description": "Concise English dictionary definitions (dictionaryapi.dev).",
        },
        {
            "name": "get_news_headlines",
            "description": "Top live news headlines from Google News RSS (no API key).",
        },
        {
            "name": "calculate",
            "description": "Safe math evaluator, percentages, and unit converter.",
        },
        {
            "name": "add_note / list_notes / delete_note",
            "description": "Persistent local notes.",
        },
        {
            "name": "add_reminder / list_reminders / complete_reminder",
            "description": "Persistent local reminders.",
        },
        {
            "name": "set_timer / list_timers / cancel_timer",
            "description": "Persistent countdown timers and alarms.",
        },
        {
            "name": "manage_checklist (tasks / shopping / packing)",
            "description": "Create, list, check off, and remove tasks and checklists.",
        },
        {
            "name": "calendar (list / create / update / merge / delete / free slots)",
            "description": "Manage local and connected calendars, including merging overlaps.",
        },
        {
            "name": "random_pick",
            "description": "Offline coin flip, dice roll, and random option picker.",
        },
        {
            "name": "get_device_status",
            "description": "Battery level, free RAM, and free disk space.",
        },
        {
            "name": "web_search",
            "description": "Live internet search (DDG HTML/Lite + Wikipedia summaries).",
        },
    ]
