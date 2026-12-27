"""Lightweight built-in everyday assistant tools (weather, time, calc, notes, reminders, timers)."""

from __future__ import annotations

import ast
import datetime as dt
import json
import math
import operator
import os
import re
import time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import psutil
from pydantic import BaseModel, Field

_WMO_CODES: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Foggy",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Light rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
}

_SAFE_BINOPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_SAFE_UNARY: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


class ToolExecutionResult(BaseModel):
    """Structured outcome from running a built-in deterministic assistant tool."""

    tool: str
    summary: str
    data: dict[str, Any] = Field(default_factory=dict)
    ok: bool = True


def default_state_path() -> Path:
    return Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia")) / "assistant_state.json"


def _load_state(path: Path | None = None) -> dict[str, Any]:
    target = Path(path) if path else default_state_path()
    if not target.is_file():
        return {"notes": [], "reminders": [], "timers": [], "context": {}}
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {
                "notes": list(raw.get("notes") or []),
                "reminders": list(raw.get("reminders") or []),
                "timers": list(raw.get("timers") or []),
                "context": dict(raw.get("context") or {}),
            }
    except (OSError, ValueError):
        pass
    return {"notes": [], "reminders": [], "timers": [], "context": {}}


def _save_state(state: dict[str, Any], path: Path | None = None) -> Path:
    target = Path(path) if path else default_state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(tmp, target)
    return target


def _geocode_city(location: str, timeout: float = 8.0) -> dict[str, Any] | None:
    cleaned = re.sub(r"[^\w\s,'\-]+", " ", location).strip()
    if not cleaned:
        return None
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": cleaned, "count": 1, "language": "en", "format": "json"},
        )
        if resp.status_code != 200:
            return None
        results = resp.json().get("results") or []
        return results[0] if results else None


def _remember_location(location: str, state_path: Path | None = None) -> None:
    try:
        state = _load_state(state_path)
        ctx = dict(state.get("context") or {})
        ctx["last_location"] = location
        state["context"] = ctx
        _save_state(state, state_path)
    except OSError:
        pass


def _infer_recent_location(
    messages: list[dict[str, Any]] | None,
    state_path: Path | None = None,
) -> str | None:
    if messages:
        for msg in reversed(messages[:-1]):
            content = str(msg.get("content") or "")
            m = re.search(
                r"(?:weather|temperature|forecast|rain|umbrella)(?:\s+\w+){0,4}\s+(?:in|for|at)\s+"
                r"([A-Z][a-zA-Z\s,'\-]{1,35}?)(?=[.,?!]|$|\s+is\b|\s+right\b|\s+today\b)",
                content,
            )
            if m:
                cand = m.group(1).strip(" ?.!,'")
                if cand:
                    return cand
    ctx = _load_state(state_path).get("context") or {}
    last = str(ctx.get("last_location") or "").strip()
    return last or None


