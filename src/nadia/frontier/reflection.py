"""Opt-in 2-pass self-verification / reflection loop for coding, math & reasoning."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable

from pydantic import BaseModel

_REFLECTION_RE = re.compile(
    r"\b(?:python|javascript|typescript|rust|sql|bash|code|function|refactor|debug|fix|"
    r"calculate|solve|equation|prove|algorithm|complexity|step[- ]by[- ]step|math|percent)\b",
    flags=re.I,
)


class ReflectionResult(BaseModel):
    """Outcome of an optional 2nd-pass critique-and-fix verification step."""

    original_draft: str
    final_answer: str
    improved: bool = False
    error: str | None = None


def should_offer_reflection(user_text: str) -> bool:
    """Return True for coding, math, or multi-step logic prompts suited to 2-pass review."""
    txt = str(user_text or "").strip()
    if len(txt) < 12:
        return False
    return bool(_REFLECTION_RE.search(txt) or re.search(r"[=+\-*/^]{2,}|```", txt))


def build_critique_messages(
    user_prompt: str,
    draft_answer: str,
    *,
    anchors: list[str] | None = None,
) -> list[dict[str, str]]:
    """Build compact critique-and-fix messages checking bugs, math & pinned constraints."""
    anchor_note = ""
    if anchors:
        anchor_note = "\nPinned constraints to satisfy:\n" + "\n".join(f"- {a}" for a in anchors)
    return [
        {
            "role": "system",
            "content": (
                "You are a concise verifier. Check the draft for logic errors, math mistakes, "
                "bugs, or violated constraints. If the draft is already correct, return it "
                "verbatim. Otherwise return ONLY the corrected final answer."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Task: {user_prompt.strip()}{anchor_note}\n\n"
                f"Draft:\n{draft_answer.strip()}\n\n"
                "Return the verified final answer only:"
            ),
        },
    ]


async def run_reflection_pass(
    draft: str,
    user_prompt: str,
    call_llm_fn: Callable[[list[dict[str, str]]], Awaitable[str]],
    *,
    anchors: list[str] | None = None,
) -> ReflectionResult:
    """Execute one bounded critique-and-fix pass, safely falling back to `draft` on error."""
    orig = str(draft or "").strip()
    if not orig:
        return ReflectionResult(original_draft="", final_answer="", improved=False)
    try:
        msgs = build_critique_messages(user_prompt, orig, anchors=anchors)
        revised = (await call_llm_fn(msgs) or "").strip()
        if not revised:
            return ReflectionResult(original_draft=orig, final_answer=orig, improved=False)
        return ReflectionResult(
            original_draft=orig,
            final_answer=revised,
            improved=(revised != orig),
        )
    except Exception as exc:
        return ReflectionResult(
            original_draft=orig,
            final_answer=orig,
            improved=False,
            error=str(exc),
        )
