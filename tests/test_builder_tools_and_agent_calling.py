"""Tests for chat-callable builder COLD tools & persona agent <tool_call> prompting."""

from __future__ import annotations

from pathlib import Path

from nadia.agents.catalog import install_prebuilt_agent
from nadia.tools.agent_loop import format_agent_tool_prompt
from nadia.tools.builder_tools import (
    configure_dashboard_widget,
    create_connector_draft,
    create_custom_tool,
    delete_custom_tool_entry,
    list_connectors_tool,
    list_custom_tools,
    list_dashboard_widgets,
)
from nadia.tools.custom_tools import load_custom_tools, make_custom_tool_callable
from nadia.tools.lifecycle import LazyToolSpec, ToolLifecycleManager, ToolTemperature
from nadia.tools.sandbox_tools import ToolPolicy, ToolRiskTier


def test_create_list_execute_and_delete_custom_tool(tmp_path: Path) -> None:
    # Formula tool
    res = create_custom_tool(
        name="tip_calc",
        description="Calculate a tip amount from bill and percentage.",
        kind="formula",
        params="bill, pct",
        expression="bill * pct / 100",
        template="Tip on {bill} at {pct}% is {result}",
        keywords="tip, gratuity",
        state_dir=tmp_path,
    )
    assert res.ok is True
    assert "tip_calc(bill, pct)" in res.summary

    # SSRF rejection for private http_get URL
    bad_http = create_custom_tool(
        name="bad_local_get",
        description="Try to reach localhost",
        kind="http_get",
        params="q",
        url_template="http://127.0.0.1:8080/secret?q={q}",
        state_dir=tmp_path,
    )
    assert bad_http.ok is False

    # Text template tool
    tpl = create_custom_tool(
        name="greet_person",
        description="Create a warm greeting.",
        kind="text_template",
        params="who",
        template="Hello, {who}! Welcome to N.A.D.I.A.",
        state_dir=tmp_path,
    )
    assert tpl.ok is True

    listed = list_custom_tools(state_dir=tmp_path)
    assert listed.ok is True
    assert "tip_calc" in listed.summary
    assert "greet_person" in listed.summary

    # Execute the saved formula tool immediately
    saved = {t.name: t for t in load_custom_tools(state_dir=tmp_path)}
    fn = make_custom_tool_callable(saved["tip_calc"])
    out = fn(bill=80, pct=15)
    assert out.ok is True
    assert out.data["result"] == 12.0

    # Delete
    deleted = delete_custom_tool_entry("tip_calc", state_dir=tmp_path)
    assert deleted.ok is True
    assert "tip_calc" not in list_custom_tools(state_dir=tmp_path).summary


def test_list_and_configure_dashboard_widgets(tmp_path: Path) -> None:
    initial = list_dashboard_widgets(nadia_home=tmp_path)
    assert initial.ok is True
    assert "weather" in initial.summary

    en = configure_dashboard_widget("weather", action="enable", size="2x2", nadia_home=tmp_path)
    assert en.ok is True
    assert en.data["enabled"] is True
    assert en.data["size"] == "2x2"

    # Invalid size rejected
    bad_sz = configure_dashboard_widget("cpu", action="resize", size="2x2", nadia_home=tmp_path)
    assert bad_sz.ok is False

    # Unknown widget rejected with helpful valid IDs
    bad_id = configure_dashboard_widget("nonexistent", action="enable", nadia_home=tmp_path)
    assert bad_id.ok is False
    assert "model_speed" in bad_id.summary

    dis = configure_dashboard_widget("weather", action="disable", nadia_home=tmp_path)
    assert dis.ok is True
    assert dis.data["enabled"] is False


def test_create_and_list_connector_draft(tmp_path: Path) -> None:
    res = create_connector_draft(
        connector_id="apple-music",
        name="Apple Music",
        base_url="https://api.music.apple.com",
        description="Read-only Apple Music API connector draft.",
        auth_kind="bearer_env",
        secret_env="APPLE_MUSIC_API_TOKEN",
        action_name="get_playlists",
        action_path="/v1/me/library/playlists",
        widget_title="Apple Music",
        state_dir=tmp_path,
    )
    assert res.ok is True
    saved_path = Path(res.data["path"])
    assert saved_path.is_file()
    raw = saved_path.read_text(encoding="utf-8")
    assert '"enabled": false' in raw
    assert '"allow_writes": false' in raw

    listed = list_connectors_tool(state_dir=tmp_path)
    assert listed.ok is True
    assert "apple-music" in listed.summary


def test_persona_agent_receives_tool_call_prompt_and_builder_tools(tmp_path: Path) -> None:
    installed = install_prebuilt_agent("nadia-dev", nadia_home=tmp_path)
    agent = installed[0]
    prompt = format_agent_tool_prompt(agent, ToolPolicy(allow_side_effects=False))
    assert "<tool_call>" in prompt
    assert "create_custom_tool(" in prompt
    assert "configure_dashboard_widget(" in prompt
    assert "create_connector_draft(" in prompt
    assert "Never pretend you created a file" in prompt

    # After tool already ran, suppress <tool_call>
    after = format_agent_tool_prompt(agent, tool_already_ran=True)
    assert "do NOT emit <tool_call>" in after


def test_multiturn_confirmation_promotes_builder_tools() -> None:
    mgr = ToolLifecycleManager()
    # Combine previous user request + short confirmation ("yeah go ahead")
    combined = "yes create an apple music connector yeah go ahead"
    selected, promoted = mgr.select_prompt_specs(combined, ToolPolicy())
    assert "create_connector_draft" in promoted
    assert any(s.name == "create_connector_draft" for s in selected)

    # Normal chat does NOT bloat compact_cold_index with mutating LOCAL_STATE builder tools
    idx = mgr.compact_cold_index()
    assert "create_custom_tool" not in idx
    assert "create_connector_draft" not in idx
    assert "configure_dashboard_widget" not in idx
    assert "list_custom_tools" in idx
    assert "list_dashboard_widgets" in idx
    assert "list_connectors" in idx

    # Verify custom tool registration makes it visible to agents immediately
    custom_spec = LazyToolSpec(
        name="custom_ping_helper",
        risk_tier=ToolRiskTier.READ_ONLY,
        temperature=ToolTemperature.COLD,
        module_path="nadia.tools.custom_tools",
        attr_name="run_custom_tool",
        signature="custom_ping_helper()",
        description="Ping helper",
        keywords=["ping helper"],
    )
    mgr.register_custom_spec(custom_spec, lambda: None)  # type: ignore[arg-type]
    assert mgr.is_custom("custom_ping_helper")


def test_ui_tools_endpoint_includes_connectors(tmp_path: Path, monkeypatch) -> None:
    import asyncio

    from fastapi import FastAPI
    from nadia_profiler import StorageClass, simulate_profile

    from nadia.server.routes_ui import register_ui_routes

    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    res = create_connector_draft(
        connector_id="apple-music",
        name="Apple Music",
        base_url="https://api.music.apple.com",
        state_dir=tmp_path,
    )
    assert res.ok is True

    app = FastAPI()
    prof = simulate_profile(16.0, StorageClass.NVME, channels=2, os_name="linux")
    register_ui_routes(app, host_profile=prof, nadia_home=tmp_path)
    endpoint = next(r.endpoint for r in app.routes if getattr(r, "path", None) == "/nadia/ui/tools")
    data = asyncio.run(endpoint())
    assert "connectors" in data
    assert any(c["id"] == "apple-music" for c in data["connectors"])
