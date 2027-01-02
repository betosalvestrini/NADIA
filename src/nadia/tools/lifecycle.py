"""Hot/Cold lazy-loaded tool lifecycle manager for minimal RAM and prompt-token footprint.

- HOT tools (4 core tools): always available in the compact system prompt (~45 tokens).
- COLD tools (27 specialized tools): zero startup import cost and zero prompt tokens until
  promoted by query keywords or explicitly called; unloaded automatically after idle TTL
  (or immediately via `unload_all_cold()` / `POST /nadia/tools/unload`).
- SUBPROCESS residency tools (e.g., `recall_archived_context` OCR): spawn an isolated
  worker per call and release all memory immediately on exit.
"""

from __future__ import annotations

import gc
import importlib
import re
import time
from collections.abc import Callable
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field

from nadia.tools.personal_tools import ToolExecutionResult
from nadia.tools.sandbox_tools import ToolPolicy, ToolRiskTier


class ToolTemperature(str, Enum):
    """Lifecycle tier governing prompt inclusion and memory retention."""

    HOT = "hot"
    COLD = "cold"


class ToolResidency(str, Enum):
    """Execution isolation mode for a registered tool."""

    IN_PROCESS = "in_process"
    SUBPROCESS = "subprocess"


class LazyToolSpec(BaseModel):
    """Metadata descriptor for a lazily imported hot or cold tool."""

    name: str
    risk_tier: ToolRiskTier
    temperature: ToolTemperature
    residency: ToolResidency = ToolResidency.IN_PROCESS
    module_path: str
    attr_name: str
    signature: str
    description: str
    keywords: list[str] = Field(default_factory=list)
    idle_ttl_s: float = Field(default=120.0, gt=0.0)


def _wrap_web_search(query: str, max_results: int = 4) -> ToolExecutionResult:
    from nadia.tools.web_search import format_search_context, search_web_live

    hits = search_web_live(query, max_results=max(1, min(int(max_results), 6)))
    summary = format_search_context(query, hits, voice_mode=False)
    return ToolExecutionResult(
        tool="web_search",
        ok=bool(hits),
        summary=summary,
        data={"query": query, "count": len(hits), "sources": [h.model_dump() for h in hits]},
    )


def _wrap_optical_recall(query: str, limit: int = 2) -> ToolExecutionResult:
    """Zero-residency subprocess OCR recall over archived conversation PNG pages."""
    from nadia_vision import OpticalMemoryIndex, SubprocessOcrWorker

    idx = OpticalMemoryIndex()
    worker = SubprocessOcrWorker(engine="auto")
    pairs = idx.recall_with_ocr(query, worker=worker, limit=max(1, min(int(limit), 3)))
    if not pairs:
        return ToolExecutionResult(
            tool="recall_archived_context",
            ok=False,
            summary=f"No archived optical memory pages matched '{query}'.",
            data={"query": query, "pages": []},
        )
    snippets: list[str] = []
    for page, rec in pairs:
        txt = rec.extracted_text.strip() if (rec is not None and rec.extracted_text.strip()) else ""
        snippets.append(f"[{page.page_id}] {txt or page.summary}")
    return ToolExecutionResult(
        tool="recall_archived_context",
        summary="\n".join(snippets),
        data={"query": query, "count": len(pairs)},
    )