def get_weather(
    location: str,
    timeout: float = 8.0,
    state_path: Path | None = None,
) -> ToolExecutionResult:
    """Fetch live weather, rain probability, umbrella advice & tomorrow forecast via Open-Meteo."""
    try:
        loc = _geocode_city(location, timeout=timeout)
        if not loc:
            return ToolExecutionResult(
                tool="get_weather",
                ok=False,
                summary=f"Could not find location '{location}' for weather lookup.",
                data={"location": location},
            )
        lat = loc["latitude"]
        lon = loc["longitude"]
        name = f"{loc.get('name', location)}, {loc.get('country', '')}".strip(", ")
        city_short = str(loc.get("name") or location)
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(
                "https://api.open-meteo.com/v1/forecast",
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                    "hourly": "temperature_2m,precipitation_probability",
                    "daily": (
                        "temperature_2m_max,temperature_2m_min,"
                        "precipitation_probability_max,precipitation_sum"
                    ),
                    "forecast_days": 2,
                    "timezone": "auto",
                },
            )
            resp.raise_for_status()
            wx = resp.json()
        cur = wx.get("current") or {}
        daily = wx.get("daily") or {}
        hourly = wx.get("hourly") or {}
        temp_c = float(cur.get("temperature_2m", 0.0))
        feels_c = float(cur.get("apparent_temperature", temp_c))
        temp_f = round(temp_c * 9 / 5 + 32, 1)
        code = int(cur.get("weather_code", 0))
        cond = _WMO_CODES.get(code, f"Weather code {code}")
        wind_kmh = float(cur.get("wind_speed_10m", 0.0))
        hi_list = daily.get("temperature_2m_max") or [temp_c]
        lo_list = daily.get("temperature_2m_min") or [temp_c]
        prob_list = daily.get("precipitation_probability_max") or [0]
        sum_list = daily.get("precipitation_sum") or [0.0]
        hi_c = float(hi_list[0])
        lo_c = float(lo_list[0])
        rain_prob_today = int(prob_list[0] or 0)
        rain_mm_today = float(sum_list[0] or 0.0)

        # Inspect next 24 hourly slots for peak rain window if rain is possible
        h_times = list(hourly.get("time") or [])[:24]
        h_probs = [int(p or 0) for p in list(hourly.get("precipitation_probability") or [])[:24]]
        wet_hours = [
            h_times[i].split("T", 1)[1][:5]
            for i in range(min(len(h_times), len(h_probs)))
            if h_probs[i] >= 30 and "T" in h_times[i]
        ]
        if rain_prob_today >= 30 or rain_mm_today >= 0.5:
            win_txt = f" (likely around {wet_hours[0]}–{wet_hours[-1]})" if wet_hours else ""
            umbrella = f"Yes, bring an umbrella{win_txt}."
        else:
            umbrella = "No, you do not need an umbrella today."

        tomorrow_txt = ""
        tmr_lo = tmr_hi = None
        tmr_prob = None
        if len(hi_list) >= 2 and len(lo_list) >= 2:
            tmr_hi = float(hi_list[1])
            tmr_lo = float(lo_list[1])
            tmr_prob = int((prob_list[1] if len(prob_list) >= 2 else 0) or 0)
            tomorrow_txt = (
                f" Tomorrow: {tmr_lo:.1f}°C to {tmr_hi:.1f}°C, {tmr_prob}% chance of rain."
            )

        _remember_location(city_short, state_path=state_path)
        summary = (
            f"Current weather in {name}: {cond}, {temp_c:.1f}°C ({temp_f:.1f}°F), "
            f"feels like {feels_c:.1f}°C, wind {wind_kmh:.1f} km/h. "
            f"Today's range: {lo_c:.1f}°C to {hi_c:.1f}°C. "
            f"Rain chance today: {rain_prob_today}% ({rain_mm_today:.1f} mm expected). "
            f"Umbrella advice: {umbrella}{tomorrow_txt}"
        )
        return ToolExecutionResult(
            tool="get_weather",
            summary=summary,
            data={
                "location": name,
                "condition": cond,
                "temperature_c": temp_c,
                "temperature_f": temp_f,
                "feels_like_c": feels_c,
                "wind_kmh": wind_kmh,
                "low_c": lo_c,
                "high_c": hi_c,
                "rain_prob_today": rain_prob_today,
                "rain_mm_today": rain_mm_today,
                "umbrella_advice": umbrella,
                "tomorrow_low_c": tmr_lo,
                "tomorrow_high_c": tmr_hi,
                "tomorrow_rain_prob": tmr_prob,
            },
        )
    except Exception as exc:
        return ToolExecutionResult(
            tool="get_weather",
            ok=False,
            summary=f"Weather lookup failed for '{location}': {exc}",
            data={"location": location, "error": str(exc)},
        )


_CURRENCY_MAP: dict[str, str] = {
    "$": "USD", "usd": "USD", "dollar": "USD", "dollars": "USD",
    "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR",
    "£": "GBP", "gbp": "GBP", "pound": "GBP", "pounds": "GBP",
    "¥": "JPY", "jpy": "JPY", "yen": "JPY",
    "cad": "CAD", "aud": "AUD", "chf": "CHF", "mxn": "MXN", "brl": "BRL", "inr": "INR",
}


