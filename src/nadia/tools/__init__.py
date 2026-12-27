"""Built-in tools for N.A.D.I.A. models (web search, everyday assistant tools, prompts)."""

from nadia.tools.assistant_prompt import (
    build_nadia_system_prompt,
    normalize_stt_query,
    resolve_followup_search_query,
    should_auto_web_search,
)
from nadia.tools.assistant_tools import (
    ToolExecutionResult,
    add_note,
    add_reminder,
    calculate,
    complete_reminder,
    delete_note,
    get_current_datetime,
    get_device_status,
    get_weather,
    list_available_tools,
    list_notes,
    list_reminders,
    list_timers,
    route_assistant_tool,
    set_timer,
)
from nadia.tools.web_search import (
    WEB_SEARCH_TOOL_SCHEMA,
    SearchResult,
    augment_prompt_with_search,
    format_search_context,
    search_web_live,
)

__all__ = [
    "WEB_SEARCH_TOOL_SCHEMA",
    "SearchResult",
    "ToolExecutionResult",
    "add_note",
    "add_reminder",
    "augment_prompt_with_search",
    "build_nadia_system_prompt",
    "calculate",
    "complete_reminder",
    "delete_note",
    "format_search_context",
    "get_current_datetime",
    "get_device_status",
    "get_weather",
    "list_available_tools",
    "list_notes",
    "list_reminders",
    "list_timers",
    "normalize_stt_query",
    "resolve_followup_search_query",
    "route_assistant_tool",
    "search_web_live",
    "set_timer",
    "should_auto_web_search",
]
