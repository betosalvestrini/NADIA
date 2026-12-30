"""Deterministic multi-source citation & cross-check engine (Phase 22 & Phase 23.3 Raven)."""

from __future__ import annotations

import re
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from nadia.tools.guardrails import ToolExecutionResult

_REFUTE_RE = re.compile(
    r"\b(?:false|fake|hoax|debunked|misleading|incorrect|untrue|denied|refuted|"
    r"no evidence|contradicts?|not true|fabricated|scam|rumou?r)\b",
    flags=re.I,
)
_NUM_RE = re.compile(r"\b\d+(?:[.,]\d+)?%?\b")
_WORD_RE = re.compile(r"[a-z0-9]{3,}")
_STOP = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were", "has", "have",
    "not", "but", "about", "into", "over", "after", "before", "their", "they", "will",
}


class SourceVerdict(BaseModel):
    """Assessment of one retrieved source relative to a claim."""

    title: str
    url: str
    domain: str
    stance: Literal["supports", "contradicts", "neutral"] = "neutral"
    overlap_score: float = 0.0
    numbers_found: list[str] = Field(default_factory=list)
    snippet: str = ""


class CrossCheckReport(BaseModel):
    """Structured multi-source fact-check report without requiring cloud LLMs."""

    claim: str
    verdict: Literal["corroborated", "disputed", "likely_misleading", "unverified"] = "unverified"
    confidence_score: float = 0.0
    independent_domains: list[str] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    numeric_mismatches: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    sources: list[SourceVerdict] = Field(default_factory=list)
    formatted_markdown: str = ""


def _registrable_domain(url: str) -> str:
    host = (urlparse(str(url or "")).netloc or "").lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    parts = host.split(".")
    if len(parts) >= 2:
        return ".".join(parts[-2:])
    return host or "unknown"


def _keywords(text: str) -> set[str]:
    return {w for w in _WORD_RE.findall(str(text or "").lower()) if w not in _STOP}


def cross_check_sources(claim: str, sources: list[dict[str, Any]]) -> CrossCheckReport:
    """Cross-check `claim` across `sources` scoring agreement, refutations & number mismatches."""
    c_clean = str(claim or "").strip()
    c_keys = _keywords(c_clean)
    verdicts: list[SourceVerdict] = []
    domains: set[str] = set()
    contradictions: list[str] = []
    warnings: list[str] = []
    numbers_by_domain: dict[str, set[str]] = {}

    for src in sources:
        url = str(src.get("url") or "").strip()
        title = str(src.get("title") or url or "Source").strip()
        snippet = str(src.get("snippet") or src.get("body") or src.get("text") or "").strip()
        dom = _registrable_domain(url)
        blob = f"{title} {snippet}"
        s_keys = _keywords(blob)
        overlap = len(c_keys & s_keys) / max(1, len(c_keys))
        nums = sorted(set(_NUM_RE.findall(snippet)))
        is_refute = bool(_REFUTE_RE.search(blob))

        if is_refute and overlap >= 0.25:
            stance: Literal["supports", "contradicts", "neutral"] = "contradicts"
            contradictions.append(f"{dom}: {title}")
        elif overlap >= 0.35 and not is_refute:
            stance = "supports"
        else:
            stance = "neutral"

        if dom != "unknown":
            domains.add(dom)
            if nums:
                numbers_by_domain.setdefault(dom, set()).update(nums)

        verdicts.append(
            SourceVerdict(
                title=title,
                url=url,
                domain=dom,
                stance=stance,
                overlap_score=round(overlap, 3),
                numbers_found=nums,
                snippet=snippet[:220],
            )
        )

    indep_list = sorted(domains)
    support_domains = {v.domain for v in verdicts if v.stance == "supports"}
    contra_domains = {v.domain for v in verdicts if v.stance == "contradicts"}

    # Detect numeric disagreements across supporting/contradicting independent domains
    numeric_mismatches: list[str] = []
    num_lists = list(numbers_by_domain.items())
    for i in range(len(num_lists)):
        d1, s1 = num_lists[i]
        for j in range(i + 1, len(num_lists)):
            d2, s2 = num_lists[j]
            if s1 and s2 and s1.isdisjoint(s2):
                numeric_mismatches.append(
                    f"{d1} ({', '.join(sorted(s1)[:3])}) vs. {d2} ({', '.join(sorted(s2)[:3])})"
                )

    if len(indep_list) < 2:
        warnings.append(
            "Fewer than 2 independent domains found — verify with a primary or second source."
        )

    if contra_domains and not support_domains:
        verdict: Literal["corroborated", "disputed", "likely_misleading", "unverified"] = (
            "likely_misleading"
        )
        conf = min(0.95, 0.55 + 0.15 * len(contra_domains))
    elif contra_domains and support_domains:
        verdict = "disputed"
        conf = 0.50
    elif len(support_domains) >= 2 and not numeric_mismatches:
        verdict = "corroborated"
        conf = min(0.95, 0.50 + 0.15 * len(support_domains))
    elif support_domains and numeric_mismatches:
        verdict = "disputed"
        conf = 0.45
        warnings.append("Sources report conflicting figures — double-check original data.")
    else:
        verdict = "unverified"
        conf = 0.20

    lines = [
        f"**Fact-Check Verdict:** `{verdict}` (confidence `{conf:.2f}`)",
        f"**Independent domains ({len(indep_list)}):** {', '.join(indep_list) or 'none'}",
    ]
    if warnings:
        lines.append("**Warnings:** " + " ".join(warnings))
    if contradictions:
        lines.append("**Contradictions:** " + "; ".join(contradictions[:3]))
    if numeric_mismatches:
        lines.append("**Numeric mismatches:** " + "; ".join(numeric_mismatches[:3]))
    for v in verdicts[:5]:
        lines.append(f"- [{v.stance}] **{v.domain}** — {v.title} ({v.url})")

    return CrossCheckReport(
        claim=c_clean,
        verdict=verdict,
        confidence_score=round(conf, 3),
        independent_domains=indep_list,
        contradictions=contradictions,
        numeric_mismatches=numeric_mismatches,
        warnings=warnings,
        sources=verdicts,
        formatted_markdown="\n".join(lines),
    )


def cross_check_claim_tool(claim: str, max_sources: int = 5) -> ToolExecutionResult:
    """COLD tool wrapper cross-checking a claim via live/cached web search."""
    from nadia.tools.web_search import search_web_live

    hits = search_web_live(claim, max_results=max(2, min(8, int(max_sources))))
    src_dicts = [
        {
            "title": getattr(h, "title", ""),
            "url": getattr(h, "url", ""),
            "snippet": getattr(h, "snippet", ""),
        }
        for h in hits
    ]
    rep = cross_check_sources(claim, src_dicts)
    return ToolExecutionResult(
        tool="cross_check_claim",
        ok=True,
        allowed=True,
        summary=rep.formatted_markdown,
        data=rep.model_dump(mode="json"),
    )