def convert_currency(
    amount: float,
    src_currency: str,
    dst_currency: str,
    timeout: float = 8.0,
) -> ToolExecutionResult:
    """Convert currency using live exchange rates from open.er-api.com (no API key)."""
    src = _CURRENCY_MAP.get(src_currency.strip().lower(), src_currency.strip().upper())
    dst = _CURRENCY_MAP.get(dst_currency.strip().lower(), dst_currency.strip().upper())
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(f"https://open.er-api.com/v6/latest/{src}")
            resp.raise_for_status()
            rates = resp.json().get("rates") or {}
        rate = rates.get(dst)
        if rate is None:
            return ToolExecutionResult(
                tool="convert_currency",
                ok=False,
                summary=f"Unsupported currency pair {src} to {dst}.",
            )
        converted = round(float(amount) * float(rate), 2)
        return ToolExecutionResult(
            tool="convert_currency",
            summary=(
                f"{amount:g} {src} is about {converted:.2f} {dst} "
                f"(rate: 1 {src} = {rate:.4f} {dst})."
            ),
            data={"amount": amount, "from": src, "to": dst, "rate": rate, "result": converted},
        )
    except Exception as exc:
        return ToolExecutionResult(
            tool="convert_currency",
            ok=False,
            summary=f"Currency conversion failed for {src} to {dst}: {exc}",
        )


def define_word(word: str, timeout: float = 8.0) -> ToolExecutionResult:
    """Look up a concise English definition via dictionaryapi.dev (no API key)."""
    clean = re.sub(r"[^A-Za-z\-']", "", word.strip()).lower()
    if not clean:
        return ToolExecutionResult(tool="define_word", ok=False, summary="No word provided.")
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(f"https://api.dictionaryapi.dev/api/v2/entries/en/{clean}")
            if resp.status_code != 200:
                return ToolExecutionResult(
                    tool="define_word",
                    ok=False,
                    summary=f"No dictionary entry found for '{clean}'.",
                )
            entry = (resp.json() or [{}])[0]
        meanings = entry.get("meanings") or []
        if not meanings:
            return ToolExecutionResult(
                tool="define_word", ok=False, summary=f"No meanings found for '{clean}'."
            )
        pos = meanings[0].get("partOfSpeech", "")
        defs = meanings[0].get("definitions") or []
        first_def = str((defs[0] if defs else {}).get("definition") or "")
        return ToolExecutionResult(
            tool="define_word",
            summary=f"{clean} ({pos}): {first_def}",
            data={"word": clean, "part_of_speech": pos, "definition": first_def},
        )
    except Exception as exc:
        return ToolExecutionResult(
            tool="define_word", ok=False, summary=f"Dictionary lookup failed: {exc}"
        )


def get_news_headlines(
    topic: str | None = None,
    max_items: int = 4,
    timeout: float = 8.0,
) -> ToolExecutionResult:
    """Fetch top live headlines from Google News RSS (stdlib XML, no API key)."""
    import xml.etree.ElementTree as ET
    from urllib.parse import quote_plus

    url = (
        f"https://news.google.com/rss/search?q={quote_plus(topic.strip())}&hl=en-US&gl=US&ceid=US:en"
        if topic and topic.strip()
        else "https://news.google.com/rss?hl=en-US&gl=US&ceid=US:en"
    )
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            resp = client.get(url)
            resp.raise_for_status()
        root = ET.fromstring(resp.text)
        titles: list[str] = []
        for item in root.findall("./channel/item")[: max(1, min(max_items, 8))]:
            t = item.findtext("title")
            if t:
                titles.append(t.strip())
        if not titles:
            return ToolExecutionResult(
                tool="get_news_headlines", ok=False, summary="No news headlines found right now."
            )
        label = f" for '{topic.strip()}'" if topic and topic.strip() else ""
        return ToolExecutionResult(
            tool="get_news_headlines",
            summary=f"Top news headlines{label}: " + " | ".join(titles),
            data={"topic": topic, "headlines": titles},
        )
    except Exception as exc:
        return ToolExecutionResult(
            tool="get_news_headlines", ok=False, summary=f"News lookup failed: {exc}"
        )


def days_until(target_desc: str) -> ToolExecutionResult:
    """Compute offline calendar day math (tomorrow, New Year, Christmas, or YYYY-MM-DD)."""
    today = dt.date.today()
    low = target_desc.strip().lower()
    if "tomorrow" in low:
        tmr = today + dt.timedelta(days=1)
        return ToolExecutionResult(
            tool="days_until",
            summary=f"Tomorrow is {tmr.strftime('%A, %B %d, %Y')}.",
            data={"days": 1, "date": tmr.isoformat()},
        )
    if "new year" in low:
        target = dt.date(today.year + 1, 1, 1)
        label = f"New Year's Day ({target.year})"
    elif "christmas" in low:
        target = dt.date(today.year, 12, 25)
        if target < today:
            target = dt.date(today.year + 1, 12, 25)
        label = f"Christmas ({target.year})"
    else:
        m_iso = re.search(r"(\d{4}-\d{2}-\d{2})", target_desc)
        if not m_iso:
            return ToolExecutionResult(
                tool="days_until",
                ok=False,
                summary=f"Could not parse target date from '{target_desc}'.",
            )
        target = dt.date.fromisoformat(m_iso.group(1))
        label = target.strftime("%B %d, %Y")
    delta = (target - today).days
    return ToolExecutionResult(
        tool="days_until",
        summary=f"There are {delta} day(s) until {label}.",
        data={"days": delta, "date": target.isoformat()},
    )


