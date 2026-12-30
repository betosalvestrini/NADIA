"""Zero-ML outbound PII & secret redactor for web_search and opt-in cloud API calls."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "api_key",
        re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{16,}|ghp_[A-Za-z0-9]{20,}|AIza[A-Za-z0-9_\-]{20,})\b"),
    ),
    ("bearer", re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]{16,}")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("local_ip", re.compile(r"\b(?:192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3})\b")),
    ("phone", re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s\-])?\(?\d{3}\)?[\s\-]\d{3}[\s\-]\d{4}(?!\d)")),
)


class RedactionResult(BaseModel):
    """Outcome of scrubbing outbound text before external transmission."""

    text: str
    redacted_count: int = 0
    categories: list[str] = Field(default_factory=list)


def redact_outbound_text(
    text: str,
    *,
    custom_terms: list[str] | None = None,
) -> RedactionResult:
    """Strip common secrets, PII, local IPs, and custom keywords (zero ML overhead)."""
    if not text:
        return RedactionResult(text="")
    out = text
    total = 0
    cats: list[str] = []
    for cat, pat in _PATTERNS:
        if cat == "bearer":
            out, n = pat.subn(r"\1[REDACTED_TOKEN]", out)
        else:
            out, n = pat.subn(f"[REDACTED_{cat.upper()}]", out)
        if n > 0:
            total += n
            cats.append(cat)
    for term in custom_terms or []:
        clean = term.strip()
        if not clean:
            continue
        pat = re.compile(re.escape(clean), flags=re.I)
        out, n = pat.subn("[REDACTED_CUSTOM]", out)
        if n > 0:
            total += n
            if "custom" not in cats:
                cats.append("custom")
    return RedactionResult(text=out, redacted_count=total, categories=cats)
