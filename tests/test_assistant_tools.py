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

    assert should_auto_web_search("What are Florence Pugh's MCU appearances?") is True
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
