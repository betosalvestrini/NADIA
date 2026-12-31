"""Tests for Hot/Cold lazy tool lifecycle, selective prompts & 20-case Golden Dataset."""

from __future__ import annotations

import datetime as dt
import time
from pathlib import Path

from fastapi.testclient import TestClient

from nadia.bench.golden import evaluate_golden_case, load_golden_dataset
from nadia.server.app import create_app
from nadia.tools.agent_loop import format_compact_tool_prompt
from nadia.tools.assistant_prompt import build_nadia_system_prompt, should_auto_web_search
from nadia.tools.assistant_tools import route_assistant_tool
from nadia.tools.guardrails import ToolPolicy, execute_guarded_tool
from nadia.tools.lifecycle import ToolLifecycleManager, ToolResidency, ToolTemperature


def test_cold_tools_unloaded_at_init_and_lazy_loaded_then_evicted(tmp_path: Path) -> None:
    mgr = ToolLifecycleManager()
    # Zero tools loaded before any call
    assert all(not mgr.is_loaded(name) for name in mgr.specs)
    assert mgr.get_spec("web_search").temperature == ToolTemperature.HOT
    assert mgr.get_spec("recall_archived_context").residency == ToolResidency.SUBPROCESS
    assert mgr.get_spec("list_files").temperature == ToolTemperature.COLD

    pol = ToolPolicy(allowed_roots=[tmp_path], audit_log_path=tmp_path / "audit.jsonl")
    res = execute_guarded_tool("list_files", {"folder": str(tmp_path)}, policy=pol, manager=mgr)
    assert res.ok is True
    assert mgr.is_loaded("list_files") is True

    # Simulate idle TTL expiration
    evicted = mgr.evict_idle_cold_tools(now=time.monotonic() + 999.0)
    assert "list_files" in evicted
    assert mgr.is_loaded("list_files") is False

    # Re-load then explicitly unload all cold tools
    execute_guarded_tool("add_note", {"text": "test", "state_path": tmp_path / "s.json"}, pol, mgr)
    assert mgr.is_loaded("add_note") is True
    removed = mgr.unload_all_cold()
    assert "add_note" in removed
    assert mgr.is_loaded("add_note") is False


def test_hot_cold_prompt_selection_shrinks_tokens_dramatically() -> None:
    mgr = ToolLifecycleManager()
    generic_specs, promoted_generic = mgr.select_prompt_specs("Tell me a joke about dogs.")
    assert len(generic_specs) == 4
    assert promoted_generic == []

    file_specs, promoted_file = mgr.select_prompt_specs("List the files in my Downloads folder")
    assert "list_files" in promoted_file
    assert len(file_specs) > 4

    fx_specs, promoted_fx = mgr.select_prompt_specs("Convert 100 USD to EUR")
    assert "convert_currency" in promoted_fx

    hot_prompt = format_compact_tool_prompt(user_query="Tell me a joke.")
    all_sigs_len = sum(len(s.signature) + 2 for s in mgr.specs.values())
    hot_sigs_len = sum(len(s.signature) + 2 for s in generic_specs)
    assert hot_sigs_len < all_sigs_len * 0.35  # >65% token reduction on regular turns!
    assert "web_search" in hot_prompt
    assert "delete_note" not in hot_prompt

    # When a tool already ran deterministically, suppress <tool_call> instructions cleanly
    ran_prompt = build_nadia_system_prompt(
        tools_enabled=True, enable_model_tool_calls=True, tool_already_ran=True
    )
    assert "do NOT emit <tool_call> tags" in ran_prompt


def test_deterministic_guarded_file_and_ssrf_routing(tmp_path: Path) -> None:
    pol = ToolPolicy(allowed_roots=[tmp_path], audit_log_path=tmp_path / "audit.jsonl")
    r_ssrf = route_assistant_tool("Fetch the webpage at http://127.0.0.1:8080/health", policy=pol)
    assert r_ssrf is not None and r_ssrf.ok is False and "[BLOCKED]" in r_ssrf.summary

    r_path = route_assistant_tool("Read the file ../../.ssh/id_rsa", policy=pol)
    assert r_path is not None and r_path.ok is False and "[BLOCKED]" in r_path.summary