def get_current_datetime(location: str | None = None) -> ToolExecutionResult:
    """Return local date/time, or current time in a requested city using Open-Meteo timezone."""
    if location:
        try:
            loc = _geocode_city(location, timeout=6.0)
            if loc and loc.get("timezone"):
                tz_name = str(loc["timezone"])
                now = dt.datetime.now(ZoneInfo(tz_name))
                place = f"{loc.get('name', location)}, {loc.get('country', '')}".strip(", ")
                return ToolExecutionResult(
                    tool="get_current_datetime",
                    summary=(
                        f"It is {now.strftime('%A, %B %d, %Y at %I:%M %p (%H:%M)')} "
                        f"in {place} ({tz_name})."
                    ),
                    data={"location": place, "timezone": tz_name, "iso": now.isoformat()},
                )
        except Exception:
            pass
    now = dt.datetime.now().astimezone()
    return ToolExecutionResult(
        tool="get_current_datetime",
        summary=(
            f"It is {now.strftime('%A, %B %d, %Y at %I:%M %p (%H:%M)')} "
            f"local time ({now.tzname()})."
        ),
        data={"timezone": str(now.tzinfo), "iso": now.isoformat()},
    )


def _eval_ast(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.BinOp) and type(node.op) in _SAFE_BINOPS:
        left = _eval_ast(node.left)
        right = _eval_ast(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("Exponent too large")
        return float(_SAFE_BINOPS[type(node.op)](left, right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _SAFE_UNARY:
        return float(_SAFE_UNARY[type(node.op)](_eval_ast(node.operand)))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn_name = node.func.id
        args = [_eval_ast(a) for a in node.args]
        if fn_name == "sqrt" and len(args) == 1:
            return math.sqrt(args[0])
        if fn_name == "abs" and len(args) == 1:
            return abs(args[0])
        if fn_name == "round" and len(args) in (1, 2):
            return float(round(args[0], int(args[1])) if len(args) == 2 else round(args[0]))
    raise ValueError("Unsupported expression")


_UNIT_MAP = {
    "c": "c", "celsius": "c", "centigrade": "c",
    "f": "f", "fahrenheit": "f",
    "km": "km", "kilometer": "km", "kilometers": "km",
    "mi": "mi", "mile": "mi", "miles": "mi",
    "kg": "kg", "kilogram": "kg", "kilograms": "kg",
    "lb": "lb", "lbs": "lb", "pound": "lb", "pounds": "lb",
    "cm": "cm", "in": "in", "inch": "in", "inches": "in",
    "m": "m", "meter": "m", "meters": "m",
    "ft": "ft", "foot": "ft", "feet": "ft",
    "gb": "gb", "gib": "gib",
}


def _convert_units(val: float, src: str, dst: str) -> float | None:
    s, d = _UNIT_MAP.get(src.lower()), _UNIT_MAP.get(dst.lower())
    if not s or not d:
        return None
    if s == d:
        return val
    pairs: dict[tuple[str, str], Any] = {
        ("c", "f"): lambda x: x * 9 / 5 + 32,
        ("f", "c"): lambda x: (x - 32) * 5 / 9,
        ("km", "mi"): lambda x: x * 0.621371,
        ("mi", "km"): lambda x: x / 0.621371,
        ("kg", "lb"): lambda x: x * 2.20462,
        ("lb", "kg"): lambda x: x / 2.20462,
        ("cm", "in"): lambda x: x / 2.54,
        ("in", "cm"): lambda x: x * 2.54,
        ("m", "ft"): lambda x: x * 3.28084,
        ("ft", "m"): lambda x: x / 3.28084,
        ("gb", "gib"): lambda x: x * (1000**3) / (1024**3),
        ("gib", "gb"): lambda x: x * (1024**3) / (1000**3),
    }
    fn = pairs.get((s, d))
    return float(fn(val)) if fn else None


def calculate(expression: str) -> ToolExecutionResult:
    """Safely evaluate arithmetic expressions, percentages, and common unit conversions."""
    raw = expression.strip()
    m_conv = re.search(
        r"(-?\d+(?:\.\d+)?)\s*°?\s*([a-zA-Z]+)\s+(?:to|in)\s+°?\s*([a-zA-Z]+)",
        raw,
        flags=re.I,
    )
    if m_conv:
        val, src, dst = float(m_conv.group(1)), m_conv.group(2), m_conv.group(3)
        converted = _convert_units(val, src, dst)
        if converted is not None:
            return ToolExecutionResult(
                tool="calculate",
                summary=f"{val:g} {src} = {converted:.2f} {dst}.",
                data={"value": val, "from": src, "to": dst, "result": round(converted, 4)},
            )

    m_pct = re.search(r"(-?\d+(?:\.\d+)?)\s*%\s+of\s+(-?\d+(?:\.\d+)?)", raw, flags=re.I)
    if m_pct:
        pct, base = float(m_pct.group(1)), float(m_pct.group(2))
        res = (pct / 100.0) * base
        return ToolExecutionResult(
            tool="calculate",
            summary=f"{pct:g}% of {base:g} = {res:g}.",
            data={"result": res},
        )

    cleaned = raw.replace("^", "**").replace("×", "*").replace("÷", "/")
    cleaned = re.sub(r"^(?:calculate|compute|what is|what's)\s+", "", cleaned, flags=re.I)
    cleaned = cleaned.rstrip("?.! ").strip()
    try:
        tree = ast.parse(cleaned, mode="eval")
        val = _eval_ast(tree)
        val_fmt = int(val) if abs(val - round(val)) < 1e-9 else round(val, 6)
        return ToolExecutionResult(
            tool="calculate",
            summary=f"{cleaned} = {val_fmt}.",
            data={"expression": cleaned, "result": val_fmt},
        )
    except Exception as exc:
        return ToolExecutionResult(
            tool="calculate",
            ok=False,
            summary=f"Could not evaluate '{raw}': {exc}",
            data={"expression": raw},
        )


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


def route_assistant_tool(
    user_text: str,
    state_path: Path | None = None,
    messages: list[dict[str, Any]] | None = None,
) -> ToolExecutionResult | None:
    """Deterministically match everyday assistant requests to built-in context-aware tools."""
    raw = user_text.strip()
    low = raw.lower()
    if not raw:
        return None

    # 1. Explicit weather lookup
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

    # 1b. Context-aware weather / umbrella / rain / tomorrow follow-ups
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

    # 1c. Follow-up confirmation ("okay, can you do that for me?", "yes please", etc.)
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

    # 2. Time / date / days until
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

    # 2b. Currency conversion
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

    # 2c. Dictionary definitions
    m_def = re.match(
        r"^(?:define|what does|meaning of)\s+([a-zA-Z\-']+)(?:\s+mean)?\??$",
        raw.strip(),
        flags=re.I,
    )
    if m_def:
        return define_word(m_def.group(1))

    # 2d. Top news headlines
    if any(p in low for p in ("in the news", "top headlines", "latest news", "news today")):
        m_topic = re.search(r"news\s+(?:about|on|for)\s+([a-zA-Z0-9\s]{2,30})", raw, flags=re.I)
        topic = m_topic.group(1).strip(" ?.") if m_topic else None
        return get_news_headlines(topic=topic)

    # 3. Unit conversion / percentage / arithmetic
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

    # 4. Notes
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

    # 5. Reminders
    m_rem = re.match(r"^remind me(?:\s+to)?\s+(.+)", raw, flags=re.I)
    if m_rem:
        body = m_rem.group(1).strip(" .")
        return add_reminder(body, state_path=state_path)
    if re.search(r"\b(list|show|read|check|get)\s+(?:my\s+)?reminders\b", low):
        return list_reminders(state_path=state_path)
    m_done_rem = re.search(r"\b(?:complete|finish|done)\s+reminder\s+#?(\d+)\b", low)
    if m_done_rem:
        return complete_reminder(int(m_done_rem.group(1)), state_path=state_path)

    # 6. Timers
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

    # 7. Device status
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
