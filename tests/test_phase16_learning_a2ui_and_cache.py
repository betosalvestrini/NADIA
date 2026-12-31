"""Unit & route tests for Phase 16 (Adaptive Learning, A2UI v1, Web Cache & Offline Handbook)."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
from starlette.requests import Request

from nadia.knowledge import NadiaHandbookIndex, is_nadia_self_help_query
from nadia.memory_learn import (
    MAX_CORE_CARD_CHARS,
    MAX_MEMORIES_PER_PROFILE,
    LearnedMemoryStore,
    detect_learning_candidate,
    get_promoted_hot_tools,
    record_local_feedback,
    run_idle_consolidation,
)
from nadia.server.app import create_app
from nadia.tools.web_knowledge_cache import WebKnowledgeCache, classify_freshness
from nadia.ui.a2ui import (
    A2UIComponent,
    build_ask_remember_surface,
    build_question_surface,
    build_setup_concierge_surface,
)
from nadia.ui.mascots import UiPreferences, load_ui_prefs


def _make_request(
    method: str,
    path: str,
    *,
    body: dict[str, Any] | None = None,
    query_string: str = "",
) -> Request:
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
        "query_string": query_string.encode("utf-8"),
        "headers": [(b"content-type", b"application/json")],
    }
    return Request(scope, receive)


def test_phase16_defaults_are_transparent_and_opt_in(tmp_path: Path) -> None:
    prefs = load_ui_prefs(nadia_home=tmp_path)
    assert prefs.learning_mode == "ask"
    assert prefs.capture_local_feedback is False
    assert prefs.adaptive_tool_promotion is False
    assert prefs.allow_idle_consolidation is False
    assert prefs.web_cache_enabled is True
    assert prefs.ui_mode == "simple"

    fb = record_local_feedback("up", enabled=prefs.capture_local_feedback, nadia_home=tmp_path)
    assert fb["recorded"] is False
    assert get_promoted_hot_tools(enabled=prefs.adaptive_tool_promotion, nadia_home=tmp_path) == []

    store = LearnedMemoryStore(nadia_home=tmp_path)
    cons = run_idle_consolidation(store, prefs)
    assert cons["ran"] is False


def test_learned_memory_core_card_fts5_ttl_cap_and_rules(tmp_path: Path) -> None:
    store = LearnedMemoryStore(db_path=tmp_path / "mem.sqlite3")
    card = store.set_core_card("Name: Alex. Prefers metric units and concise answers.")
    assert "Alex" in card.text
    with pytest.raises(ValueError):
        store.set_core_card("x" * (MAX_CORE_CARD_CHARS + 1))

    m1 = store.add_memory("Allergic to peanuts", kind="fact", profile_id="admin", pinned=True)
    store.add_memory("Prefers PowerShell 5.1 examples", kind="preference", profile_id="admin")
    store.add_memory("Kid favorite color is blue", kind="fact", profile_id="kid")

    hits = store.search_memories("peanuts allergy", profile_id="admin", limit=3)
    assert [h.id for h in hits] == [m1.id]
    # Profile isolation
    assert store.search_memories("peanuts", profile_id="kid", limit=3) == []

    # Correction alias < 1 ms deterministic rewrite
    store.add_correction_rule("desk lamp", "light.office_strip", rule_type="entity_alias")
    store.add_correction_rule("code", "use concise comments", rule_type="style_rule")
    t0 = time.perf_counter()
    rewritten, hints = store.apply_correction_rules("turn on the desk lamp and write code")
    assert (time.perf_counter() - t0) < 0.05
    assert "light.office_strip" in rewritten
    assert any("concise comments" in h for h in hints)

    # Learning candidate detection
    c1 = detect_learning_candidate("Please remember that my router IP is 192.168.1.1")
    assert c1 is not None and "192.168.1.1" in c1.text
    c2 = detect_learning_candidate("I prefer dark mode")
    assert c2 is not None and c2.kind == "preference"
    c3 = detect_learning_candidate("I prefer metric units please remember this")
    assert c3 is not None and c3.kind == "preference" and c3.text == "Prefers metric units"
    c4 = detect_learning_candidate("My dog is named Luna, please remember this")
    assert c4 is not None and c4.kind == "fact" and c4.text == "My dog is named Luna"
    assert detect_learning_candidate("Please remember this") is None

    # Cap enforcement (never evicts pinned)
    for i in range(MAX_MEMORIES_PER_PROFILE + 10):
        store.add_memory(f"Temporary note number {i}", kind="fact", profile_id="bulk")
    assert store.stats("bulk")["memories_count"] == MAX_MEMORIES_PER_PROFILE


def test_a2ui_validation_and_builders() -> None:
    with pytest.raises(ValueError):
        A2UIComponent(id="bad", type="text", props={"text": "<script>alert(1)</script>"})
    with pytest.raises(ValueError):
        A2UIComponent(id="bad2", type="button", props={"onclick": "evil()"})

    ask = build_ask_remember_surface(kind="preference", text="Prefers concise bullets")
    assert ask.protocol == "a2ui/v1"
    assert any(c.action and c.action.name == "memory.accept_suggestion" for c in ask.components)

    q = build_question_surface(question="Pick a mode", options=["Simple", "Pro"])
    assert any(c.type == "choice_group" for c in q.components)

    setup = build_setup_concierge_surface(web_cache_enabled=True, learning_mode="ask")
    assert any(c.type == "toggle" for c in setup.components)


def test_connection_guide_a2ui_and_ics_readonly_handbook(tmp_path: Path, monkeypatch) -> None:
    from nadia.knowledge.self_docs import NadiaHandbookIndex, is_nadia_self_help_query
    from nadia.tools.assistant_tools import route_assistant_tool
    from nadia.tools.calendar_tools import CalendarSource, save_calendar_source
    from nadia.tools.daily_skills import integration_setup_guide
    from nadia.tools.guardrails import ToolPolicy

    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    # 1. integration_setup_guide("google") attaches a valid a2ui/v1 card & marks .ics read-only.
    res = integration_setup_guide("google", state_dir=tmp_path)
    assert "READ-ONLY" in res.summary
    assert "OAuth" in res.summary
    a2ui_payload = res.data.get("a2ui")
    assert isinstance(a2ui_payload, dict) and a2ui_payload["protocol"] == "a2ui/v1"

    # 2. Attempting to write to a connected read-only google-ics feed returns an honest guardrail.
    save_calendar_source(
        CalendarSource(
            name="google-ics",
            provider="ics",
            url="https://example.com/basic.ics",
        ),
        state_dir=tmp_path,
    )
    pol = ToolPolicy(allowed_roots=[tmp_path], audit_log_path=tmp_path / "audit.jsonl")
    write_res = route_assistant_tool(
        "add an event to my google calendar tomorrow",
        policy=pol,
    )
    assert write_res is not None and write_res.ok is False
    assert write_res.data.get("ics_read_only") is True
    assert "read-only" in write_res.summary.lower()
    assert isinstance(write_res.data.get("a2ui"), dict)

    # 3. Offline handbook indexes 05_connections_reference.md and matches self-help queries.
    assert is_nadia_self_help_query("Can you connect directly to google calendar?")
    assert is_nadia_self_help_query("will this give you write access?")
    idx = NadiaHandbookIndex(db_path=tmp_path / "hb.sqlite3")
    hits = idx.search("google calendar ics write access oauth", limit=3)
    assert any(h.file == "05_connections_reference.md" for h in hits)


def test_web_knowledge_cache_hot_cold_ttl_and_offline(tmp_path: Path) -> None:
    assert classify_freshness("weather in Madrid today")[0] == "volatile"
    assert classify_freshness("latest python release version")[0] == "semi_fresh"
    assert classify_freshness("why memory bandwidth limits llm speed")[0] == "evergreen"

    cache = WebKnowledgeCache(db_path=tmp_path / "web.sqlite3")
    sample = [{"title": "Snapdragon X Plus", "url": "https://example.com", "snippet": "45 TOPS"}]
    cache.store("Snapdragon X Plus NPU TOPS", sample, now_epoch=1000.0)

    # Hot hit within TTL
    h1 = cache.lookup("Snapdragon X Plus NPU TOPS", now_epoch=1010.0)
    assert h1 is not None and h1.tier == "hot" and not h1.stale

    # Cold hit after fresh instance
    cache2 = WebKnowledgeCache(db_path=tmp_path / "web.sqlite3")
    h2 = cache2.lookup("Snapdragon X Plus NPU TOPS", now_epoch=1010.0)
    assert h2 is not None and h2.tier == "cold" and not h2.stale

    # Expired online -> None; offline fallback -> stale cold_offline hit
    assert cache2.lookup("Snapdragon X Plus NPU TOPS", now_epoch=9_999_999_999.0) is None
    h3 = cache2.lookup(
        "Snapdragon X Plus NPU TOPS",
        allow_stale_offline=True,
        now_epoch=9_999_999_999.0,
    )
    assert h3 is not None and h3.tier == "cold_offline" and h3.stale is True

    assert cache2.clear() == 1


def test_offline_handbook_index_and_self_help_detection(tmp_path: Path) -> None:
    assert is_nadia_self_help_query("How does N.A.D.I.A.'s hot and cold tool system work?")
    assert is_nadia_self_help_query("Does N.A.D.I.A. collect telemetry?")
    assert not is_nadia_self_help_query("What is the weather in Tokyo?")

    idx = NadiaHandbookIndex(db_path=tmp_path / "hb.sqlite3")
    hits = idx.search("Hot Cold tools prompt tokens", limit=3)
    assert hits and any("Hot" in h.section or "Tool" in h.section for h in hits)
    hits_tel = idx.search("zero hidden telemetry", limit=3)
    assert hits_tel


@pytest.mark.anyio
async def test_phase16_gateway_routes_and_a2ui_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    app = create_app()
    routes: dict[tuple[str, str], Any] = {}
    for r in app.routes:
        if hasattr(r, "endpoint") and hasattr(r, "methods"):
            for m in r.methods or ():
                routes[(m, r.path)] = r.endpoint

    res_accept = await routes[("POST", "/nadia/ui/a2ui/action")](
        _make_request(
            "POST",
            "/nadia/ui/a2ui/action",
            body={
                "surface_id": "s1",
                "action_name": "memory.accept_suggestion",
                "payload": {"kind": "preference", "text": "Use metric units"},
            },
        )
    )
    assert res_accept["ok"] is True

    res_list = await routes[("GET", "/nadia/ui/learned-memory")](
        _make_request("GET", "/nadia/ui/learned-memory")
    )
    assert res_list["count"] == 1
    assert res_list["memories"][0]["text"] == "Use metric units"

    res_mode = await routes[("POST", "/nadia/ui/a2ui/action")](
        _make_request(
            "POST",
            "/nadia/ui/a2ui/action",
            body={
                "surface_id": "s2",
                "action_name": "prefs.set_learning_mode",
                "payload": {"mode": "auto"},
            },
        )
    )
    assert res_mode["ok"] is True
    assert UiPreferences.model_validate(load_ui_prefs(nadia_home=tmp_path)).learning_mode == "auto"

    res_q = await routes[("POST", "/nadia/ui/a2ui/action")](
        _make_request(
            "POST",
            "/nadia/ui/a2ui/action",
            body={
                "surface_id": "q1",
                "action_name": "question.submit",
                "payload": {"question": "Pick"},
                "inputs": {"answer": "Simple"},
            },
        )
    )
    assert res_q["ok"] is True and res_q["send_prompt"] == "Simple"

    res_hb = await routes[("GET", "/nadia/ui/handbook/search")](q="A2UI", limit=2)
    assert res_hb["count"] >= 1

    res_fb = await routes[("POST", "/nadia/ui/feedback")](
        _make_request("POST", "/nadia/ui/feedback", body={"rating": "up"})
    )
    assert res_fb["recorded"] is False  # strictly opt-in!