def build_default_tool_specs() -> list[LazyToolSpec]:
    """Build the 4 HOT + 15 COLD tool catalog (zero heavy modules imported at startup)."""
    return [
        # --- HOT core tools (always in compact prompt) ---
        LazyToolSpec(
            name="web_search",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.HOT,
            module_path="nadia.tools.lifecycle",
            attr_name="_wrap_web_search",
            signature="web_search(query: str)",
            description="Search the live web for facts, news, people, or movies.",
        ),
        LazyToolSpec(
            name="get_weather",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.HOT,
            module_path="nadia.tools.web_tools",
            attr_name="get_weather",
            signature="get_weather(location: str)",
            description="Live weather, rain probability, umbrella advice & tomorrow forecast.",
        ),
        LazyToolSpec(
            name="calculate",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.HOT,
            module_path="nadia.tools.web_tools",
            attr_name="calculate",
            signature="calculate(expression: str)",
            description="Evaluate math, percentages, and unit conversions safely.",
        ),
        LazyToolSpec(
            name="get_current_datetime",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.HOT,
            module_path="nadia.tools.web_tools",
            attr_name="get_current_datetime",
            signature="get_current_datetime(location: str | None = None)",
            description="Current local or world city date and time.",
        ),
        # --- COLD tools (lazy-loaded & promoted only when relevant) ---
        LazyToolSpec(
            name="list_files",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.sandbox_tools",
            attr_name="list_files",
            signature="list_files(folder: str = 'Downloads', pattern: str = '*')",
            description="List non-sensitive files in Desktop, Documents, or Downloads.",
            keywords=["file", "files", "folder", "directory", "downloads", "documents", "desktop"],
        ),
        LazyToolSpec(
            name="read_text_file",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.sandbox_tools",
            attr_name="read_text_file",
            signature="read_text_file(path: str)",
            description="Read a safe plain-text file inside allowed folders (max 4 KB).",
            keywords=[
                "read", "file", ".txt", ".md", ".json", ".csv", ".py", "path", "ssh", "id_rsa",
            ],
        ),
        LazyToolSpec(
            name="fetch_webpage",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.sandbox_tools",
            attr_name="fetch_webpage",
            signature="fetch_webpage(url: str)",
            description="Read clean text from a public HTTP(S) URL (SSRF-guarded).",
            keywords=["http://", "https://", "url", "webpage", "website", "fetch", "link"],
        ),
        LazyToolSpec(
            name="open_url",
            risk_tier=ToolRiskTier.SIDE_EFFECT,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.sandbox_tools",
            attr_name="open_url",
            signature="open_url(url: str)",
            description="Open a public URL in the browser (requires --allow-side-effects).",
            keywords=["open ", "browser", "launch url", "http://", "https://"],
        ),
        LazyToolSpec(
            name="convert_currency",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.web_tools",
            attr_name="convert_currency",
            signature="convert_currency(amount: float, src: str, dst: str)",
            description="Convert currencies using live exchange rates.",
            keywords=[
                "usd", "eur", "gbp", "jpy", "cad", "currency", "dollar", "euro", "pound", "yen",
            ],
        ),
        LazyToolSpec(
            name="define_word",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.web_tools",
            attr_name="define_word",
            signature="define_word(word: str)",
            description="Look up concise English dictionary definitions.",
            keywords=["define", "definition", "meaning", "dictionary", "mean"],
        ),
        LazyToolSpec(
            name="get_news_headlines",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.web_tools",
            attr_name="get_news_headlines",
            signature="get_news_headlines(topic: str | None = None)",
            description="Fetch top live news headlines (Google News RSS).",
            keywords=["news", "headline", "headlines", "latest"],
        ),
        LazyToolSpec(
            name="days_until",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.web_tools",
            attr_name="days_until",
            signature="days_until(target_desc: str)",
            description="Offline calendar day countdown (tomorrow, Christmas, YYYY-MM-DD).",
            keywords=["days until", "tomorrow", "christmas", "new year", "countdown"],
        ),
        LazyToolSpec(
            name="add_note",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="add_note",
            signature="add_note(text: str)",
            description="Save a persistent local note.",
            keywords=["note", "notes", "write down", "jot down", "remember"],
        ),
        LazyToolSpec(
            name="list_notes",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="list_notes",
            signature="list_notes()",
            description="List saved local notes.",
            keywords=["note", "notes"],
        ),
        LazyToolSpec(
            name="delete_note",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="delete_note",
            signature="delete_note(note_id: int)",
            description="Delete a saved local note by ID.",
            keywords=["delete note", "remove note", "note"],
        ),
        LazyToolSpec(
            name="add_reminder",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="add_reminder",
            signature="add_reminder(text: str, when: str = '')",
            description="Save a persistent local reminder.",
            keywords=["remind", "reminder", "reminders"],
        ),
        LazyToolSpec(
            name="list_reminders",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="list_reminders",
            signature="list_reminders()",
            description="List active local reminders.",
            keywords=["remind", "reminder", "reminders"],
        ),
        LazyToolSpec(
            name="complete_reminder",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="complete_reminder",
            signature="complete_reminder(reminder_id: int)",
            description="Mark a reminder completed by ID.",
            keywords=["complete reminder", "finish reminder", "reminder"],
        ),
        LazyToolSpec(
            name="set_timer",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="set_timer",
            signature="set_timer(duration_seconds: float, label: str = '')",
            description="Start a persistent countdown timer.",
            keywords=["timer", "timers", "alarm", "minutes", "seconds"],
        ),
        LazyToolSpec(
            name="list_timers",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="list_timers",
            signature="list_timers()",
            description="List active timers and remaining time.",
            keywords=["timer", "timers"],
        ),
        LazyToolSpec(
            name="get_device_status",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="get_device_status",
            signature="get_device_status()",
            description="Inspect host battery, free RAM, and free disk space.",
            keywords=["battery", "ram", "disk", "memory", "storage", "device status"],
        ),
        LazyToolSpec(
            name="recall_archived_context",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            residency=ToolResidency.SUBPROCESS,
            module_path="nadia.tools.lifecycle",
            attr_name="_wrap_optical_recall",
            signature="recall_archived_context(query: str)",
            description="Zero-residency subprocess OCR recall over archived conversation PNGs.",
            keywords=[
                "archive", "archived", "ocr", "screenshot", "previous session",
                "earlier conversation", "optical recall",
            ],
            idle_ttl_s=60.0,
        ),
        # --- Phase 4.6 COLD tools: Multi-provider Calendar & Day-to-Day Skills ---
        LazyToolSpec(
            name="list_calendar_events",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.calendar_tools",
            attr_name="list_calendar_events",
            signature="list_calendar_events(range_desc: str = 'today', calendar: str = 'all')",
            description="List events across local, ICS, Google Calendar, and CalDAV.",
            keywords=["calendar", "schedule", "meeting", "meetings", "event", "events"],
            idle_ttl_s=120.0,
        ),
        LazyToolSpec(
            name="create_calendar_event",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.calendar_tools",
            attr_name="create_calendar_event",
            signature=(
                "create_calendar_event(title: str, start: str, "
                "duration_minutes: int = 60, calendar: str = 'local')"
            ),
            description="Schedule an event (remote Google/CalDAV requires --allow-side-effects).",
            keywords=["calendar", "schedule", "book", "meeting", "event", "appointment"],
            idle_ttl_s=120.0,
        ),
        LazyToolSpec(
            name="delete_calendar_event",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.calendar_tools",
            attr_name="delete_calendar_event",
            signature="delete_calendar_event(event_id: str, calendar: str = 'local')",
            description="Delete an event (remote Google/CalDAV requires --allow-side-effects).",
            keywords=["cancel", "delete event", "remove event", "calendar"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="find_free_slots",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.calendar_tools",
            attr_name="find_free_slots",
            signature="find_free_slots(date_desc: str = 'today', duration_minutes: int = 30)",
            description="Find open working-hours time windows across connected calendars.",
            keywords=["free slot", "free slots", "when am i free", "available", "availability"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="manage_checklist",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.daily_skills",
            attr_name="manage_checklist",
            signature=(
                "manage_checklist(action: str = 'list', list_name: str = 'todo', "
                "item: str = '', new_text: str = '')"
            ),
            description="Manage tasks, todo, shopping, or packing checklists locally.",
            keywords=[
                "checklist", "shopping list", "todo list", "to-do", "packing list",
                "task", "tasks", "todo", "edit task", "update task", "list",
            ],
            idle_ttl_s=120.0,
        ),
        LazyToolSpec(
            name="convert_timezone",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.daily_skills",
            attr_name="convert_timezone",
            signature="convert_timezone(time_str: str, from_tz: str, to_tz: str)",
            description="Offline time conversion between cities and timezones.",
            keywords=["timezone", "time zone", "time in", "est", "pst", "cet", "gmt", "jst", "utc"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="split_bill",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.daily_skills",
            attr_name="split_bill",
            signature="split_bill(total: float, people: int, tip_percent: float = 0.0)",
            description="Split a bill evenly with optional tip percentage.",
            keywords=["split", "bill", "tip", "each", "people"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="morning_briefing",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.daily_skills",
            attr_name="morning_briefing",
            signature="morning_briefing(location: str | None = None)",
            description="Daily digest of weather, calendar events, reminders & checklists.",
            keywords=["briefing", "morning briefing", "daily briefing", "my day"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="search_personal_memory",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.daily_skills",
            attr_name="search_personal_memory",
            signature="search_personal_memory(query: str)",
            description="Search across local notes, reminders, checklists & calendar events.",
            keywords=["search my notes", "search my calendar", "personal memory", "find anything"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="integration_setup_guide",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.daily_skills",
            attr_name="integration_setup_guide",
            signature="integration_setup_guide(service: str = 'all')",
            description="Step-by-step setup guide for Google Calendar, ICS, CalDAV, voice & OCR.",
            keywords=[
                "connector", "integration", "integrations", "google calendar", "icloud",
                "caldav", "set up", "connect", "credentials", "oauth",
            ],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="discover_and_draft_connector",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.connectors.discovery",
            attr_name="discover_and_draft_connector_tool",
            signature="discover_and_draft_connector(service: str, base_url: str = '')",
            description=(
                "Search all API endpoints of a self-hosted service (sure.am, Firefly III, "
                "Mealie, n8n...), probe live routes & save a disabled read-only draft."
            ),
            keywords=[
                "integrate my service", "integrate service", "create a connector",
                "add service", "self-hosted", "sure.am", "firefly", "mealie", "n8n",
                "openapi", "swagger", "discover endpoints",
            ],
            idle_ttl_s=90.0,
        ),
        # --- Phase 5 COLD tools: Smart Home, LAN Discovery, Recipes Hub & Budgeting ---
        LazyToolSpec(
            name="ha_list_entities",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.homeassistant_tools",
            attr_name="ha_list_entities",
            signature="ha_list_entities(domain: str = '')",
            description="List Home Assistant smart home entities (optional domain filter).",
            keywords=[
                "home assistant", "homeassistant", "smart home", "lights", "light",
                "lamp", "sensors", "entities",
            ],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="ha_get_state",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.homeassistant_tools",
            attr_name="ha_get_state",
            signature="ha_get_state(entity_id: str)",
            description="Check the current state of a Home Assistant entity.",
            keywords=["home assistant", "light state", "thermostat", "sensor"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="ha_call_service",
            risk_tier=ToolRiskTier.SIDE_EFFECT,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.homeassistant_tools",
            attr_name="ha_call_service",
            signature=(
                "ha_call_service(domain: str, service: str, entity_id: str, data_json: str = '')"
            ),
            description="Control a Home Assistant entity (requires opt-in & lock/alarm confirm).",
            keywords=[
                "turn on", "turn off", "lights", "light", "lamp", "bulb",
                "switch", "plug", "home assistant", "homeassistant", "scene", "climate",
            ],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="discover_lan_services",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.lan_discovery",
            attr_name="discover_lan_services_tool",
            signature="discover_lan_services(subnet_host: str = '')",
            description="Scan bounded local LAN for self-hosted services (HA, Jellyfin, Sure...).",
            keywords=["scan lan", "discover services", "self-hosted", "network scan", "homelab"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="list_recipes",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.household_tools",
            attr_name="list_recipes_tool",
            signature="list_recipes()",
            description="List structured household recipes with ingredients and servings.",
            keywords=["recipes", "recipe book", "dinner ideas", "list recipes"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="scale_recipe",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.household_tools",
            attr_name="scale_recipe_tool",
            signature="scale_recipe(recipe_ref: str, target_servings: int)",
            description="Scale a saved recipe's ingredient quantities to target servings.",
            keywords=["scale recipe", "servings", "double recipe", "half recipe"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="add_recipe_to_shopping_list",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.household_tools",
            attr_name="add_recipe_to_shopping_list",
            signature="add_recipe_to_shopping_list(recipe_ref: str, servings: int = 0)",
            description="Add a recipe's ingredients to the local shopping checklist.",
            keywords=["recipe to shopping", "ingredients to list", "buy ingredients"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="add_expense",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.household_tools",
            attr_name="add_expense_tool",
            signature=(
                "add_expense(amount: float, category: str = 'general', "
                "description: str = '', recurring: bool = False)"
            ),
            description="Record a household expense or recurring bill in the local budget ledger.",
            keywords=["expense", "spent", "budget", "bill", "groceries cost", "track spending"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="budget_summary",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.household_tools",
            attr_name="budget_summary_tool",
            signature="budget_summary(month: str = '')",
            description="Show monthly household spending totals by category and recurring bills.",
            keywords=["budget summary", "spending", "monthly expenses", "how much spent"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="connect_calendar_from_chat",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.daily_skills",
            attr_name="connect_calendar_from_chat",
            signature="connect_calendar_from_chat(url: str, name: str = '')",
            description="Connect an ICS calendar feed URL directly from chat.",
            keywords=[".ics", "ical", "basic.ics", "calendar.google.com/calendar/ical"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="merge_calendar_events",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.calendar_tools",
            attr_name="merge_calendar_events",
            signature="merge_calendar_events(date_desc: str = 'upcoming', title: str = '')",
            description="Merge overlapping local calendar events into a single event.",
            keywords=["merge", "combine", "conflict", "overlap", "duplicate event"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="update_calendar_event",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.calendar_tools",
            attr_name="update_calendar_event",
            signature=(
                "update_calendar_event(event_id: str, title: str = '', start: str = '', "
                "duration_minutes: int | None = None)"
            ),
            description="Reschedule, rename, or update a local calendar event.",
            keywords=["reschedule", "move event", "rename event", "update event", "change event"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="cancel_timer",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="cancel_timer",
            signature="cancel_timer(timer_id: int)",
            description="Cancel or delete an active countdown timer by ID.",
            keywords=["cancel timer", "delete timer", "stop timer", "remove timer"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="random_pick",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.daily_skills",
            attr_name="random_pick",
            signature="random_pick(mode: str = 'coin', choices: str = '', sides: int = 6)",
            description="Flip a coin, roll a die, or randomly choose from options.",
            keywords=[
                "flip a coin", "toss a coin", "roll a dice", "roll a die", "pick between", "random",
            ],
            idle_ttl_s=60.0,
        ),
        LazyToolSpec(
            name="save_recipe",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.daily_skills",
            attr_name="save_recipe",
            signature=(
                "save_recipe(title: str, ingredients: str, instructions: str, prep_time: str = '')"
            ),
            description="Save a complete recipe with ingredients and instructions as a note.",
            keywords=["recipe", "recipes", "ingredients", "bake", "cook"],
            idle_ttl_s=120.0,
        ),
        LazyToolSpec(
            name="update_note",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="update_note",
            signature="update_note(note_ref: str, new_text: str)",
            description="Edit or update an existing local note by ID or keyword.",
            keywords=["edit note", "update note", "change note", "modify note", "note"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="update_reminder",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.personal_tools",
            attr_name="update_reminder",
            signature="update_reminder(reminder_ref: str, text: str = '', when: str = '')",
            description="Edit or update an existing reminder by ID or keyword.",
            keywords=["edit reminder", "update reminder", "change reminder", "reminder"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="search_local_docs",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.rag_tools",
            attr_name="search_local_docs",
            signature="search_local_docs(query: str, limit: int = 4, collection: str = '')",
            description="Search indexed local PDF/MD/TXT/CSV/DOCX files via SQLite FTS5 BM25.",
            keywords=[
                "document",
                "documents",
                "pdf",
                "manual",
                "invoice",
                "contract",
                "indexed doc",
                "uploaded file",
                "my docs",
                "search docs",
                "spreadsheet",
                "csv",
                "docx",
            ],
            idle_ttl_s=120.0,
        ),
        LazyToolSpec(
            name="list_local_docs",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.rag_tools",
            attr_name="list_local_docs",
            signature="list_local_docs()",
            description="List documents indexed in the local zero-RAM SQLite FTS5 store.",
            keywords=["list docs", "my docs", "indexed documents", "uploaded files"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="index_local_doc",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.rag_tools",
            attr_name="index_local_doc",
            signature="index_local_doc(path: str, collection: str = 'default')",
            description="Index a sandboxed local document or image into SQLite FTS5 RAG.",
            keywords=["index document", "index file", "add pdf", "ingest doc", "index doc"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="list_agent_personas",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="list_agent_personas",
            signature="list_agent_personas()",
            description="List independent persona agents configured locally.",
            keywords=["list agents", "my agents", "persona agents", "show agents"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="create_agent_persona",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="create_agent_persona",
            signature=(
                "create_agent_persona(agent_id: str, name: str, system_prompt: str, "
                "allowed_tools: str = '', allow_writes: bool = False, confirm: bool = False)"
            ),
            description="Create a lightweight least-privilege persona agent manifest.",
            keywords=["create agent", "new agent", "new persona", "create persona", "make agent"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="update_agent_persona",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="update_agent_persona",
            signature=(
                "update_agent_persona(agent_id: str, system_prompt: str = '', name: str = '')"
            ),
            description="Update an existing persona agent manifest.",
            keywords=["update agent", "edit agent", "modify persona", "change agent"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="delete_agent_persona",
            risk_tier=ToolRiskTier.SIDE_EFFECT,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="delete_agent_persona",
            signature="delete_agent_persona(agent_id: str, confirm: bool = False)",
            description="Delete a persona agent manifest (requires confirmation).",
            keywords=["delete agent", "remove agent", "delete persona"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="list_prebuilt_agents",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="list_prebuilt_agents_tool",
            signature="list_prebuilt_agents(group: str = '')",
            description="List the 17 opt-in pre-built specialist persona agents.",
            keywords=[
                "prebuilt agent",
                "pre-built agent",
                "specialist catalog",
                "available agents",
                "available specialists",
                "built-in agents",
            ],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="install_prebuilt_agent",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="install_prebuilt_agent_tool",
            signature=(
                "install_prebuilt_agent(agent_id: str, include_side_agents: bool = True)"
            ),
            description=(
                "Enable an opt-in pre-built specialist agent (e.g. docker-expert, "
                "cooking-expert, journalist-factcheck, coding-teacher)."
            ),
            keywords=[
                "enable specialist",
                "install specialist",
                "enable cooking",
                "enable docker expert",
                "enable journalist",
                "enable teacher",
                "add specialist",
                "turn on agent",
            ],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="delegate_agent_task",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="delegate_agent_task",
            signature="delegate_agent_task(agent_id: str, task: str, title: str = '')",
            description=(
                "Hand off a background autonomous task to an enabled specialist agent "
                "(accepts agent ID or nickname like scout, docky, pebble, byte)."
            ),
            keywords=[
                "hand off",
                "handoff",
                "delegate",
                "background task",
                "ask scout",
                "ask docky",
                "ask pebble",
                "ask byte",
                "ask quill",
                "run agent",
                "have the research agent",
                "in the background",
            ],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="list_agent_tasks",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="list_agent_tasks_tool",
            signature="list_agent_tasks(status: str = 'all', limit: int = 10)",
            description="List background persona agent tasks and their status.",
            keywords=["agent tasks", "background tasks", "task status", "running tasks"],
            idle_ttl_s=60.0,
        ),
        LazyToolSpec(
            name="get_agent_task_result",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="get_agent_task_result_tool",
            signature="get_agent_task_result(task_id: str)",
            description="Read status, summary, and artifact links for a background agent task.",
            keywords=["task result", "check task", "background result"],
            idle_ttl_s=60.0,
        ),
        LazyToolSpec(
            name="cancel_agent_task",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="cancel_agent_task_tool",
            signature="cancel_agent_task(task_id: str)",
            description="Cancel a queued or running background agent task.",
            keywords=["cancel task", "stop task", "abort task"],
            idle_ttl_s=60.0,
        ),
        LazyToolSpec(
            name="schedule_agent_task",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="schedule_agent_task_tool",
            signature=(
                "schedule_agent_task(agent_id: str, schedule_id: str, "
                "schedule: str, prompt: str, label: str = '')"
            ),
            description=(
                "Attach a recurring routine (every:SECONDS, daily:HH:MM, weekly:mon:HH:MM) "
                "to a persona agent."
            ),
            keywords=["schedule agent", "recurring task", "daily routine", "every day"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="list_agent_schedules",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="list_agent_schedules_tool",
            signature="list_agent_schedules()",
            description="List recurring schedules configured across persona agents.",
            keywords=["agent schedules", "list schedules", "scheduled routines"],
            idle_ttl_s=60.0,
        ),
        LazyToolSpec(
            name="remove_agent_schedule",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.agent_creator_tools",
            attr_name="remove_agent_schedule_tool",
            signature="remove_agent_schedule(agent_id: str, schedule_id: str)",
            description="Remove a recurring schedule from a persona agent.",
            keywords=["remove schedule", "delete schedule"],
            idle_ttl_s=60.0,
        ),
        LazyToolSpec(
            name="save_research_report",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.artifact_tools",
            attr_name="save_research_report",
            signature=(
                "save_research_report(title: str, summary: str, sections_markdown: str = '', "
                "sources: str = '', open_questions: str = '')"
            ),
            description="Save a structured, cited Markdown research report artifact.",
            keywords=[
                "research report",
                "save report",
                "generate report",
                "write report",
                "report",
            ],
            idle_ttl_s=120.0,
        ),
        LazyToolSpec(
            name="save_agent_artifact",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.artifact_tools",
            attr_name="save_agent_artifact",
            signature=(
                "save_agent_artifact(title: str, content: str, kind: str = 'markdown', "
                "filename: str = '')"
            ),
            description=(
                "Save a durable code, YAML, JSON, Markdown, or text artifact "
                "to ~/.nadia/agent_artifacts/."
            ),
            keywords=["save artifact", "save file", "save code", "save draft", "artifact"],
            idle_ttl_s=120.0,
        ),
        LazyToolSpec(
            name="list_agent_artifacts",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.artifact_tools",
            attr_name="list_agent_artifacts",
            signature="list_agent_artifacts(agent_id: str = '', kind: str = '', limit: int = 20)",
            description="List saved agent research reports and generated artifacts.",
            keywords=["list artifacts", "saved reports", "my reports", "agent artifacts"],
            idle_ttl_s=60.0,
        ),
        LazyToolSpec(
            name="read_agent_artifact",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.artifact_tools",
            attr_name="read_agent_artifact",
            signature="read_agent_artifact(artifact_id: str, max_chars: int = 4000)",
            description="Read the contents of a saved agent report or artifact by ID.",
            keywords=["read report", "read artifact", "open report"],
            idle_ttl_s=60.0,
        ),
        LazyToolSpec(
            name="docker_list_catalog",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.docker_tools",
            attr_name="docker_list_catalog",
            signature="docker_list_catalog()",
            description="List curated self-hosted Docker services with host RAM fit.",
            keywords=["docker catalog", "self-hosted", "self hosted", "docker services"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="docker_explain_service",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.docker_tools",
            attr_name="docker_explain_service",
            signature="docker_explain_service(service_id: str)",
            description="Explain what a Docker service does, RAM fit, and manual setup steps.",
            keywords=["explain docker", "what does mealie", "setup docker", "docker service"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="docker_draft_compose",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.docker_tools",
            attr_name="docker_draft_compose",
            signature="docker_draft_compose(service_id: str, bind_host: str = '127.0.0.1')",
            description="Draft a safe pinned-tag, loopback-bound docker-compose.yml.",
            keywords=["draft compose", "docker compose", "deploy docker", "install docker service"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="docker_manage_service",
            risk_tier=ToolRiskTier.SIDE_EFFECT,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.docker_tools",
            attr_name="docker_manage_service",
            signature="docker_manage_service(action: str, target: str, confirm: bool = False)",
            description="Start/stop/restart/up/down Docker services (confirmation required).",
            keywords=["start container", "stop container", "restart container", "docker up"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="docker_list_containers",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.docker_tools",
            attr_name="docker_list_containers",
            signature="docker_list_containers()",
            description="List running/stopped Docker containers with CPU/RAM usage.",
            keywords=[
                "docker status",
                "running containers",
                "list containers",
                "docker ps",
                "on docker",
                "in docker",
                "running on docker",
                "docker running",
                "services running",
                "what services",
                "list services",
                "running here",
                "containers",
            ],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="docker_network_exposure_guide",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.docker_tools",
            attr_name="docker_network_exposure_guide",
            signature="docker_network_exposure_guide(service_id: str, port: int = 0)",
            description="Safe LAN, HTTPS reverse-proxy, and Tailscale/WireGuard exposure advice.",
            keywords=["expose docker", "expose service", "tailscale", "reverse proxy", "caddy"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="remember_user_preference",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.memory_learn_tools",
            attr_name="remember_user_preference",
            signature="remember_user_preference(text: str, kind: str = 'preference')",
            description="Save a durable user preference or fact locally.",
            keywords=["remember that", "remember my", "save preference", "i prefer"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="save_workflow_procedure",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.memory_learn_tools",
            attr_name="save_workflow_procedure",
            signature="save_workflow_procedure(text: str)",
            description="Save a repeatable user workflow procedure for future recall.",
            keywords=["remember this workflow", "save workflow", "my routine"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="add_correction_alias",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.memory_learn_tools",
            attr_name="add_correction_alias",
            signature=(
                "add_correction_alias(trigger_phrase: str, replacement: str, "
                "rule_type: str = 'entity_alias')"
            ),
            description="Save a deterministic alias, tool default, or style override.",
            keywords=["alias", "means ", "always use", "call it"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="list_learned_memories",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.memory_learn_tools",
            attr_name="list_learned_memories",
            signature="list_learned_memories()",
            description="List saved preferences, facts, procedures, and alias rules.",
            keywords=["what do you remember", "learned memory", "my preferences", "know about me"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="forget_user_memory",
            risk_tier=ToolRiskTier.SIDE_EFFECT,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.memory_learn_tools",
            attr_name="forget_user_memory",
            signature="forget_user_memory(memory_id: str)",
            description="Delete a saved user memory by ID.",
            keywords=["forget memory", "forget that", "delete memory"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="ask_user_question",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.a2ui_tools",
            attr_name="ask_user_question",
            signature=(
                "ask_user_question(question: str, options: list[str], "
                "title: str = 'Quick question')"
            ),
            description="Show an interactive multiple-choice A2UI question card inside chat.",
            keywords=["ask me", "give me choices", "multiple choice", "poll"],
            idle_ttl_s=60.0,
        ),
        LazyToolSpec(
            name="show_setup_options",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.a2ui_tools",
            attr_name="show_setup_options",
            signature="show_setup_options()",
            description="Show Mochi's guided 1-click A2UI setup card inside chat.",
            keywords=["show setup", "help me set up", "setup options", "configure nadia"],
            idle_ttl_s=60.0,
        ),
        LazyToolSpec(
            name="ask_nadia_handbook",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.self_help_tools",
            attr_name="ask_nadia_handbook",
            signature="ask_nadia_handbook(query: str)",
            description="Search N.A.D.I.A.'s bundled offline handbook.",
            keywords=["nadia handbook", "how does nadia", "about nadia", "serve-only"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="cross_check_claim",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.frontier.citations",
            attr_name="cross_check_claim_tool",
            signature="cross_check_claim(claim: str, max_sources: int = 5)",
            description="Cross-check a claim across multiple independent web sources.",
            keywords=["fact check", "cross check", "is it true", "misleading", "verify news"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="create_custom_tool",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.builder_tools",
            attr_name="create_custom_tool",
            signature=(
                "create_custom_tool(name: str, description: str, kind: str = 'formula', "
                "params: str = '', expression: str = '', url_template: str = '', "
                "template: str = '', keywords: str = '')"
            ),
            description=(
                "Create, validate, persist, and immediately register a safe sandboxed "
                "custom tool (formula, public https http_get, or text_template)."
            ),
            keywords=[
                "create tool",
                "new tool",
                "custom tool",
                "generate tool",
                "make a tool",
                "make tool",
                "build tool",
                "create tools",
                "generate tools",
                "useful tools",
                "usefull tools",
                "add a tool",
            ],
            idle_ttl_s=120.0,
        ),
        LazyToolSpec(
            name="list_custom_tools",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.builder_tools",
            attr_name="list_custom_tools",
            signature="list_custom_tools()",
            description="List all saved sandboxed custom tools.",
            keywords=["list custom tools", "my custom tools", "saved custom tools"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="delete_custom_tool",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.builder_tools",
            attr_name="delete_custom_tool_entry",
            signature="delete_custom_tool(name: str)",
            description="Delete a saved custom tool by name and unregister it live.",
            keywords=["delete custom tool", "remove custom tool"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="list_dashboard_widgets",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.builder_tools",
            attr_name="list_dashboard_widgets",
            signature="list_dashboard_widgets()",
            description="List built-in and connector dashboard widgets with status and size.",
            keywords=["list widgets", "dashboard widgets", "available widgets", "my widgets"],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="configure_dashboard_widget",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.builder_tools",
            attr_name="configure_dashboard_widget",
            signature=(
                "configure_dashboard_widget(widget_id: str, action: str = 'enable', "
                "size: str = '')"
            ),
            description=(
                "Enable, disable, or resize a built-in dashboard widget "
                "(model_speed, ram, cpu, tools_status, weather, location, calendar_next, tasks)."
            ),
            keywords=[
                "add widget",
                "enable widget",
                "disable widget",
                "remove widget",
                "resize widget",
                "create widget",
                "dashboard widget",
                "widget to dashboard",
                "weather widget",
                "tasks widget",
                "calendar widget",
            ],
            idle_ttl_s=90.0,
        ),
        LazyToolSpec(
            name="create_connector_draft",
            risk_tier=ToolRiskTier.LOCAL_STATE,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.builder_tools",
            attr_name="create_connector_draft",
            signature=(
                "create_connector_draft(connector_id: str, name: str, base_url: str, "
                "description: str = '', auth_kind: str = 'bearer_env', "
                "header_name: str = 'Authorization', secret_env: str = '', "
                "action_name: str = 'get_status', action_path: str = '/', "
                "action_description: str = '', allow_lan: bool = False, widget_title: str = '')"
            ),
            description=(
                "Save a real schema-validated read-only JSON connector draft under "
                "~/.nadia/connectors/<id>.json (disabled, zero plaintext secrets, optional widget)."
            ),
            keywords=[
                "connector",
                "create connector",
                "new connector",
                "build connector",
                "add connector",
                "connector draft",
                "draft connector",
                "make a connector",
                "make connector",
            ],
            idle_ttl_s=120.0,
        ),
        LazyToolSpec(
            name="list_connectors",
            risk_tier=ToolRiskTier.READ_ONLY,
            temperature=ToolTemperature.COLD,
            module_path="nadia.tools.builder_tools",
            attr_name="list_connectors_tool",
            signature="list_connectors()",
            description="List saved service connector manifests (metadata only, no secrets).",
            keywords=["list connectors", "saved connectors", "my connectors"],
            idle_ttl_s=90.0,
        ),
    ]


_TOOL_CATEGORIES: dict[str, str] = {
    "web_search": "Core & Web",
    "get_weather": "Core & Web",
    "calculate": "Core & Web",
    "get_current_datetime": "Core & Web",
    "fetch_webpage": "Core & Web",
    "open_url": "Core & Web",
    "get_news_headlines": "Core & Web",
    "define_word": "Core & Web",
    "convert_currency": "Core & Web",
    "days_until": "Core & Web",
    "convert_timezone": "Core & Web",
    "cross_check_claim": "Core & Web",
    "list_calendar_events": "Calendar & Schedule",
    "create_calendar_event": "Calendar & Schedule",
    "update_calendar_event": "Calendar & Schedule",
    "merge_calendar_events": "Calendar & Schedule",
    "delete_calendar_event": "Calendar & Schedule",
    "find_free_slots": "Calendar & Schedule",
    "connect_calendar_from_chat": "Calendar & Schedule",
    "manage_checklist": "Productivity & Tasks",
    "add_note": "Productivity & Tasks",
    "list_notes": "Productivity & Tasks",
    "delete_note": "Productivity & Tasks",
    "add_reminder": "Productivity & Tasks",
    "list_reminders": "Productivity & Tasks",
    "complete_reminder": "Productivity & Tasks",
    "set_timer": "Productivity & Tasks",
    "list_timers": "Productivity & Tasks",
    "cancel_timer": "Productivity & Tasks",
    "morning_briefing": "Productivity & Tasks",
    "split_bill": "Productivity & Tasks",
    "random_pick": "Productivity & Tasks",
    "save_recipe": "Productivity & Tasks",
    "update_note": "Productivity & Tasks",
    "update_reminder": "Productivity & Tasks",
    "list_files": "Files & Memory",
    "read_text_file": "Files & Memory",
    "search_personal_memory": "Files & Memory",
    "recall_archived_context": "Files & Memory",
    "search_local_docs": "Files & Memory",
    "list_local_docs": "Files & Memory",
    "index_local_doc": "Files & Memory",
    "list_agent_personas": "Agents & Automation",
    "create_agent_persona": "Agents & Automation",
    "update_agent_persona": "Agents & Automation",
    "delete_agent_persona": "Agents & Automation",
    "list_prebuilt_agents": "Agents & Automation",
    "install_prebuilt_agent": "Agents & Automation",
    "delegate_agent_task": "Agents & Automation",
    "list_agent_tasks": "Agents & Automation",
    "get_agent_task_result": "Agents & Automation",
    "cancel_agent_task": "Agents & Automation",
    "schedule_agent_task": "Agents & Automation",
    "list_agent_schedules": "Agents & Automation",
    "remove_agent_schedule": "Agents & Automation",
    "save_research_report": "Files & Memory",
    "save_agent_artifact": "Files & Memory",
    "list_agent_artifacts": "Files & Memory",
    "read_agent_artifact": "Files & Memory",
    "docker_list_catalog": "Docker & Services",
    "docker_explain_service": "Docker & Services",
    "docker_draft_compose": "Docker & Services",
    "docker_manage_service": "Docker & Services",
    "docker_list_containers": "Docker & Services",
    "docker_network_exposure_guide": "Docker & Services",
    "get_device_status": "System & Integrations",
    "integration_setup_guide": "System & Integrations",
    "create_custom_tool": "Custom Tools",
    "list_custom_tools": "Custom Tools",
    "delete_custom_tool": "Custom Tools",
    "list_dashboard_widgets": "System & Integrations",
    "configure_dashboard_widget": "System & Integrations",
    "create_connector_draft": "System & Integrations",
    "list_connectors": "System & Integrations",
}


def tool_category(name: str, is_custom: bool = False) -> str:
    """Return a clean UI grouping category for a registered tool."""
    if is_custom:
        return "Custom Tools"
    return _TOOL_CATEGORIES.get(name, "System & Integrations")


class ToolLifecycleManager:
    """Manages Hot/Cold tool discovery, lazy loading, prompt promotion & idle eviction."""

    def __init__(self, specs: list[LazyToolSpec] | None = None) -> None:
        items = specs if specs is not None else build_default_tool_specs()
        self._specs: dict[str, LazyToolSpec] = {s.name: s for s in items}
        self._loaded: dict[str, Callable[..., ToolExecutionResult]] = {}
        self._last_used: dict[str, float] = {}
        self._invocations: dict[str, int] = {s.name: 0 for s in items}
        self._disabled: set[str] = set()
        self._custom_names: set[str] = set()
        self._custom_fns: dict[str, Callable[..., ToolExecutionResult]] = {}
        self._custom_categories: dict[str, str] = {}
        self._neural_router: Any | None = None
        # Pre-compile keyword matchers once so prompt selection avoids per-turn re.compile.
        self._compiled_kw: dict[str, list[tuple[str, re.Pattern[str] | None]]] = {}
        for s in items:
            self._compile_spec_keywords(s)

    def _compile_spec_keywords(self, spec: LazyToolSpec) -> None:
        compiled: list[tuple[str, re.Pattern[str] | None]] = []
        for kw in spec.keywords:
            kw_low = kw.lower()
            if any(ch in kw_low for ch in (".", "/", " ")):
                compiled.append((kw_low, None))
            else:
                compiled.append((kw_low, re.compile(rf"\b{re.escape(kw_low)}\b")))
        self._compiled_kw[spec.name] = compiled

    def set_disabled_tools(self, names: list[str] | set[str]) -> None:
        self._disabled = {str(n).strip().lower() for n in names if str(n).strip()}

    def set_neural_router(self, router: Any | None) -> None:
        """Attach or clear an optional neural tool router (e.g. AjaxToolRouter)."""
        self._neural_router = router

    def get_neural_router(self) -> Any | None:
        """Return the currently attached optional neural tool router, if any."""
        return self._neural_router

    def is_enabled(self, name: str) -> bool:
        return name.strip().lower() not in self._disabled

    def register_custom_spec(
        self,
        spec: LazyToolSpec,
        fn: Callable[..., ToolExecutionResult],
        *,
        category: str | None = None,
    ) -> None:
        """Register or replace a user-defined COLD custom tool or connector action."""
        self._specs[spec.name] = spec
        self._custom_names.add(spec.name)
        self._custom_fns[spec.name] = fn
        if category:
            self._custom_categories[spec.name] = category
        self._loaded.pop(spec.name, None)
        self._invocations.setdefault(spec.name, 0)
        self._compile_spec_keywords(spec)

    def unregister_spec(self, name: str) -> bool:
        if name not in self._custom_names:
            return False
        self._specs.pop(name, None)
        self._custom_names.discard(name)
        self._custom_fns.pop(name, None)
        self._custom_categories.pop(name, None)
        self._loaded.pop(name, None)
        self._compiled_kw.pop(name, None)
        self._last_used.pop(name, None)
        return True

    def is_custom(self, name: str) -> bool:
        return name in self._custom_names

    @property
    def specs(self) -> dict[str, LazyToolSpec]:
        return dict(self._specs)

    def get_spec(self, name: str) -> LazyToolSpec | None:
        return self._specs.get(name)

    def is_loaded(self, name: str) -> bool:
        return name in self._loaded

    def _matches_keywords(self, spec: LazyToolSpec, query_low: str) -> bool:
        if not query_low or not spec.keywords:
            return False
        for kw_low, pat in self._compiled_kw.get(spec.name, ()):
            if pat is None:
                if kw_low in query_low:
                    return True
            elif pat.search(query_low):
                return True
        return False

    def select_prompt_specs(
        self,
        user_query: str = "",
        policy: ToolPolicy | None = None,
    ) -> tuple[list[LazyToolSpec], list[str]]:
        """Return HOT tools + ONLY COLD tools whose keywords match user_query."""
        pol = policy if policy is not None else ToolPolicy()
        q_low = (user_query or "").strip().lower()
        selected: list[LazyToolSpec] = []
        promoted: list[str] = []
        remaining_cold: list[LazyToolSpec] = []
        for spec in self._specs.values():
            if not self.is_enabled(spec.name):
                continue
            if (
                spec.risk_tier == ToolRiskTier.SIDE_EFFECT
                and not pol.allow_side_effects
                and spec.module_path != "nadia.connectors.runtime"
            ):
                continue
            if spec.temperature == ToolTemperature.HOT:
                selected.append(spec)
            elif self._matches_keywords(spec, q_low):
                selected.append(spec)
                promoted.append(spec.name)
            else:
                remaining_cold.append(spec)

        if self._neural_router is not None and q_low and remaining_cold:
            try:
                routed = self._neural_router.route_tools(user_query, remaining_cold)
            except Exception:
                routed = []
            if routed:
                cold_by_name = {s.name: s for s in remaining_cold}
                for name in routed:
                    spec = cold_by_name.get(name)
                    if spec is not None and spec.name not in promoted:
                        selected.append(spec)
                        promoted.append(spec.name)
        return selected, promoted

    _COLD_TOOL_HINTS: dict[str, str] = {
        "docker_list_containers": "running docker containers",
        "docker_list_catalog": "docker app catalog",
        "docker_explain_service": "explain docker app",
        "docker_network_exposure_guide": "docker lan/https",
        "get_device_status": "host ram/cpu/disk",
        "list_files": "list folder files",
        "read_text_file": "read file",
        "search_personal_memory": "search saved memory",
        "recall_archived_context": "search archived chat",
        "search_local_docs": "search indexed docs",
        "list_local_docs": "list indexed docs",
        "list_calendar_events": "view calendar",
        "find_free_slots": "free calendar times",
        "list_notes": "saved notes",
        "list_reminders": "saved reminders",
        "list_timers": "active timers",
        "morning_briefing": "daily summary",
        "list_agent_personas": "installed agents",
        "list_prebuilt_agents": "agent catalog",
        "list_agent_tasks": "background agent tasks",
        "list_agent_schedules": "agent schedules",
        "list_agent_artifacts": "saved agent reports/artifacts",
        "list_learned_memories": "learned facts/prefs",
        "list_custom_tools": "saved custom tools",
        "list_dashboard_widgets": "dashboard widgets",
        "list_connectors": "saved connectors",
    }

    def compact_cold_index(
        self,
        *,
        exclude_names: set[str] | None = None,
        policy: ToolPolicy | None = None,
    ) -> str:
        """Return a tiny 1-line-per-category directory of READ_ONLY COLD tool names.

        Lets the LLM dynamically discover and call read-only COLD tools on phrasing
        that misses keyword triggers, without loading modules or bloating the prompt
        with full signatures or destructive/side-effect tools.
        """
        excluded = exclude_names or set()
        _ = policy  # reserved for future per-policy filtering
        grouped: dict[str, list[str]] = {}
        for spec in self._specs.values():
            if spec.temperature != ToolTemperature.COLD:
                continue
            if spec.risk_tier != ToolRiskTier.READ_ONLY:
                continue
            if spec.name in excluded or not self.is_enabled(spec.name):
                continue
            cat = tool_category(spec.name, is_custom=self.is_custom(spec.name))
            hint = self._COLD_TOOL_HINTS.get(spec.name)
            entry = f"{spec.name}({hint})" if hint else spec.name
            grouped.setdefault(cat, []).append(entry)
        if not grouped:
            return ""
        parts = [f"{cat}: {', '.join(names)}" for cat, names in grouped.items()]
        return " | ".join(parts)

    def resolve_callable(
        self, name: str
    ) -> tuple[LazyToolSpec, Callable[..., ToolExecutionResult]]:
        """Lazily import and return the callable for `name`, updating usage timestamp."""
        spec = self._specs.get(name)
        if spec is None:
            raise KeyError(f"Unknown tool: '{name}'")
        fn = self._loaded.get(name)
        if fn is None:
            if name in self._custom_fns:
                fn = self._custom_fns[name]
            else:
                mod = importlib.import_module(spec.module_path)
                fn = getattr(mod, spec.attr_name)
            self._loaded[name] = fn
        self._last_used[name] = time.monotonic()
        self._invocations[name] = self._invocations.get(name, 0) + 1
        return spec, fn

    def evict_idle_cold_tools(self, now: float | None = None) -> list[str]:
        """Drop cached callables for COLD tools idle longer than their TTL."""
        ts = time.monotonic() if now is None else now
        evicted: list[str] = []
        for name, spec in self._specs.items():
            if spec.temperature != ToolTemperature.COLD:
                continue
            if name not in self._loaded:
                continue
            last = self._last_used.get(name, 0.0)
            if (ts - last) >= spec.idle_ttl_s:
                self._loaded.pop(name, None)
                evicted.append(name)
        if evicted:
            gc.collect()
        return evicted

    def unload_all_cold(self) -> list[str]:
        """Immediately release all loaded COLD tool references."""
        removed: list[str] = []
        for name, spec in self._specs.items():
            if spec.temperature == ToolTemperature.COLD and name in self._loaded:
                self._loaded.pop(name, None)
                removed.append(name)
        if removed:
            gc.collect()
        return removed

    def status_snapshot(
        self,
        policy: ToolPolicy | None = None,
        *,
        include_disabled: bool = False,
    ) -> list[dict[str, Any]]:
        """Return live per-tool temperature, residency, load state & idle time."""
        pol = policy if policy is not None else ToolPolicy()
        now = time.monotonic()
        rows: list[dict[str, Any]] = []
        for spec in self._specs.values():
            if not include_disabled and not self.is_enabled(spec.name):
                continue
            if (
                spec.risk_tier == ToolRiskTier.SIDE_EFFECT
                and not pol.allow_side_effects
                and spec.module_path != "nadia.connectors.runtime"
            ):
                continue
            loaded = spec.name in self._loaded
            last = self._last_used.get(spec.name)
            rows.append(
                {
                    "name": spec.name,
                    "temperature": spec.temperature.value,
                    "residency": spec.residency.value,
                    "risk_tier": spec.risk_tier.value,
                    "signature": spec.signature,
                    "description": spec.description,
                    "loaded": loaded,
                    "enabled": self.is_enabled(spec.name),
                    "custom": spec.name in self._custom_names,
                    "category": self._custom_categories.get(
                        spec.name, tool_category(spec.name, spec.name in self._custom_names)
                    ),
                    "invocations": self._invocations.get(spec.name, 0),
                    "idle_s": round(max(now - last, 0.0), 1) if last is not None else None,
                    "idle_ttl_s": spec.idle_ttl_s,
                }
            )
        return rows