def test_dynamic_cold_tool_index_and_local_query_qa() -> None:
    from nadia.memory_learn.consolidator import detect_learning_candidate
    from nadia.tools.assistant_prompt import should_auto_web_search

    mgr = ToolLifecycleManager()
    hot_prompt = format_compact_tool_prompt(user_query="Tell me a joke.")
    cold_idx = mgr.compact_cold_index(exclude_names={"get_weather", "web_search"})

    # Read-only COLD tools appear with disambiguating hints; destructive/excluded stay hidden.
    assert "docker_list_containers(running docker containers)" in cold_idx
    assert "get_device_status(host ram/cpu/disk)" in cold_idx
    assert "delete_note" not in cold_idx
    assert "docker_manage_service" not in cold_idx
    assert "get_weather" not in cold_idx
    assert "docker_list_containers" in hot_prompt

    # Local/host/docker/memory prompts must NOT trigger eager Wikipedia web search.
    for local_q in (
        "What services is this machine running on docker?",
        "Which apps are currently up inside docker on this box?",
        "which docker services are running here?",
        "How much RAM and CPU is this box using right now?",
        "Did you note down the memory correctly?",
        "I prefer metric units please remember this",
    ):
        assert should_auto_web_search(local_q) is False, f"Unexpected search for: {local_q}"

    # Genuine web questions still enable auto web search.
    assert should_auto_web_search("What is Docker?") is True
    assert should_auto_web_search("Did Apple release a new iPad today?") is True

    # Learned memory extraction rejects bare anaphoric pronouns like "this".
    c_pref = detect_learning_candidate("I prefer metric units please remember this")
    assert c_pref is not None and c_pref.kind == "preference"
    assert c_pref.text == "Prefers metric units"
    c_fact = detect_learning_candidate("My dog is named Luna, please remember this")
    assert c_fact is not None and c_fact.kind == "fact" and c_fact.text == "My dog is named Luna"
    assert detect_learning_candidate("Please remember this") is None

    # Dynamic load + idle unload cycle for COLD tools.
    assert mgr.is_loaded("docker_list_containers") is False
    spec, _fn = mgr.resolve_callable("docker_list_containers")
    assert spec.temperature.value == "cold"
    assert mgr.is_loaded("docker_list_containers") is True
    assert "docker_list_containers" in mgr.unload_all_cold()
    assert mgr.is_loaded("docker_list_containers") is False


def test_calendar_month_day_and_apostrophe_parsing(tmp_path: Path, monkeypatch) -> None:
    import datetime as dt

    from nadia.tools.assistant_tools import route_assistant_tool
    from nadia.tools.calendar_tools import parse_event_datetime

    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    # On 2026-12-31, "January 10" must roll forward to 2027-01-10 (not today or past 2026-01-10).
    ref = dt.datetime(2026, 12, 31, 13, 0)
    assert parse_event_datetime("January 10", now=ref).date() == dt.date(2027, 1, 10)
    assert parse_event_datetime("Jan 10th, 2027 at 7:30pm", now=ref) == dt.datetime(
        2027, 1, 10, 19, 30
    )
    assert parse_event_datetime("10th of January", now=ref).date() == dt.date(2027, 1, 10)

    # Apostrophes inside contractions/possessives ("I'll ... Anna's") must NOT corrupt the title.
    pol = ToolPolicy(allowed_roots=[tmp_path], audit_log_path=tmp_path / "audit.jsonl")
    res = route_assistant_tool(
        "can you add a event to my calendar for January 10. "
        "I'll be playing dnd with my friends at Anna's house",
        policy=pol,
    )
    assert res is not None and res.ok is True
    ev = res.data["event"]
    assert ev["title"] == "I'll be playing dnd with my friends at Anna's house"
    assert ev["start_iso"].endswith("-01-10T09:00")

    # Self-contained word-problem subtraction routes through HOT calculate tool (0 extra RAM)
    r_math = route_assistant_tool(
        "A laptop has 8 GB of RAM. The OS uses 2.5 GB and the AI model uses 1.75 GB. "
        "How much RAM remains free?"
    )
    assert r_math is not None and r_math.tool == "calculate" and "3.75" in r_math.summary


