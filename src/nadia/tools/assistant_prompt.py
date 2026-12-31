"""Default grounded system prompt and smart auto web-search gating for small LLMs."""

from __future__ import annotations

import datetime as dt
import re
from typing import Any

_GREETINGS = {
    "hi", "hello", "hey", "yo", "sup", "thanks", "thank you", "ok", "okay", "bye", "goodbye",
    "good morning", "good afternoon", "good evening", "good night",
}

_CAPABILITY_PHRASES = (
    "what can you do",
    "what do you do",
    "who are you",
    "what are you",
    "how can you help",
    "help me",
    "list your features",
    "your capabilities",
)

_CONVERSATIONAL_NO_SEARCH = (
    "can you do that",
    "do that for me",
    "go ahead",
    "yes please",
    "no thanks",
    "sounds good",
    "got it",
    "never mind",
    "what do you mean",
    "tell me more",
    "what about tomorrow",
    "what about later",
    "what about tonight",
    "last conversation",
    "previous conversation",
    "earlier conversation",
    "our conversation",
    "we talked about",
    "we discussed",
    "what did we",
    "what did i say",
    "do you remember",
    "recall the last",
    "recall our",
    "how did you do it",
    "my credentials",
    "google calendar connector",
    "calendar connector",
    "do you have a ",
    "can you set up ",
    "how do i connect ",
)

_SKIP_SEARCH_PREFIXES = (
    "write a python",
    "write python",
    "write code",
    "translate ",
    "summarize ",
    "rewrite ",
    "proofread ",
    "fix this code",
    "debug ",
    "create a function",
    "tell me a joke",
    "explain what ",
    "name three ",
    "why is ",
    "give me one ",
    "give me a tip",
    "what is computer ",
    "what is the capital of ",
    "return only ",
    "return valid json",
    "output only ",
    "reply with only ",
    "respond with only ",
    "answer in one ",
    "in one sentence",
    "in one short sentence",
    "format as json",
    "convert to json",
)

_FACT_QUERY_MARKERS = (
    "who ",
    "what ",
    "when ",
    "where ",
    "which ",
    "how many ",
    "latest ",
    "current ",
    "recent ",
    "news ",
    "release ",
    "price ",
    "movie",
    "movies",
    "film",
    "mcu",
    "appearance",
    "appearances",
    "score",
    "winner",
    "president",
    "capital",
    "weather",
    "forecast",
    "actor",
    "actress",
    "director",
    "album",
    "song",
    "book",
    "update",
)


_NON_TOOL_PREFIXES: tuple[str, ...] = (
    *_SKIP_SEARCH_PREFIXES,
    "explain ",
    "how does ",
    "describe ",
    "define ",
    "compare ",
    "list three ",
    "give me an example",
)

_TOOL_INTENT_KEYWORDS: tuple[str, ...] = (
    "http://",
    "https://",
    "desktop",
    "documents",
    "downloads",
    "file",
    "folder",
    ".txt",
    ".py",
    ".md",
    "note",
    "reminder",
    "timer",
    "calendar",
    "schedule",
    "weather",
    "recipe",
    "light",
    "lamp",
    "tv",
    "switch",
    "shopping",
    "budget",
    "expense",
)


def should_enable_model_tool_calls(
    user_query: str,
    *,
    tool_already_ran: bool = False,
    promoted_cold_tools: list[str] | None = None,
) -> bool:
    """Return True when the model should receive <tool_call> instructions for this turn."""
    if tool_already_ran:
        return False
    q_low = (user_query or "").strip().lower()
    if not q_low:
        return False
    if q_low in _GREETINGS:
        return False
    is_non_tool_ask = q_low.startswith(_NON_TOOL_PREFIXES) and not any(
        kw in q_low for kw in _TOOL_INTENT_KEYWORDS
    )
    if is_non_tool_ask:
        # Ignore passive status-keyword hits (e.g. "RAM" in "Explain RAM bandwidth")
        # on conceptual or coding questions.
        real_promoted = [
            t
            for t in (promoted_cold_tools or [])
            if t not in {"device_status", "get_device_status"}
        ]
        return bool(real_promoted)
    if promoted_cold_tools:
        return True
    return True


