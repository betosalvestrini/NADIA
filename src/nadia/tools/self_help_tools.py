"""COLD tool for answering N.A.D.I.A. self-help questions 100% offline."""

from __future__ import annotations

from nadia.knowledge import NadiaHandbookIndex, format_handbook_context
from nadia.tools.personal_tools import ToolExecutionResult


def ask_nadia_handbook(query: str, limit: int = 3) -> ToolExecutionResult:
    """Search the bundled offline N.A.D.I.A. handbook for features, setup & troubleshooting."""
    hits = NadiaHandbookIndex().search(query, limit=max(1, min(int(limit), 5)))
    if not hits:
        return ToolExecutionResult(
            tool="ask_nadia_handbook",
            ok=False,
            summary=f"No offline handbook sections matched '{query}'.",
            data={"query": query, "hits": []},
        )
    return ToolExecutionResult(
        tool="ask_nadia_handbook",
        ok=True,
        summary=format_handbook_context(hits),
        data={"query": query, "hits": [h.model_dump() for h in hits]},
    )
