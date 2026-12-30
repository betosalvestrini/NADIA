"""COLD LLM tools allowing Mochi to emit safe declarative A2UI interactive cards."""

from __future__ import annotations

from nadia.tools.personal_tools import ToolExecutionResult
from nadia.ui.a2ui import build_question_surface, build_setup_concierge_surface
from nadia.ui.mascots import load_ui_prefs


def ask_user_question(
    question: str,
    options: list[str],
    title: str = "Quick question",
    allow_multi: bool = False,
) -> ToolExecutionResult:
    """Render an interactive multiple-choice A2UI question card inside chat."""
    surface = build_question_surface(
        question=question,
        options=options,
        title=title,
        allow_multi=allow_multi,
    )
    return ToolExecutionResult(
        tool="ask_user_question",
        ok=True,
        summary=question,
        data={"a2ui": surface.model_dump(mode="json")},
    )


def show_setup_options() -> ToolExecutionResult:
    """Render Mochi's guided 1-click setup A2UI card (Calendar, Offline Cache, Learning, Docker)."""
    prefs = load_ui_prefs()
    surface = build_setup_concierge_surface(
        web_cache_enabled=prefs.web_cache_enabled,
        learning_mode=prefs.learning_mode,
    )
    return ToolExecutionResult(
        tool="show_setup_options",
        ok=True,
        summary="Here are quick setup options you can toggle or open right here:",
        data={"a2ui": surface.model_dump(mode="json")},
    )
