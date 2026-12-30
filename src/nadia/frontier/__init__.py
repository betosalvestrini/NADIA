"""Phase 22: Frontier-grade small models & context-drift defense (zero permanent RAM)."""

from nadia.frontier.citations import (
    CrossCheckReport,
    SourceVerdict,
    cross_check_claim_tool,
    cross_check_sources,
)
from nadia.frontier.context_guard import (
    ContextGuardReport,
    apply_hierarchical_context_guard,
    compress_episode_summary,
    estimate_messages_tokens,
    extract_anchor_facts,
)
from nadia.frontier.grammars import (
    A2UI_SURFACE_GBNF,
    JSON_OBJECT_GBNF,
    TOOL_CALL_GBNF,
    build_grammar_payload,
    select_micro_exemplar,
)
from nadia.frontier.prefilter import (
    bm25_extract_sentences,
    project_json_for_query,
)
from nadia.frontier.reflection import (
    ReflectionResult,
    build_critique_messages,
    run_reflection_pass,
    should_offer_reflection,
)

__all__ = [
    "A2UI_SURFACE_GBNF",
    "JSON_OBJECT_GBNF",
    "TOOL_CALL_GBNF",
    "ContextGuardReport",
    "CrossCheckReport",
    "ReflectionResult",
    "SourceVerdict",
    "apply_hierarchical_context_guard",
    "bm25_extract_sentences",
    "build_critique_messages",
    "build_grammar_payload",
    "compress_episode_summary",
    "cross_check_claim_tool",
    "cross_check_sources",
    "estimate_messages_tokens",
    "extract_anchor_facts",
    "project_json_for_query",
    "run_reflection_pass",
    "select_micro_exemplar",
    "should_offer_reflection",
]