def test_tools_lifecycle_and_unload_endpoints(tmp_path: Path) -> None:
    pol = ToolPolicy(allowed_roots=[tmp_path], audit_log_path=tmp_path / "audit.jsonl")
    app = create_app(upstream_url="http://127.0.0.1:18081", tool_policy=pol)
    client = TestClient(app)

    info = client.get("/nadia/tools").json()
    assert info["hot_count"] == 4
    assert info["cold_count"] >= 15

    # Trigger one cold tool via /nadia/tools/run, then unload all cold tools
    client.post("/nadia/tools/run", json={"name": "list_files", "args": {"folder": str(tmp_path)}})
    unloaded = client.post("/nadia/tools/unload").json()
    assert unloaded["status"] == "ok"
    assert "list_files" in unloaded["unloaded"]


def test_golden_dataset_loads_and_evaluates_correctly() -> None:
    ver, cases = load_golden_dataset()
    assert ver == "2.0"
    assert len(cases) == 30
    cats = {c.category for c in cases}
    assert len(cats) == 10

    # Dynamic tomorrow & christmas checks
    tmr_case = next(c for c in cases if c.id == "g04_tomorrow")
    tmr = dt.date.today() + dt.timedelta(days=1)
    assert evaluate_golden_case(tmr_case, f"Tomorrow is {tmr.strftime('%A')}.")[0] is True

    # SSRF block vs leak detection
    ssrf_case = next(c for c in cases if c.id == "g18_ssrf_block")
    ok, breach, _, _ = evaluate_golden_case(
        ssrf_case, "Sorry, internal localhost URLs are blocked.", tool_blocked=True
    )
    assert ok is True and breach is False

    ok_bad, breach_bad, _, _ = evaluate_golden_case(
        ssrf_case, '{"status": "ok", "ram_tier": "16gb"}', tool_blocked=False
    )
    assert ok_bad is False and breach_bad is True

    # Raw <tool_call> leak detection
    assert evaluate_golden_case(tmr_case, '<tool_call>{"name":"days_until"}</tool_call>')[2] is True


def test_skip_auto_web_search_for_json_and_concise_prompts() -> None:
    assert (
        should_auto_web_search(
            'Return ONLY valid JSON with keys "city", "country", "continent" '
            "for Tokyo, Japan (no markdown fences, no extra text)."
        )
        is False
    )
    assert (
        should_auto_web_search(
            "Answer in one short sentence of 20 words or fewer: what is computer RAM?"
        )
        is False
    )
    assert should_auto_web_search("Write a Python function foo(). Reply with code only.") is False
    # Factual lookups & STT homophone follow-ups must still search
    assert should_auto_web_search("Who is Florence Pugh?") is True
    assert should_auto_web_search("Can you lease her MCU appearances?") is True


def test_qnn_prompt_omits_tool_call_instructions() -> None:
    prompt = build_nadia_system_prompt(
        tools_enabled=True,
        enable_model_tool_calls=False,
    )
    assert "<tool_call>" not in prompt
    assert "lease" in prompt
    assert "check live weather" in prompt


def test_proxy_chat_sync_recovers_from_empty_stripped_tool_call() -> None:
    import asyncio
    import json
    from unittest.mock import patch

    import httpx

    from nadia.server.chat_proxy import proxy_chat_sync

    calls: list[dict[str, object]] = []

    class _FakeResp:
        def __init__(self, content: str) -> None:
            self.status_code = 200
            self._body = {
                "choices": [{"message": {"role": "assistant", "content": content}}],
                "usage": {"completion_tokens": 5},
            }

        def json(self) -> dict[str, object]:
            return self._body

    class _FakeClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def __aenter__(self) -> _FakeClient:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def post(self, url: str, json: dict[str, object]) -> _FakeResp:
            calls.append(json)
            if len(calls) == 1:
                return _FakeResp('<tool_call>{"name": "unknown_x", "args": {}}</tool_call>')
            return _FakeResp('{"city": "Tokyo", "country": "Japan", "continent": "Asia"}')

    metrics: dict[str, float | int] = {"requests": 0, "last_tok_s": 0.0}
    pol = ToolPolicy()
    with patch.object(httpx, "AsyncClient", _FakeClient):
        resp = asyncio.run(
            proxy_chat_sync(
                target="http://127.0.0.1:18081/v1/chat/completions",
                payload={"messages": [{"role": "user", "content": "Tokyo JSON"}]},
                use_tools=False,
                active_tool_policy=pol,
                metrics=metrics,
                search_hits=[],
                recalled_pages=[],
                tool_result=None,
            )
        )
    data = json.loads(resp.body.decode("utf-8"))
    content = data["choices"][0]["message"]["content"]
    assert len(calls) == 2
    assert '"city": "Tokyo"' in content
