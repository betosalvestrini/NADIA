"""Unit tests for N.A.D.I.A. everyday assistant tools, default prompt & auto web search."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from nadia.server.app import create_app
from nadia.tools import (
    ToolExecutionResult,
    add_note,
    add_reminder,
    build_nadia_system_prompt,
    calculate,
    complete_reminder,
    delete_note,
    get_current_datetime,
    get_device_status,
    list_available_tools,
    list_notes,
    list_reminders,
    list_timers,
    route_assistant_tool,
    set_timer,
    should_auto_web_search,
)


def test_calculate_and_unit_conversion() -> None:
    assert calculate("2 + 3 * 4").data["result"] == 14
    assert calculate("15% of 80").data["result"] == 12.0
    conv = calculate("convert 25 C to F")
    assert conv.ok is True
    assert abs(conv.data["result"] - 77.0) < 0.01
    assert calculate("10 km to mi").ok is True
    assert calculate("__import__('os').system('echo hi')").ok is False


def test_notes_reminders_timers_persistence(tmp_path) -> None:
    state = tmp_path / "assistant_state.json"

    n1 = add_note("buy coffee beans", state_path=state)
    assert n1.ok is True
    assert len(list_notes(state_path=state).data["notes"]) == 1
    assert delete_note(1, state_path=state).ok is True
    assert len(list_notes(state_path=state).data["notes"]) == 0

    r1 = add_reminder("call mom", when="tomorrow", state_path=state)
    assert r1.ok is True
    assert len(list_reminders(state_path=state).data["reminders"]) == 1
    assert complete_reminder(1, state_path=state).ok is True
    assert len(list_reminders(state_path=state).data["reminders"]) == 0

    t1 = set_timer(300, label="tea", state_path=state)
    assert t1.ok is True
    timers = list_timers(state_path=state).data["timers"]
    assert len(timers) == 1
    assert timers[0]["label"] == "tea"
    assert timers[0]["remaining_seconds"] > 290


def test_datetime_status_and_router(tmp_path) -> None:
    state = tmp_path / "state.json"
    dt_res = get_current_datetime()
    assert dt_res.ok is True
    assert "It is " in dt_res.summary

    st_res = get_device_status()
    assert st_res.ok is True
    assert st_res.data["free_ram_gib"] > 0

    assert len(list_available_tools()) >= 7
    assert route_assistant_tool("What time is it right now?", state_path=state) is not None
    assert route_assistant_tool("Remind me to stretch", state_path=state).tool == "add_reminder"
    assert route_assistant_tool("List my reminders", state_path=state).tool == "list_reminders"
    t_res = route_assistant_tool("Set a timer for 5 minutes for tea", state_path=state)
    assert t_res is not None and t_res.tool == "set_timer"
    q_pugh = "What are Florence Pugh's MCU appearances?"
    assert route_assistant_tool(q_pugh, state_path=state) is None

    mocked = ToolExecutionResult(tool="get_weather", summary="Madrid: Clear sky, 4.0°C.")
    with patch("nadia.tools.assistant_tools.get_weather", return_value=mocked) as mock_wx:
        wx = route_assistant_tool("What is the current weather in Madrid?", state_path=state)
        assert wx is not None and "Madrid" in wx.summary
        mock_wx.assert_called_once()


def test_system_prompt_and_auto_web_search() -> None:
    p_text = build_nadia_system_prompt(voice_mode=False, model_id="qwen3.5-2b-mtp-q4")
    assert "N.A.D.I.A." in p_text
    assert "weather" in p_text
    assert "notes, reminders, and timers" in p_text

    p_voice = build_nadia_system_prompt(voice_mode=True)
    assert "speaking aloud" in p_voice
    assert "no markdown" in p_voice.lower()
    assert "never claim you cannot find information" in p_voice.lower()

    assert should_auto_web_search("What are Florence Pugh's MCU appearances?") is True
    assert should_auto_web_search("Has Florence Pugh appeared in any MCU movies?") is True
    assert should_auto_web_search("Tell me about Florence Pugh MCU movies") is True
    assert should_auto_web_search("Florence Pugh MCU appearances") is True
    assert should_auto_web_search("What can you do?") is False
    assert should_auto_web_search("hello") is False
    assert should_auto_web_search("Write a Python function to sort a list") is False
    assert should_auto_web_search("What is the weather in Madrid?", tool_handled=True) is False


def test_gateway_tools_and_health_endpoints() -> None:
    app = create_app(
        web_search_mode="auto",
        assistant_tools_enabled=True,
        default_system_prompt=True,
    )
    client = TestClient(app)
    health = client.get("/health").json()
    assert health["web_search_mode"] == "auto"
    assert health["web_search_enabled"] is True
    assert health["assistant_tools_enabled"] is True
    assert health["default_system_prompt"] is True

    tools_resp = client.get("/nadia/tools").json()
    assert tools_resp["count"] >= 7

    run_resp = client.post("/nadia/tools/run", json={"query": "convert 0 C to F"}).json()
    assert run_resp["matched"] is True
    assert "32.00" in run_resp["result"]["summary"]


def test_enrich_wikipedia_hit_preserves_matched_snippet() -> None:
    from nadia.tools.web_search import SearchResult, _enrich_wikipedia_hit

    item = SearchResult(
        title="Florence Pugh",
        url="https://en.wikipedia.org/wiki/Florence_Pugh",
        snippet="Pugh starred as Yelena Belova in MCU films Black Widow and Thunderbolts.",
        source="wikipedia",
    )
    with patch(
        "nadia.tools.web_search._fetch_wikipedia_extract",
        return_value=(
            "Florence Pugh (born 3 January 1996) is an English actress known for "
            "Midsommar and Little Women."
        ),
    ):
        enriched = _enrich_wikipedia_hit(None, item, query="Florence Pugh MCU appearances")  # type: ignore[arg-type]
    assert "Yelena Belova" in enriched.snippet
    assert "Thunderbolts" in enriched.snippet
    assert "English actress" in enriched.snippet


def test_multiturn_injects_context_before_latest_user_message() -> None:
    from unittest.mock import AsyncMock, MagicMock

    from nadia_profiler import StorageClass, simulate_profile

    from nadia.catalog.recommender import find_model
    from nadia.deploy.planner import create_deployment_plan
    from nadia.tools.web_search import SearchResult

    profile = simulate_profile(16, StorageClass.NVME, channels=2)
    qwen = find_model("qwen2.5-1.5b-q4")
    assert qwen is not None
    plan = create_deployment_plan(qwen, profile, mode="serve")
    app = create_app(
        plan=plan,
        profile=profile,
        upstream_url="http://127.0.0.1:18081",
        web_search_mode="always",
        assistant_tools_enabled=True,
        default_system_prompt=True,
    )
    client = TestClient(app)

    fake_hits = [
        SearchResult(
            title="Yelena Belova",
            url="https://en.wikipedia.org/wiki/Yelena_Belova",
            snippet="Florence Pugh played Yelena Belova in Black Widow and Hawkeye.",
            source="wikipedia",
        )
    ]
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "id": "cmpl-2",
        "choices": [{"message": {"role": "assistant", "content": "Black Widow and Hawkeye."}}],
        "usage": {"completion_tokens": 5},
    }
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value=mock_resp)
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)

    with (
        patch("nadia.server.app.search_web_live", return_value=fake_hits),
        patch("nadia.server.chat_proxy.httpx.AsyncClient", return_value=mock_client),
    ):
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "qwen2.5-1.5b-q4",
                "messages": [
                    {"role": "user", "content": "What can you do?"},
                    {"role": "assistant", "content": "I can help with everyday tasks."},
                    {"role": "user", "content": "What are Florence Pugh's MCU appearances?"},
                ],
            },
        )
    assert resp.status_code == 200
    sent_msgs = mock_client.post.call_args.kwargs["json"]["messages"]
    assert sent_msgs[-1]["role"] == "user"
    assert "[WEB SEARCH FACTS" in sent_msgs[-1]["content"]
    assert "Black Widow and Hawkeye" in sent_msgs[-1]["content"]


def test_stt_homophone_and_followup_query_resolution() -> None:
    from nadia.tools import (
        build_nadia_system_prompt,
        normalize_stt_query,
        resolve_followup_search_query,
    )

    p_voice = build_nadia_system_prompt(voice_mode=True)
    assert "speech-to-text" in p_voice.lower()
    assert "lease" in p_voice.lower()

    assert normalize_stt_query("What is the whether in Madrid?") == "What is the weather in Madrid?"
    assert normalize_stt_query("Can you lease her MCU appearances?") == (
        "Can you list her MCU appearances?"
    )

    conv = [
        {"role": "user", "content": "Who is Florence Pugh?"},
        {"role": "assistant", "content": "Florence Pugh is an English actress."},
        {"role": "user", "content": "Can you lease her MCU appearances?"},
    ]
    resolved = resolve_followup_search_query(conv, "Can you lease her MCU appearances?")
    assert "Florence Pugh" in resolved
    assert "list" in resolved.lower()
    assert "lease" not in resolved.lower()

    standalone = resolve_followup_search_query(
        [{"role": "user", "content": "What are Florence Pugh's MCU appearances?"}],
        "What are Florence Pugh's MCU appearances?",
    )
    assert standalone == "What are Florence Pugh's MCU appearances?"


def test_context_weather_umbrella_and_new_everyday_tools(tmp_path) -> None:
    from nadia.tools import days_until, should_auto_web_search

    state = tmp_path / "state.json"
    assert should_auto_web_search("Okay, can you do that for me?") is False
    assert should_auto_web_search("Yes please") is False
    assert should_auto_web_search("What about tomorrow?") is False

    msgs = [
        {"role": "user", "content": "Can you tell me the current weather in Madrid?"},
        {"role": "assistant", "content": "The weather in Madrid is 1.2°C and partly cloudy."},
        {"role": "user", "content": "If I go out today, am I going to need an umbrella?"},
    ]
    mock_wx = ToolExecutionResult(
        tool="get_weather",
        summary="Current weather in Madrid: 0% rain. No, you do not need an umbrella today.",
    )
    with patch("nadia.tools.assistant_tools.get_weather", return_value=mock_wx) as m_wx:
        r2 = route_assistant_tool(
            "If I go out today, am I going to need an umbrella?",
            state_path=state,
            messages=msgs,
        )
        assert r2 is not None and r2.tool == "get_weather"
        m_wx.assert_called_with("Madrid", state_path=state)

        msgs_confirm = [
            *msgs,
            {"role": "assistant", "content": "Check hourly rain forecasts."},
            {"role": "user", "content": "Okay, can you do that for me?"},
        ]
        r3 = route_assistant_tool(
            "Okay, can you do that for me?",
            state_path=state,
            messages=msgs_confirm,
        )
        assert r3 is not None and r3.tool == "get_weather"

    assert days_until("What day is tomorrow?").ok is True
    assert "day(s) until" in days_until("How many days until New Year?").summary

    mock_fx = ToolExecutionResult(tool="convert_currency", summary="100 USD is about 93.44 EUR.")
    with patch("nadia.tools.assistant_tools.convert_currency", return_value=mock_fx):
        fx = route_assistant_tool("convert 100 USD to EUR", state_path=state)
        assert fx is not None and fx.tool == "convert_currency"

    mock_def = ToolExecutionResult(tool="define_word", summary="ephemeral (adj): short-lived.")
    with patch("nadia.tools.assistant_tools.define_word", return_value=mock_def):
        df = route_assistant_tool("Define ephemeral", state_path=state)
        assert df is not None and df.tool == "define_word"

    mock_news = ToolExecutionResult(tool="get_news_headlines", summary="Top news: Headline A.")
    with patch("nadia.tools.assistant_tools.get_news_headlines", return_value=mock_news):
        nw = route_assistant_tool("What's in the news today?", state_path=state)
        assert nw is not None and nw.tool == "get_news_headlines"