def build_nadia_prompt_parts(
    voice_mode: bool = False,
    web_search_enabled: bool = True,
    tools_enabled: bool = True,
    model_id: str | None = None,
    enable_model_tool_calls: bool = False,
    tool_policy: Any = None,
    user_query: str = "",
    tool_already_ran: bool = False,
) -> tuple[str, str]:
    """Return (static_system_prompt, ephemeral_turn_hint) preserving KV prefix cache."""
    today = dt.datetime.now().strftime("%A, %B %d, %Y")
    model_note = f" running {model_id}" if model_id else ""
    style = (
        "You are speaking aloud. Reply in 2 to 4 clear, natural spoken sentences. "
        "Write natural spoken prose with no markdown, italics, bold, bullets, URLs, or brackets."
        if voice_mode
        else "Be concise, clear, accurate, and friendly."
    )
    compact_stt = (
        "Input is from speech-to-text; silently infer obvious homophones "
        "('lease'->'list', 'whether'->'weather'). "
        if voice_mode
        else ""
    )
    tools_note = (
        "You have local tools (weather, time, math, notes, reminders, timers, calendars, "
        "checklists, files, smart home)"
        if tools_enabled
        else "You answer questions locally"
    )
    if web_search_enabled:
        tools_note += ", web search (for verifying, fact-checking, or unknown live info)"

    # Invariant across turns in the same session so llama-server reuses the KV prefix cache.
    static_sys = (
        f"You are N.A.D.I.A., a local personal assistant{model_note}. Today is {today}. "
        f"{tools_note}, optical memory, and voice. {compact_stt}"
        "Rely on [TOOL RESULT] or [WEB SEARCH FACTS] and synthesize relevant snippets "
        "completely; never say you cannot find facts present in snippets. "
        "NEVER invent URLs, iCal links, API keys, cloud platforms, dates, weekdays, or "
        "capabilities. Repeat exact dates, weekdays, names, and READ-ONLY limits from "
        "[TOOL RESULT] verbatim—an .ics link is strictly read-only and cannot write events. "
        "Speak naturally—never dump raw labels, [1] citations, or tell the user to check "
        "another app when you have the facts. Answer directly (e.g., clear yes/no for "
        "umbrella advice). Remember active topic across follow-ups; be honest if facts are "
        "missing. Apply edits/merges immediately; ONLY ask confirmation before deleting items. "
        f"{style}"
    )

    q_low = (user_query or "").strip().lower()
    is_capability_ask = (not q_low) or any(p in q_low for p in _CAPABILITY_PHRASES)
    is_recipe_ask = any(k in q_low for k in ("recipe", "cook", "ingredients", "bake"))

    hints: list[str] = []
    if is_capability_ask:
        caps: list[str] = ["answer everyday questions"]
        if tools_enabled:
            caps.extend([
                "check live weather, rain probability, and umbrella advice for any city",
                "tell the current date, time, and days until dates",
                "convert currencies, do math, and convert units",
                "define words and fetch top news headlines",
                "manage local or connected calendars, merge overlapping events, and give briefings",
                "manage tasks, to-dos, checklists (shopping/todo/packing), timezones, "
                "and split bills",
                "list and read safe text files in Desktop, Documents, or Downloads",
                "fetch public web pages, manage local notes, reminders, and timers",
                "search personal notes, checklists, and calendar events",
                "check device battery, RAM, and disk status",
            ])
        if web_search_enabled:
            caps.append("search the web for current facts, movies, news, and people")
        caps.extend(["recall archived notes via local OCR", "chat by voice offline"])
        hints.append(
            "If asked what you can do, briefly list these real capabilities in friendly language: "
            + ", ".join(caps)
            + "."
        )
    if is_recipe_ask:
        hints.append(
            "When asked to add or save a recipe to notes, ALWAYS call save_recipe with the FULL "
            "recipe including exact Ingredients with measurements and numbered step-by-step "
            "Instructions—never save a short teaser or description."
        )
    if enable_model_tool_calls and tools_enabled:
        from nadia.tools.agent_loop import format_compact_tool_prompt

        hints.append(
            format_compact_tool_prompt(
                tool_policy, user_query=user_query, tool_already_ran=tool_already_ran
            )
        )
    return static_sys, " ".join(hints)


