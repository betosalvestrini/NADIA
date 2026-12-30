"""Golden Dataset v3 (36 deterministic cases covering Phase 22 drift & small-model quality)."""

from __future__ import annotations

import asyncio
from typing import Any

from nadia.frontier import (
    apply_hierarchical_context_guard,
    bm25_extract_sentences,
    build_grammar_payload,
    cross_check_sources,
    extract_anchor_facts,
    project_json_for_query,
    run_reflection_pass,
    select_micro_exemplar,
    should_offer_reflection,
)

GOLDEN_V3_CASES: list[dict[str, str]] = [
    # 10 Context Drift & Anchor Retention
    {"id": "drift_01", "category": "context_drift", "desc": "Preserves vegetarian constraint"},
    {"id": "drift_02", "category": "context_drift", "desc": "Preserves JSON-only rule"},
    {"id": "drift_03", "category": "context_drift", "desc": "Preserves src/ file path"},
    {"id": "drift_04", "category": "context_drift", "desc": "Preserves port identifier"},
    {"id": "drift_05", "category": "context_drift", "desc": "Preserves never/avoid constraint"},
    {"id": "drift_06", "category": "context_drift", "desc": "Preserves budget limit"},
    {"id": "drift_07", "category": "context_drift", "desc": "Keeps system prompt verbatim"},
    {"id": "drift_08", "category": "context_drift", "desc": "Leaves short chat untouched"},
    {"id": "drift_09", "category": "context_drift", "desc": "Compresses middle turns on 4K"},
    {"id": "drift_10", "category": "context_drift", "desc": "Invokes optical archive callback"},
    # 6 Extractive BM25 / JSON Pre-Filtering
    {"id": "pref_01", "category": "prefilter", "desc": "BM25 selects exact matching sentence"},
    {"id": "pref_02", "category": "prefilter", "desc": "BM25 preserves reading order"},
    {"id": "pref_03", "category": "prefilter", "desc": "BM25 respects max_chars cap"},
    {"id": "pref_04", "category": "prefilter", "desc": "JSON prunes null/noisy fields"},
    {"id": "pref_05", "category": "prefilter", "desc": "JSON ranks matching list item first"},
    {"id": "pref_06", "category": "prefilter", "desc": "JSON preserves numeric balance"},
    # 6 GBNF Grammar & Schema Constraints
    {"id": "gram_01", "category": "grammar", "desc": "tool_call GBNF has root & tag"},
    {"id": "gram_02", "category": "grammar", "desc": "json GBNF has root object"},
    {"id": "gram_03", "category": "grammar", "desc": "a2ui GBNF enforces a2ui/v1"},
    {"id": "gram_04", "category": "grammar", "desc": "tool_call schema requires name/args"},
    {"id": "gram_05", "category": "grammar", "desc": "a2ui schema requires components"},
    {"id": "gram_06", "category": "grammar", "desc": "Unknown grammar mode rejected"},
    # 6 Multi-Source Citation Cross-Checking
    {"id": "cite_01", "category": "citations", "desc": "Corroborated across 2 domains"},
    {"id": "cite_02", "category": "citations", "desc": "Likely misleading on debunked claim"},
    {"id": "cite_03", "category": "citations", "desc": "Disputed on conflicting stances"},
    {"id": "cite_04", "category": "citations", "desc": "Flags numeric mismatch"},
    {"id": "cite_05", "category": "citations", "desc": "Warns on < 2 independent domains"},
    {"id": "cite_06", "category": "citations", "desc": "Unverified on unrelated snippets"},
    # 4 Reflection Loop
    {"id": "refl_01", "category": "reflection", "desc": "Detects coding prompt"},
    {"id": "refl_02", "category": "reflection", "desc": "Detects math prompt"},
    {"id": "refl_03", "category": "reflection", "desc": "Improves buggy draft"},
    {"id": "refl_04", "category": "reflection", "desc": "Falls back safely on exception"},
    # 4 Micro-Exemplars & Calibration Readiness
    {"id": "exem_01", "category": "exemplars", "desc": "Tool-call exemplar compact"},
    {"id": "exem_02", "category": "exemplars", "desc": "Math exemplar compact"},
    {"id": "exem_03", "category": "exemplars", "desc": "Fact-check exemplar compact"},
    {"id": "exem_04", "category": "exemplars", "desc": "A2UI exemplar compact"},
]


