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
    complete_reminder,
    default_state_path,
    delete_note,
    get_device_status,
    list_notes,
    list_reminders,
    list_timers,
    set_timer,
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


def route_assistant_tool(
    user_text: str,
    state_path: Path | None = None,
    messages: list[dict[str, Any]] | None = None,
    policy: Any = None,
) -> ToolExecutionResult | None:
    """Deterministically match everyday assistant requests to built-in context-aware tools."""
    raw = user_text.strip()
    low = raw.lower()
    if not raw:
        return None

    # 0. Policy-guarded safe local file & webpage tools (so even 1B-3B & NPU models obey rails)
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

    if re.search(r"\b(set|start)\s+(?:a\s+)?timer\b", low):
        secs = _parse_duration_seconds(raw)
        if secs:
            m_lbl = re.search(r"\bfor\s+([a-zA-Z][\w\s]{1,30})$", raw, flags=re.I)
            lbl = m_lbl.group(1).strip(" .") if m_lbl else ""
            if lbl and _parse_duration_seconds(lbl):
                lbl = ""
            return set_timer(secs, label=lbl, state_path=state_path)
    if re.search(r"\b(list|show|check|get)\s+(?:my\s+)?timers\b", low):
        return list_timers(state_path=state_path)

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
            "name": "set_timer / list_timers",
            "description": "Persistent countdown timers.",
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