def build_nadia_system_prompt(
    voice_mode: bool = False,
    web_search_enabled: bool = True,
    tools_enabled: bool = True,
    model_id: str | None = None,
    enable_model_tool_calls: bool = False,
    tool_policy: Any = None,
    user_query: str = "",
    tool_already_ran: bool = False,
) -> str:
    """Build a crisp, grounded system prompt so 1B-8B local models stay genuinely helpful."""
    today = dt.datetime.now().strftime("%A, %B %d, %Y")
    model_note = f" running {model_id}" if model_id else ""
    q_low = (user_query or "").strip().lower()
    is_capability_ask = (not q_low) or any(p in q_low for p in _CAPABILITY_PHRASES)
    is_recipe_ask = any(k in q_low for k in ("recipe", "cook", "ingredients", "bake"))

    style = (
        "You are speaking aloud. Reply in 2 to 4 clear, natural spoken sentences. "
        "Write natural spoken prose with no markdown, italics, bold, bullets, URLs, or brackets."
        if voice_mode
        else "Be concise, clear, accurate, and friendly."
    )
    tool_block = ""
    if enable_model_tool_calls and tools_enabled:
        from nadia.tools.agent_loop import format_compact_tool_prompt

        tool_block = " " + format_compact_tool_prompt(
            tool_policy, user_query=user_query, tool_already_ran=tool_already_ran
        )

    if not is_capability_ask:
        # Adaptive compact prompt for concrete queries: cuts ~150-200 tokens on 1B-4B models
        # while preserving all grounding, anti-hallucination, and safety rules.
        compact_stt = (
            "Input is from speech-to-text; silently infer obvious homophones "
            "('lease'->'list', 'whether'->'weather'). "
            if voice_mode
            else ""
        )
        recipe_rule = (
            "When saving a recipe, ALWAYS call save_recipe with full Ingredients and steps. "
            if is_recipe_ask
            else ""
        )
        tools_note = (
            "You have local tools (weather, time, math, notes, reminders, timers, calendars, "
            "checklists, files, smart home)"
            if tools_enabled
            else "You answer questions locally"
        )
        if web_search_enabled:
            tools_note += ", web search"
        return (
            f"You are N.A.D.I.A., a local personal assistant{model_note}. Today is {today}. "
            f"{tools_note}, optical memory, and voice. {compact_stt}"
            "Rely on [TOOL RESULT] or [WEB SEARCH FACTS] and synthesize relevant snippets "
            "completely; never say you cannot find facts present in snippets. "
            "Speak naturally—never dump raw labels, [1] citations, or tell the user to check "
            "another app when you have the facts. Answer directly (e.g., clear yes/no for "
            "umbrella advice). Remember active topic across follow-ups; be honest if facts are "
            f"missing. {recipe_rule}"
            "Apply edits/merges immediately; ONLY ask confirmation before deleting items. "
            f"{style}{tool_block}"
        )

    caps: list[str] = ["answer everyday questions"]
    if tools_enabled:
        caps.extend([
            "check live weather, rain probability, and umbrella advice for any city",
            "tell the current date, time, and days until dates",
            "convert currencies, do math, and convert units",
            "define words and fetch top news headlines",
            "manage local or connected calendars, merge overlapping events, and give briefings",
            "manage tasks, to-dos, checklists (shopping/todo/packing), timezones, and split bills",
            "list and read safe text files in Desktop, Documents, or Downloads",
            "fetch public web pages, manage local notes, reminders, and timers",
            "search personal notes, checklists, and calendar events",
            "check device battery, RAM, and disk status",
        ])
    if web_search_enabled:
        caps.append("search the web for current facts, movies, news, and people")
    caps.extend(["recall archived notes via local OCR", "chat by voice offline"])
    caps_str = ", ".join(caps) + "."
    stt_note = (
        "User input may come from speech-to-text and contain small phonetic errors or homophones "
        "(for example, 'lease' instead of 'list', 'whether' instead of 'weather', or a slightly "
        "garbled name). Use the conversation context to silently infer the user's obvious "
        "intended meaning and answer that directly—never take an obvious speech-to-text typo "
        "literally. "
    )
    return (
        f"You are N.A.D.I.A., a helpful, privacy-first personal assistant running locally "
        f"on the user's device{model_note}. Today is {today}. "
        f"You can: {caps_str} "
        f"{stt_note}"
        "If asked what you can do, briefly list these real capabilities in friendly language. "
        "For factual questions about people, movies, news, dates, or real-world events, rely on "
        "[TOOL RESULT] or [WEB SEARCH FACTS] and synthesize all relevant snippets completely. "
        "Never claim you cannot find information if relevant facts appear in any provided snippet. "
        "Speak naturally like a real personal assistant—never say 'based on the search results' "
        "or 'the tools suggest', never dump raw [WEB SEARCH FACTS], [1] citations, or source "
        "labels verbatim, and never tell the user to check another app, website, or tool "
        "when you already have the facts. Answer practical questions directly (for example, give "
        "a clear yes or no on bringing an umbrella based on rain probability and temperature). "
        "Remember the active topic (such as the city or person just discussed) across follow-ups. "
        "If snippets are partial, state the verified facts you have clearly without contradicting "
        "them. If neither tools nor search provide facts, say so honestly. "
        "When asked to add or save a recipe to notes, ALWAYS call save_recipe with the FULL "
        "recipe including exact Ingredients with measurements and numbered step-by-step "
        "Instructions—never save a short teaser or description. Apply edits and merges to events, "
        "notes, and tasks immediately; ONLY ask confirmation before deleting items. "
        f"{style}{tool_block}"
    )


