"""Built-in tools for N.A.D.I.A. models (live web search, etc.)."""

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
    "augment_prompt_with_search",
    "format_search_context",
    "search_web_live",
]
