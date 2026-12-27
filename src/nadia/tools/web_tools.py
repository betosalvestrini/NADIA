"""Live lookup and safe computation tools (weather, currency, dict, news, time, calculator)."""

from __future__ import annotations

import ast
import datetime as dt
import math
import operator
import re
import time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from nadia.tools.personal_tools import ToolExecutionResult, _load_state, _save_state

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

_CURRENCY_MAP: dict[str, str] = {
    "$": "USD", "usd": "USD", "dollar": "USD", "dollars": "USD",
    "€": "EUR", "eur": "EUR", "euro": "EUR", "euros": "EUR",
    "£": "GBP", "gbp": "GBP", "pound": "GBP", "pounds": "GBP",
    "¥": "JPY", "jpy": "JPY", "yen": "JPY",
    "cad": "CAD", "aud": "AUD", "chf": "CHF", "mxn": "MXN", "brl": "BRL", "inr": "INR",
}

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


# Lightweight bounded TTL caches (pure stdlib, <10 KB RAM) to avoid redundant HTTP calls.
_GEOCODE_CACHE: dict[str, tuple[float, dict[str, Any] | None]] = {}
_FX_RATES_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_DICT_CACHE: dict[str, tuple[float, dict[str, str]]] = {}
_GEOCODE_TTL_S = 1800.0
_FX_TTL_S = 900.0
_DICT_TTL_S = 1800.0


def clear_web_tool_caches() -> None:
    """Clear bounded in-memory lookup caches for geocoding, FX rates, and dictionary."""
    _GEOCODE_CACHE.clear()
    _FX_RATES_CACHE.clear()
    _DICT_CACHE.clear()


def _ttl_cache_set(cache: dict[str, Any], key: str, value: Any, max_entries: int = 32) -> None:
    if len(cache) >= max_entries and key not in cache:
        oldest_key = min(cache, key=lambda k: cache[k][0])
        cache.pop(oldest_key, None)
    cache[key] = (time.monotonic(), value)


def _geocode_city(location: str, timeout: float = 8.0) -> dict[str, Any] | None:
    cleaned = re.sub(r"[^\w\s,'\-]+", " ", location).strip()
    if not cleaned:
        return None
    cache_key = cleaned.lower()
    cached = _GEOCODE_CACHE.get(cache_key)
    if cached is not None and (time.monotonic() - cached[0]) < _GEOCODE_TTL_S:
        return cached[1]
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        resp = client.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": cleaned, "count": 1, "language": "en", "format": "json"},
        )
        if resp.status_code != 200:
            return None
        results = resp.json().get("results") or []
        found = results[0] if results else None
        _ttl_cache_set(_GEOCODE_CACHE, cache_key, found, max_entries=32)
        return found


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
                        "weather_code,temperature_2m_max,temperature_2m_min,"
                        "precipitation_probability_max,precipitation_sum"
                    ),
                    "forecast_days": 5,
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
        d_times = list(daily.get("time") or [])
        d_codes = list(daily.get("weather_code") or [])
        daily_forecast: list[dict[str, Any]] = []
        for idx in range(min(len(hi_list), len(lo_list), 5)):
            d_str = str(d_times[idx]) if idx < len(d_times) else ""
            day_lbl = d_str
            if d_str:
                try:
                    day_lbl = dt.date.fromisoformat(d_str).strftime("%a")
                except ValueError:
                    day_lbl = d_str
            d_code = int(d_codes[idx]) if idx < len(d_codes) and d_codes[idx] is not None else code
            daily_forecast.append(
                {
                    "date": d_str,
                    "day": day_lbl,
                    "condition": _WMO_CODES.get(d_code, cond),
                    "low_c": round(float(lo_list[idx]), 1),
                    "high_c": round(float(hi_list[idx]), 1),
                    "rain_prob": int(
                        (prob_list[idx] if idx < len(prob_list) else 0) or 0
                    ),
                }
            )
        hi_c = float(hi_list[0])
        lo_c = float(lo_list[0])
        rain_prob_today = int(prob_list[0] or 0)
        rain_mm_today = float(sum_list[0] or 0.0)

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
                "daily_forecast": daily_forecast,
            },
        )
    except Exception as exc:
        return ToolExecutionResult(
            tool="get_weather",
            ok=False,
            summary=f"Weather lookup failed for '{location}': {exc}",
            data={"location": location, "error": str(exc)},
        )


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
        cached = _FX_RATES_CACHE.get(src)
        if cached is not None and (time.monotonic() - cached[0]) < _FX_TTL_S:
            rates = cached[1]
        else:
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                resp = client.get(f"https://open.er-api.com/v6/latest/{src}")
                resp.raise_for_status()
                rates = resp.json().get("rates") or {}
            _ttl_cache_set(_FX_RATES_CACHE, src, rates, max_entries=8)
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
    cached = _DICT_CACHE.get(clean)
    if cached is not None and (time.monotonic() - cached[0]) < _DICT_TTL_S:
        pos = cached[1]["part_of_speech"]
        first_def = cached[1]["definition"]
        return ToolExecutionResult(
            tool="define_word",
            summary=f"{clean} ({pos}): {first_def}",
            data={"word": clean, "part_of_speech": pos, "definition": first_def, "cached": True},
        )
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
        _ttl_cache_set(
            _DICT_CACHE, clean, {"part_of_speech": pos, "definition": first_def}, max_entries=32
        )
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