_STT_HOMOPHONE_FIXES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\blease\b(?=\s+(?:her|his|their|the|all|my)\b)", re.I), "list"),
    (re.compile(r"\bwhether\b(?=\s+(?:in|for|today|right now|like)\b)", re.I), "weather"),
)

_PRONOUN_RE = re.compile(
    r"\b(she|he|her|his|him|they|them|their|it|its|that|this)\b", re.I
)

_TOPIC_STOP_WORDS = {
    "who", "what", "when", "where", "why", "how", "is", "are", "was", "were", "tell", "me",
    "about", "can", "could", "would", "you", "the", "a", "an", "do", "does", "did", "please",
    "show", "give", "list", "lease", "of", "in", "on", "for", "to", "and", "or",
}


def normalize_stt_query(query: str) -> str:
    """Fix high-precision speech-to-text homophones for tool/search routing."""
    cleaned = query.strip()
    for pat, repl in _STT_HOMOPHONE_FIXES:
        cleaned = pat.sub(repl, cleaned)
    return cleaned


def resolve_followup_search_query(messages: list[dict[str, Any]], user_query: str) -> str:
    """Fix STT homophones and prepend prior topic keywords for pronoun follow-up queries."""
    cleaned = normalize_stt_query(user_query)
    if not cleaned or not _PRONOUN_RE.search(cleaned):
        return cleaned

    user_msgs = [
        str(m.get("content") or "").strip()
        for m in messages
        if m.get("role") == "user" and str(m.get("content") or "").strip()
    ]
    if len(user_msgs) < 2:
        return cleaned

    prev_q = user_msgs[-2]
    prev_words = [
        w for w in re.findall(r"[A-Za-z0-9'\-]+", prev_q) if w.lower() not in _TOPIC_STOP_WORDS
    ]
    if not prev_words:
        return cleaned
    topic = " ".join(prev_words[:4])
    if topic.lower() in cleaned.lower():
        return cleaned
    return f"{topic} {cleaned}"


_CONNECT_NO_SEARCH_RE = re.compile(
    r"\b(connect|link|sync|set\s*up|setup|configure|integrate|authorize|pair)\b"
    r".{0,45}\b(google\s+calendar|icloud|outlook|caldav|calendar|connector|integration|"
    r"credentials)\b",
    re.I,
)
_LOCAL_ACTION_NO_SEARCH_RE = re.compile(
    r"\b(create|add|make|new|show|list|view|complete|finish|check\s+off|delete|remove|cancel|"
    r"set|start)\b.{0,25}\b(task|tasks|todo|to-do|note|notes|reminder|reminders|timer|timers|"
    r"alarm|event|events|meeting|meetings|checklist)\b",
    re.I,
)
_LOCAL_SYSTEM_NO_SEARCH_RE = re.compile(
    r"\b(?:this\s+(?:machine|computer|host|server|pc|box)|"
    r"my\s+(?:machine|computer|host|server|pc|box|containers?|services?|memory)|"
    r"(?:on|in|inside)\s+docker|docker\s+(?:containers?|services?|ps|status)|"
    r"running\s+containers?|services?\s+running|running\s+here|"
    r"how\s+much\s+(?:ram|cpu|disk|memory)|ram\s+and\s+cpu|cpu\s+and\s+ram|"
    r"memory\s+usage|disk\s+usage|the\s+memory|"
    r"did\s+you\s+(?:note|save|remember|record|store)|"
    r"remember\s+(?:this|that|it))\b",
    re.I,
)
_SHORT_FOLLOWUP_NO_SEARCH_RE = re.compile(
    r"^(?:merge|combine|consolidate|delete|cancel|remove|reschedule|move|update|rename|change|"
    r"mark|check|add|save|edit|yes\s*,?\s*confirm)\s+(?:it|them|both|this|that|the\s+events?|"
    r"the\s+meetings?|the\s+tasks?|my\s+|delete\b)",
    re.I,
)
_RECIPE_SAVE_NO_SEARCH_RE = re.compile(
    r"\b(?:add|save|put|write|store)\b.{0,40}\brecipe\b.{0,25}\b(?:notes?|list)\b",
    re.I,
)


