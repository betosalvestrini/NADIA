"""Tests for Phase 22 frontier-grade small models, drift guard, grammars, citations & Golden v3."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from starlette.requests import Request
from typer.testing import CliRunner

from nadia.cli import app as cli_app
from nadia.eval import GOLDEN_V3_CASES, run_golden_v3_offline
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
from nadia.server.app import create_app
from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER


def _make_request(method: str, path: str, body: dict[str, Any] | None = None) -> Request:
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    sent = False

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": raw, "more_body": False}

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
    }
    return Request(scope, receive)


def test_context_guard_preserves_system_prefix_and_anchors() -> None:
    msgs: list[dict[str, Any]] = [
        {"role": "system", "content": "INVARIANT_SYS_PREFIX"},
        {
            "role": "user",
            "content": (
                "I am strictly vegan. Never modify src/config.py. "
                "Always keep replies under 3 bullets and use port 9090."
            ),
        },
        {"role": "assistant", "content": "Got it."},
    ]
    filler = "Long discussion turn about options and trade-offs. " * 25
    for i in range(6):
        msgs.append({"role": "user", "content": f"Turn {i}: {filler}"})
        msgs.append({"role": "assistant", "content": f"Reply {i}: {filler}"})
    msgs.append({"role": "user", "content": "Give the final checklist."})

    # Short conversation untouched
    _, short_rep = apply_hierarchical_context_guard(msgs[:3], max_ctx_tokens=4096)
    assert short_rep.triggered is False

    # Long conversation compacts middle turns while keeping system prompt verbatim
    archived: list[int] = []
    guarded, rep = apply_hierarchical_context_guard(
        msgs,
        max_ctx_tokens=4096,
        working_turns=4,
        optical_archive_fn=lambda evicted: archived.append(len(evicted)),
    )
    assert rep.triggered is True
    assert rep.archived_optically is True
    assert len(archived) == 1
    assert guarded[0]["content"] == "INVARIANT_SYS_PREFIX"
    assert rep.estimated_tokens_after < rep.estimated_tokens_before
    last_user = str(guarded[-1]["content"])
    assert "vegan" in last_user.lower()
    assert "src/config.py" in last_user
    assert "port 9090" in last_user.lower()
    assert len(extract_anchor_facts(msgs)) >= 2


def test_bm25_prefilter_and_json_projection() -> None:
    doc = (
        "Intro paragraph about colors. "
        "The backup archive uses AES-256 encryption on port 4444. "
        "Unrelated weather note about clouds. "
        "Footer line with copyright notice. "
        "Another unrelated line about music. "
        "Extra note about gardening."
    )
    picked = bm25_extract_sentences("AES-256 backup port", doc, max_sentences=3, max_chars=220)
    assert "AES-256" in picked and "4444" in picked
    assert len(picked) <= 220

    payload = {
        "uuid": "ignore-me",
        "empty": None,
        "balance": 812.40,
        "transactions": [
            {"title": "Coffee shop", "amount": 4.5},
            {"title": "Electric utility bill", "amount": 92.1},
        ],
    }
    proj = project_json_for_query("electric bill", payload, max_items=1)
    assert "ignore-me" not in proj
    assert "Electric utility bill" in proj
    assert "812.4" in proj


def test_grammars_exemplars_and_reflection_loop() -> None:
    for mode in ("tool_call", "json", "a2ui"):
        p = build_grammar_payload(mode)  # type: ignore[arg-type]
        assert "root" in p["grammar"]
        assert isinstance(p["json_schema"], dict)
    with pytest.raises(ValueError):
        build_grammar_payload("nope")  # type: ignore[arg-type]

    for hint in ("tool call", "json", "coding", "math", "fact check", "a2ui"):
        assert len(select_micro_exemplar(hint)) <= 280

    assert should_offer_reflection("Write a python function to sort dates")
    assert should_offer_reflection("Solve 2x + 5 = 17 step by step")


@pytest.mark.anyio
async def test_reflection_pass_improves_and_falls_back() -> None:
    async def _fix(_msgs: list[dict[str, str]]) -> str:
        return "x = 6"

    async def _fail(_msgs: list[dict[str, str]]) -> str:
        raise RuntimeError("boom")

    r1 = await run_reflection_pass("x = 5", "Solve 2x + 5 = 17", _fix)
    assert r1.improved is True and r1.final_answer == "x = 6"

    r2 = await run_reflection_pass("x = 5", "Solve 2x + 5 = 17", _fail)
    assert r2.improved is False and r2.final_answer == "x = 5" and r2.error == "boom"


def test_citations_cross_checker_and_golden_v3() -> None:
    corr = cross_check_sources(
        "Open source LLM runs on laptop",
        [
            {
                "title": "Open source LLM runs on laptop",
                "url": "https://siteone.org/a",
                "snippet": "An open source LLM runs smoothly on a laptop.",
            },
            {
                "title": "Laptop runs open source LLM locally",
                "url": "https://sitetwo.net/b",
                "snippet": "Users can run open source LLM models on a laptop.",
            },
        ],
    )
    assert corr.verdict == "corroborated"
    assert len(corr.independent_domains) == 2

    fake = cross_check_sources(
        "Miracle tea cures cancer overnight",
        [
            {
                "title": "Miracle tea claim is false and debunked",
                "url": "https://factcheck.org/tea",
                "snippet": "Claim is false and misleading with no evidence.",
            }
        ],
    )
    assert fake.verdict == "likely_misleading"
    assert fake.warnings

    assert len(GOLDEN_V3_CASES) == 36
    g3 = run_golden_v3_offline()
    assert g3["ok"] is True, g3["cases"]
    assert g3["passed"] == 36


@pytest.mark.anyio
async def test_gateway_frontier_routes_cold_tool_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    app = create_app()
    routes = {
        (m, r.path): r.endpoint
        for r in app.routes
        if hasattr(r, "endpoint") and hasattr(r, "methods")
        for m in (r.methods or ())
    }

    status = await routes[("GET", "/nadia/frontier/status")]()
    assert status["ok"] is True
    assert status["golden_v3_cases"] == 36

    cc = await routes[("POST", "/nadia/frontier/cross-check")](
        _make_request(
            "POST",
            "/nadia/frontier/cross-check",
            body={
                "claim": "Water boils at 100C at sea level",
                "sources": [
                    {
                        "title": "Water boils at 100C sea level",
                        "url": "https://physics.org/boil",
                        "snippet": "Water boils at 100C at standard sea level pressure.",
                    },
                    {
                        "title": "Boiling point of water 100C",
                        "url": "https://chem.edu/water",
                        "snippet": "At sea level water boils at 100C.",
                    },
                ],
            },
        )
    )
    assert cc["verdict"] == "corroborated"

    # COLD lazy tool registered cleanly
    assert "cross_check_claim" in DEFAULT_TOOL_MANAGER.specs


def test_frontier_cli_commands() -> None:
    runner = CliRunner()
    assert runner.invoke(cli_app, ["frontier", "status"]).exit_code == 0
    r_g3 = runner.invoke(cli_app, ["frontier", "golden-v3", "--json"])
    assert r_g3.exit_code == 0
    assert json.loads(r_g3.stdout)["passed"] == 36


def test_context_guard_hard_ceiling_shrinks_working_turns() -> None:
    msgs: list[dict[str, Any]] = [
        {"role": "system", "content": "SYS_KEEP_VERBATIM"},
        {
            "role": "user",
            "content": (
                "Remember: I am allergic to peanuts, service runs on port 54321, "
                "and never edit src/secret.py."
            ),
        },
        {"role": "assistant", "content": "Understood."},
    ]
    # 6 huge recent turns would exceed 4K budget even after keeping working_turns=6
    huge_chunk = "Detailed quarterly capacity planning notes on servers and cooling. " * 45
    for i in range(6):
        msgs.append({"role": "user", "content": f"Note {i}: {huge_chunk}"})
        msgs.append({"role": "assistant", "content": f"Summary {i}: {huge_chunk}"})
    msgs.append(
        {"role": "user", "content": "What am I allergic to, what port, and what file?"}
    )

    guarded, rep = apply_hierarchical_context_guard(
        msgs,
        max_ctx_tokens=4096,
        working_turns=6,
        reserve_reply_tokens=512,
    )
    assert rep.triggered is True
    assert rep.kept_working_turns <= 4
    assert rep.estimated_tokens_after <= 4096 - 512
    assert guarded[0]["content"] == "SYS_KEEP_VERBATIM"
    joined = str(guarded[-1]["content"])
    assert "peanuts" in joined.lower()
    assert "54321" in joined
    assert "src/secret.py" in joined


def test_context_guard_compresses_giant_single_turn_pasted_doc() -> None:
    filler_para = (
        "Annual logistics memo covering warehouse floor markings, pallet stacking angles, "
        "forklift inspection stickers, dock scheduling windows, and cardboard baler rules. "
    ) * 18
    blocks = [filler_para for _ in range(12)]
    blocks.insert(6, "IMPORTANT NOTICE: The emergency recovery code is ORION-9942.")
    giant_doc = "\n\n".join(blocks)
    question = "What is the emergency recovery code mentioned in the document?"
    msgs = [
        {"role": "system", "content": "You are a concise assistant."},
        {"role": "user", "content": f"{giant_doc}\n\n{question}"},
    ]

    guarded, rep = apply_hierarchical_context_guard(
        msgs,
        max_ctx_tokens=4096,
        working_turns=6,
        reserve_reply_tokens=512,
    )
    assert rep.triggered is True
    assert rep.estimated_tokens_before > 4096
    assert rep.estimated_tokens_after <= 4096 - 512
    final_user = str(guarded[-1]["content"])
    assert "ORION-9942" in final_user
    assert question in final_user


def test_context_guard_recovers_casual_fact_via_evicted_bm25_fallback() -> None:
    msgs: list[dict[str, Any]] = [
        {"role": "system", "content": "SYS_PREFIX"},
        {
            "role": "user",
            "content": (
                "Remember: I am allergic to peanuts, service runs on port 54321, "
                "and never modify src/secret.py. "
                "By the way, my favorite childhood bicycle was painted cobalt blue."
            ),
        },
        {"role": "assistant", "content": "Got it!"},
    ]
    filler = "Quarterly warehouse logistics, forklift battery logs, and dock inspections. " * 22
    for i in range(6):
        msgs.append({"role": "user", "content": f"Topic {i}: {filler}"})
        msgs.append({"role": "assistant", "content": f"Summary {i}: {filler}"})
    msgs.append(
        {
            "role": "user",
            "content": (
                "What am I allergic to, what port, what file, and what color was my "
                "favorite childhood bicycle?"
            ),
        }
    )

    guarded, rep = apply_hierarchical_context_guard(msgs, max_ctx_tokens=4096, working_turns=4)
    assert rep.triggered is True
    last_user = str(guarded[-1]["content"])
    assert "peanuts" in last_user.lower()
    assert "54321" in last_user
    assert "src/secret.py" in last_user
    assert "cobalt blue" in last_user.lower()
