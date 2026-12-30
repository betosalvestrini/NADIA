"""Tests for Phase 9 MCP client/server, Phase 10 Agents/PWA, Phase 11 Docker & Phases 13-15."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch

from nadia_profiler import StorageClass, simulate_profile
from starlette.requests import Request

from nadia.agents import (
    AgentManifest,
    AgentSchedule,
    add_agent_schedule,
    build_agent_system_prompt,
    clone_agent,
    delete_agent,
    find_due_schedules,
    list_agents,
    resolve_active_agent,
    save_agent,
)
from nadia.bench.eval_lab import format_ab_markdown
from nadia.docker_ops import (
    build_network_exposure_guide,
    check_host_fit,
    generate_safe_compose,
    get_service_blueprint,
    scrub_log_secrets,
    validate_compose_safety,
    write_compose_draft,
)
from nadia.mcp import (
    McpServerConfig,
    call_mcp_tool,
    handle_jsonrpc_message,
    list_mcp_tools,
    mount_mcp_tools,
    remove_mcp_server,
    save_mcp_server,
)
from nadia.ops import (
    HibernateController,
    evaluate_power_thermal_policy,
    generate_service_template,
    run_doctor,
)
from nadia.packs import NadiaPack, export_pack, install_pack, validate_pack
from nadia.privacy import (
    HouseholdProfile,
    delete_profile,
    export_encrypted_backup,
    load_profiles,
    redact_outbound_text,
    restore_encrypted_backup,
    save_profile,
    set_active_profile,
)
from nadia.server.app import create_app
from nadia.tools.agent_creator_tools import create_agent_persona, delete_agent_persona
from nadia.tools.docker_tools import docker_manage_service
from nadia.tools.lifecycle import ToolLifecycleManager


def _req(body: dict) -> Request:
    raw = json.dumps(body).encode("utf-8")

    async def _recv():
        return {"type": "http.request", "body": raw, "more_body": False}

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "headers": [(b"content-type", b"application/json")],
        },
        receive=_recv,
    )


def test_phase9_mcp_server_and_stdio_client(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path / "state"))
    init = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init and init["result"]["serverInfo"]["name"] == "nadia-ai"

    tools_resp = handle_jsonrpc_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    names = {t["name"] for t in tools_resp["result"]["tools"]}
    assert "search_local_docs" in names and "calculate" in names

    calc_resp = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "calculate", "arguments": {"expression": "6 * 7"}},
        }
    )
    assert calc_resp and calc_resp["result"]["isError"] is False
    assert "42" in calc_resp["result"]["content"][0]["text"]

    # Blocked unexposed tool
    bad = handle_jsonrpc_message(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "delete_note", "arguments": {}},
        }
    )
    assert bad and "error" in bad

    # Real stdio MCP client round-trip against a tiny mock server script
    mock_srv = tmp_path / "mock_mcp.py"
    mock_srv.write_text(
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "  m = json.loads(line)\n"
        "  if m['method'] == 'initialize':\n"
        "    print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':{'capabilities':{}}}))\n"
        "  elif m['method'] == 'tools/list':\n"
        "    print(json.dumps({'jsonrpc':'2.0','id':m['id'],"
        "'result':{'tools':[{'name':'ping_x','description':'Ping'}]}}))\n"
        "  elif m['method'] == 'tools/call':\n"
        "    print(json.dumps({'jsonrpc':'2.0','id':m['id'],"
        "'result':{'content':[{'type':'text','text':'pong-ok'}]}}))\n",
        encoding="utf-8",
    )
    cfg = McpServerConfig(
        id="mock", name="Mock MCP", transport="stdio", command=sys.executable, args=[str(mock_srv)]
    )
    save_mcp_server(cfg)
    listed = list_mcp_tools(cfg)
    assert len(listed) == 1 and listed[0]["name"] == "ping_x"
    call_res = call_mcp_tool(cfg, "ping_x", {})
    assert call_res.ok and "pong-ok" in call_res.summary

    mgr = ToolLifecycleManager()
    mounted = mount_mcp_tools(cfg, listed, manager=mgr)
    assert mounted == ["mcp_mock_ping_x"]
    # Verify COLD (0 idle prompt bloat)
    hot_specs, _ = mgr.select_prompt_specs("What is the weather?")
    assert "mcp_mock_ping_x" not in {s.name for s in hot_specs}
    assert remove_mcp_server("mock") is True


def test_phase10_agents_creator_handoff_schedules_and_pwa(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    starters = list_agents()
    assert {a.id for a in starters} >= {"home-concierge", "dev-research", "study-coach"}

    # Chat creation tool confirms before granting write scope
    blocked = create_agent_persona("chef", "Chef", "Help cook.", allow_writes=True, confirm=False)
    assert blocked.ok is False and blocked.data.get("confirmation_required") is True
    created = create_agent_persona(
        "meal-bot", "Meal Bot", "Plan healthy meals.", allowed_tools="save_recipe,manage_checklist"
    )
    assert created.ok is True
    assert "Allowed tools: save_recipe" in build_agent_system_prompt(
        AgentManifest.model_validate(created.data["agent"])
    )

    cloned = clone_agent("meal-bot", "meal-bot-2", "Meal Bot 2")
    assert cloned.id == "meal-bot-2"

    # Bounded @mention handoff
    ag, cleaned, handoff = resolve_active_agent(
        "home-concierge",
        "@dev-research optimize this SQL query",
        audit_path=tmp_path / "audit.jsonl",
    )
    assert ag is not None and ag.id == "dev-research" and handoff is True
    assert cleaned == "optimize this SQL query"
    # Hop budget reached -> no second handoff
    ag2, _c2, h2 = resolve_active_agent(
        "home-concierge", "@dev-research hi", hop_count=1, max_hops=1
    )
    assert ag2 is not None and ag2.id == "home-concierge" and h2 is False

    # Schedules
    add_agent_schedule(
        "meal-bot",
        AgentSchedule(id="plan", label="Weekly", schedule="every:60", prompt="Plan dinner"),
    )
    assert len(find_due_schedules()) == 1
    assert find_due_schedules() == []

    # Deletion requires confirmation
    assert delete_agent_persona("meal-bot-2", confirm=False).ok is False
    assert delete_agent_persona("meal-bot-2", confirm=True).ok is True
    assert delete_agent("meal-bot") is True

    # PWA endpoints
    app = create_app(profile=simulate_profile(8.0, StorageClass.NVME))
    routes = {r.path: r.endpoint for r in app.routes if hasattr(r, "endpoint")}
    assert "/ui/manifest.json" in routes and "/ui/sw.js" in routes
    assert "/nadia/ui/agents" in routes and "/nadia/ui/schedules" in routes


def test_phase11_docker_catalog_compose_exposure_and_routes(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path / "state"))
    svc = get_service_blueprint("mealie")
    assert svc is not None
    fit_ok = check_host_fit(svc, simulate_profile(16.0, StorageClass.NVME))
    assert fit_ok["verdict"] == "fits"

    yml = generate_safe_compose(svc)
    assert "127.0.0.1:" in yml
    assert "mem_limit:" in yml
    assert validate_compose_safety(yml) == []
    bad_issues = validate_compose_safety(
        "services:\n  x:\n    image: foo:latest\n"
        "    privileged: true\n    volumes:\n      - /:/host\n"
    )
    assert len(bad_issues) >= 3

    draft_path = write_compose_draft(svc)
    assert draft_path.is_file()
    assert scrub_log_secrets("api_key=supersecret123") == "api_key=[REDACTED]"
    assert docker_manage_service("up", "mealie", confirm=False).ok is False

    guide = build_network_exposure_guide("mealie")
    assert len(guide["options"]) == 4 and "Tailscale" in json.dumps(guide)

    app = create_app(profile=simulate_profile(16.0, StorageClass.NVME))
    routes = {r.path: r.endpoint for r in app.routes if hasattr(r, "endpoint")}
    draft_res = asyncio.run(routes["/nadia/ui/docker/draft"](_req({"service_id": "vaultwarden"})))
    assert draft_res["status"] == "drafted"


def test_phases_13_14_15_privacy_appliance_and_ecosystem(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path / "state"))

    # Phase 13: profiles, redactor, encrypted backup
    save_profile(HouseholdProfile(id="kid1", name="Leo", role="kid"))
    profs = load_profiles()
    kid = next(p for p in profs if p.id == "kid1")
    assert kid.allow_writes is False and "calculate" in kid.allowed_tools
    assert set_active_profile("kid1") is not None
    assert delete_profile("kid1") is True

    red = redact_outbound_text(
        "Email me at bob@example.com or 192.168.1.48 with key sk-1234567890abcdef123456",
        custom_terms=["ProjectOrion"],
    )
    assert "bob@example.com" not in red.text
    assert "192.168.1.48" not in red.text
    assert "sk-1234567890abcdef123456" not in red.text
    assert red.redacted_count >= 3

    save_agent(AgentManifest(id="demo-a", name="Demo", system_prompt="Hi"), nadia_home=tmp_path)
    bkp = tmp_path / "backup.nbkp"
    export_encrypted_backup(bkp, "secretpass123", nadia_home=tmp_path)
    out_dir = tmp_path / "restored"
    res = restore_encrypted_backup(bkp, "secretpass123", nadia_home=out_dir)
    assert res["count"] >= 1
    try:
        restore_encrypted_backup(bkp, "wrongpassword", nadia_home=out_dir)
        raise AssertionError("Should reject wrong passphrase")
    except ValueError:
        pass

    # Phase 14: hibernate, governor, doctor, service templates
    stopped = []
    hb = HibernateController(
        on_save_kv=lambda sid: True,
        on_stop_backend=lambda: stopped.append(True),
        on_wake_backend=lambda sid: True,
    )
    h1 = hb.hibernate(session_id="s1")
    assert h1["status"] == "hibernated" and h1["kv_saved"] is True and len(stopped) == 1
    w1 = hb.wake()
    assert w1["status"] == "awake" and w1["restored_session_id"] == "s1"

    gov_hot = evaluate_power_thermal_policy(
        simulate_profile(16.0, StorageClass.NVME), {"on_ac_power": True, "cpu_temp_c": 85.0}
    )
    assert gov_hot["mode"] == "thermal_throttle" and gov_hot["suggest_small_model"] is True

    with patch(
        "nadia.ops.doctor.check_docker_available", return_value={"running": False, "message": "off"}
    ):
        doc_rep = run_doctor(nadia_home=tmp_path)
    assert doc_rep["status"] in {"ok", "warn"} and len(doc_rep["checks"]) >= 8
    assert "Restart=on-failure" in generate_service_template("systemd")

    # Phase 15: .nadia-pack validation & install + eval markdown
    pack = NadiaPack(
        id="sample-pack",
        name="Sample Pack",
        agent=AgentManifest(id="pack-bot", name="Pack Bot", system_prompt="Hello").model_dump(
            mode="json"
        ),
    )
    pack_file = export_pack(pack, tmp_path / "sample.nadia-pack.json")
    inst = install_pack(pack_file, nadia_home=tmp_path)
    assert "agent:pack-bot" in inst["installed"]
    try:
        validate_pack({"id": "bad", "name": "Bad", "python_code": "import os"})
        raise AssertionError("Should reject executable pack keys")
    except ValueError:
        pass
    md = format_ab_markdown(
        {
            "a": {"model": "m1", "url": "http://a", "tok_s_med": 45.0, "ttft_ms_med": 120.0},
            "b": {"model": "m2", "url": "http://b", "tok_s_med": 30.0, "ttft_ms_med": 200.0},
        }
    )
    assert "m1" in md and "45.00" in md