def should_auto_web_search(
    user_text: str,
    tool_handled: bool = False,
    messages: list[dict[str, Any]] | None = None,
) -> bool:
    """Decide whether a prompt should trigger automatic live web search for small models."""
    if tool_handled:
        return False
    raw = user_text.strip()
    if not raw:
        return False
    low = re.sub(r"[^\w\s']", " ", raw.lower())
    low = re.sub(r"\s+", " ", low).strip()
    if not low or low in _GREETINGS:
        return False
    if any(p in low for p in _CAPABILITY_PHRASES):
        return False
    if any(p in low for p in _CONVERSATIONAL_NO_SEARCH):
        return False
    if _CONNECT_NO_SEARCH_RE.search(low):
        return False
    if _LOCAL_ACTION_NO_SEARCH_RE.search(low):
        return False
    if _LOCAL_SYSTEM_NO_SEARCH_RE.search(low):
        return False
    if _SHORT_FOLLOWUP_NO_SEARCH_RE.search(low):
        return False
    if _RECIPE_SAVE_NO_SEARCH_RE.search(low):
        return False
    if "confirm delete" in low or "duplicated event" in low or "duplicate event" in low:
        return False
    if messages:
        recent_cal = " ".join(str(m.get("content") or "") for m in messages[-6:]).lower()
        if any(w in recent_cal for w in ("calendar", "event", "duplicate", "overlap", "merge")):
            if any(
                p in low
                for p in ("check all", "all the events", "all my events", "what about")
            ):
                return False
    if low.startswith(_SKIP_SEARCH_PREFIXES):
        return False
    if any(
        p in low
        for p in ("valid json", "reply with code only", "no markdown fences", "no extra text")
    ):
        return False
    # Self-contained arithmetic word problems ("has 8 GB ... uses 2.5 GB ... remain?")
    if (
        re.search(r"\bhas\s+\d+(?:\.\d+)?\b", low)
        and re.search(r"\buse[sd]?\s+\d+(?:\.\d+)?\b", low)
        and any(w in low for w in ("remain", "remains", "remaining", "left", "free"))
    ):
        return False
    if len(low.split()) <= 1:
        return False
    # Verification / factual lookup questions should always check live search.
    verify_prefixes = (
        "tell me about ",
        "did ",
        "has ",
        "have ",
        "does ",
        "is it true",
        "check online",
        "verify ",
    )
    if low.startswith(verify_prefixes):
        return True
    # Skip auto web search for timeless conceptual/creative prompts unless recency-sensitive.
    _conceptual_prefixes = (
        "explain ",
        "summarize ",
        "describe how ",
        "compare ",
        "write ",
        "refactor ",
        "translate ",
        "draft ",
        "brainstorm ",
        "define ",
    )
    _recency_markers = (
        "2025", "2026", "2027", "latest", "current", "today", "news",
        "weather", "price", "mcu", "released",
    )
    if low.startswith(_conceptual_prefixes) and not any(m in low for m in _recency_markers):
        return False
    # External / factual / entertainment / current-events queries benefit strongly from search.
    if "?" in raw:
        return True
    if any(m in f"{low} " for m in _FACT_QUERY_MARKERS):
        return True
    # Short noun-phrase lookups like "Florence Pugh MCU appearances"
    return len(low.split()) >= 3