def run_golden_v3_offline() -> dict[str, Any]:
    """Run all 36 deterministic Phase 22 checks without requiring a live LLM."""
    results: dict[str, bool] = {}

    # --- Context drift & anchors ---
    long_msgs: list[dict[str, Any]] = [
        {"role": "system", "content": "SYSTEM_PREFIX_INVARIANT"},
        {
            "role": "user",
            "content": (
                "Remember: I am strictly vegetarian and my budget is 50 euros. "
                "Never touch src/secret.py and always bind to port 8080. "
                "Format final output as JSON only."
            ),
        },
        {"role": "assistant", "content": "Understood, keeping all rules in mind."},
    ]
    filler = "Detailed intermediate notes about architecture and edge cases. " * 22
    for i in range(5):
        long_msgs.append({"role": "user", "content": f"Step {i}: {filler}"})
        long_msgs.append({"role": "assistant", "content": f"Ack {i}: {filler}"})
    long_msgs.append({"role": "user", "content": "Now summarize the final plan."})

    anchors = extract_anchor_facts(long_msgs)
    joined_a = " ".join(anchors).lower()
    results["drift_01"] = "vegetarian" in joined_a
    results["drift_02"] = "json only" in joined_a
    results["drift_03"] = "src/secret.py" in joined_a
    results["drift_04"] = "port 8080" in joined_a
    results["drift_05"] = "never" in joined_a
    results["drift_06"] = "budget" in joined_a

    archived_calls: list[int] = []
    guarded, rep = apply_hierarchical_context_guard(
        long_msgs,
        max_ctx_tokens=4096,
        working_turns=4,
        optical_archive_fn=lambda evicted: archived_calls.append(len(evicted)),
    )
    results["drift_07"] = guarded[0]["content"] == "SYSTEM_PREFIX_INVARIANT"
    _, short_rep = apply_hierarchical_context_guard(long_msgs[:3], max_ctx_tokens=4096)
    results["drift_08"] = short_rep.triggered is False
    results["drift_09"] = (
        rep.triggered is True and rep.estimated_tokens_after < rep.estimated_tokens_before
    )
    results["drift_10"] = rep.archived_optically is True and len(archived_calls) == 1

    # --- Prefiltering ---
    haystack = (
        "Alpha server uses blue theme. "
        "Beta gateway listens securely on port 54321 with TLS enabled. "
        "Gamma worker processes images. "
        "Delta cron runs at midnight. "
        "Epsilon cache stores recent queries. "
        "Zeta module logs health checks. "
        "Eta plugin handles exports. "
        "Theta adapter manages USB devices."
    )
    bm = bm25_extract_sentences("TLS port gateway", haystack, max_sentences=3, max_chars=240)
    results["pref_01"] = "54321" in bm
    results["pref_02"] = (
        bm.find("Alpha") < bm.find("Beta") if ("Alpha" in bm and "Beta" in bm) else True
    )
    results["pref_03"] = len(bm) <= 240

    noisy = {
        "uuid": "abc-123",
        "empty": None,
        "balance": 1245.50,
        "items": [
            {"title": "Old noise", "etag": "zzz"},
            {"title": "Solar inverter invoice", "amount": 320},
        ],
    }
    proj = project_json_for_query("solar invoice", noisy, max_items=1)
    results["pref_04"] = "abc-123" not in proj and "empty" not in proj
    results["pref_05"] = "Solar inverter" in proj
    results["pref_06"] = "1245.5" in proj

    # --- Grammars ---
    g_tc = build_grammar_payload("tool_call")
    g_js = build_grammar_payload("json")
    g_a2 = build_grammar_payload("a2ui")
    results["gram_01"] = "<tool_call>" in g_tc["grammar"] and "root" in g_tc["grammar"]
    results["gram_02"] = "root" in g_js["grammar"] and "object" in g_js["grammar"]
    results["gram_03"] = "a2ui/v1" in g_a2["grammar"]
    results["gram_04"] = g_tc["json_schema"]["required"] == ["name", "arguments"]
    results["gram_05"] = "components" in g_a2["json_schema"]["required"]
    try:
        build_grammar_payload("invalid")  # type: ignore[arg-type]
        results["gram_06"] = False
    except ValueError:
        results["gram_06"] = True

    # --- Citations ---
    r_corr = cross_check_sources(
        "Python 3.13 released free-threaded build",
        [
            {
                "title": "Python 3.13 released with free-threaded build",
                "url": "https://python.org/downloads/release/313",
                "snippet": "Python 3.13 released experimental free-threaded build in 2024.",
            },
            {
                "title": "Python 3.13 free-threaded build arrives",
                "url": "https://realpython.com/python313",
                "snippet": "Official Python 3.13 released the free-threaded build in 2024.",
            },
        ],
    )
    results["cite_01"] = r_corr.verdict == "corroborated"
    r_fake = cross_check_sources(
        "Coffee cures all viruses",
        [
            {
                "title": "Claim that coffee cures viruses is false and debunked",
                "url": "https://who.int/factcheck",
                "snippet": "There is no evidence; the claim is false and misleading.",
            }
        ],
    )
    results["cite_02"] = r_fake.verdict == "likely_misleading"
    r_disp = cross_check_sources(
        "City bike lanes cut traffic 20%",
        [
            {
                "title": "City bike lanes cut traffic 20%",
                "url": "https://citylab.org/lanes",
                "snippet": "Study finds bike lanes cut traffic by 20%.",
            },
            {
                "title": "Bike lanes claim disputed and misleading",
                "url": "https://transitreview.net/lanes",
                "snippet": "Critics say bike lanes traffic claim is misleading.",
            },
        ],
    )
    results["cite_03"] = r_disp.verdict == "disputed"
    r_num = cross_check_sources(
        "Project budget approved",
        [
            {
                "title": "Project budget approved",
                "url": "https://alpha.news/budget",
                "snippet": "The project budget approved equals 10 million dollars.",
            },
            {
                "title": "Project budget approved report",
                "url": "https://beta.org/budget",
                "snippet": "Official project budget approved equals 45 million dollars.",
            },
        ],
    )
    results["cite_04"] = len(r_num.numeric_mismatches) >= 1
    results["cite_05"] = len(r_fake.warnings) >= 1
    r_unv = cross_check_sources(
        "Mars colony opens tomorrow",
        [{"title": "Pasta recipe", "url": "https://cook.example/pasta", "snippet": "Boil water."}],
    )
    results["cite_06"] = r_unv.verdict == "unverified"

    # --- Reflection ---
    results["refl_01"] = should_offer_reflection("Fix this python function for sorting")
    results["refl_02"] = should_offer_reflection("Calculate 15% of 240 step by step")

    async def _good_fix(_msgs: list[dict[str, str]]) -> str:
        return "36"

    async def _boom(_msgs: list[dict[str, str]]) -> str:
        raise RuntimeError("upstream timeout")

    ref_ok = asyncio.run(run_reflection_pass("30", "15% of 240?", _good_fix))
    ref_err = asyncio.run(run_reflection_pass("30", "15% of 240?", _boom))
    results["refl_03"] = ref_ok.improved is True and ref_ok.final_answer == "36"
    results["refl_04"] = ref_err.improved is False and ref_err.final_answer == "30"

    # --- Micro-exemplars ---
    results["exem_01"] = len(select_micro_exemplar("tool call")) <= 280
    results["exem_02"] = len(select_micro_exemplar("math percent")) <= 280
    results["exem_03"] = len(select_micro_exemplar("fact check news")) <= 280
    results["exem_04"] = len(select_micro_exemplar("a2ui card")) <= 280

    passed = sum(1 for v in results.values() if v)
    total = len(GOLDEN_V3_CASES)
    return {
        "ok": passed == total,
        "passed": passed,
        "total": total,
        "pass_rate": round(passed / max(1, total), 4),
        "cases": results,
    }
