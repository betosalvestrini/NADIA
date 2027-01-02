"""Phase 26 comprehensive tests: Autonomous Persona Agents, Background Tasks, Scheduler,
Artifacts/Research Reports, Strict Tool Scoping & All-20-Agent Verification.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest
from starlette.requests import Request
from typer.testing import CliRunner

from nadia.agents.catalog import PREBUILT_AGENTS, install_prebuilt_agent
from nadia.agents.runtime import build_agent_system_prompt, scope_tool_policy_for_agent
from nadia.agents.scheduler import (
    add_agent_schedule,
    run_schedule_now,
    tick_due_schedules,
    toggle_agent_schedule,
)
from nadia.agents.schema import AgentSchedule
from nadia.agents.store import STARTER_AGENTS, get_agent, list_agents
from nadia.agents.tasks import AgentTaskManager, AgentTaskStore, set_active_task_manager
from nadia.cli import app as cli_app
from nadia.server.app import create_app
from nadia.tools.agent_creator_tools import (
    cancel_agent_task_tool,
    delegate_agent_task,
    get_agent_task_result_tool,
    list_agent_tasks_tool,
    schedule_agent_task_tool,
)
from nadia.tools.agent_loop import format_agent_tool_prompt
from nadia.tools.artifact_tools import (
    list_agent_artifacts,
    read_agent_artifact,
    save_agent_artifact,
    save_research_report,
)
from nadia.tools.assistant_tools import route_assistant_tool
from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER, ToolPolicy, execute_guarded_tool
from nadia.ui.conversations import create_conversation, get_conversation, save_conversation
from nadia.ui.mascots import load_mascot_pack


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


def test_all_20_agents_matrix_persona_names_and_tool_prompts(tmp_path: Path) -> None:
    # 3 starter agents + 17 pre-built specialists = 20 total
    assert len(STARTER_AGENTS) == 3
    assert len(PREBUILT_AGENTS) == 17

    seen_persona_names: set[str] = set()
    valid_tools = set(DEFAULT_TOOL_MANAGER.specs.keys())

    for spec in PREBUILT_AGENTS:
        assert spec.persona_name.strip()
        assert spec.persona_name not in seen_persona_names
        seen_persona_names.add(spec.persona_name)
        manifest = spec.to_manifest()
        assert manifest.display_name() == spec.persona_name
        assert load_mascot_pack(manifest.mascot_id) is not None
        for t_name in manifest.allowed_tools:
            assert t_name in valid_tools, f"{spec.id} references unknown tool {t_name}"
        prompt = format_agent_tool_prompt(manifest, ToolPolicy())
        assert "<tool_call>" in prompt

    # Check key canonical persona names
    by_id = {s.id: s for s in PREBUILT_AGENTS}
    assert by_id["docker-expert"].persona_name == "Docky"
    assert by_id["teaching-assistant"].persona_name == "Pebble"
    assert by_id["research-expert"].persona_name == "Scout"
    assert by_id["nadia-dev"].persona_name == "Byte"
    assert "save_research_report" in by_id["research-expert"].allowed_tools
    assert "save_research_report" in by_id["journalist-factcheck"].allowed_tools
    assert "save_agent_artifact" in by_id["nadia-dev"].allowed_tools
    assert "save_agent_artifact" in by_id["coding-teacher"].allowed_tools

    # Starter agents preserve zero-specialist auto-seed invariant
    seeded = list_agents(nadia_home=tmp_path, seed=True)
    assert len(seeded) == 3
    assert {a.id for a in seeded} == {"home-concierge", "dev-research", "study-coach"}


def test_strict_agent_tool_allowlist_and_router_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    install_prebuilt_agent("writing-editor", nadia_home=tmp_path)
    sora = get_agent("writing-editor", nadia_home=tmp_path)
    assert sora is not None

    audit_path = tmp_path / "audit.jsonl"
    scoped = scope_tool_policy_for_agent(sora, ToolPolicy(audit_log_path=audit_path))
    assert scoped.allowed_tools is not None
    assert "save_agent_artifact" in scoped.allowed_tools

    # Disallowed tool must be blocked and audited
    blocked = execute_guarded_tool("docker_list_containers", {}, policy=scoped)
    assert blocked.ok is False
    assert "[BLOCKED]" in blocked.summary
    assert audit_path.is_file()
    assert '"allowed": false' in audit_path.read_text(encoding="utf-8")

    # Deterministic global router must skip when agent allowlist is active
    assert route_assistant_tool("open https://example.com", policy=scoped) is None


def test_research_report_and_artifact_tools_roundtrip(tmp_path: Path) -> None:
    rep = save_research_report(
        title="Local Quantization Study",
        summary="Q4_K_M offers the best speed/quality balance on 8 GB hosts.",
        sections_markdown=(
            "### Key Findings\n- Q4_K_M runs 2x faster than F16.\n- q8_0 KV saves RAM."
        ),
        sources="Llama.cpp Docs: https://github.com/ggml-org/llama.cpp\nLocal Benchmark JSON",
        open_questions="- Evaluate Q3_K_M on ARM64 NEON.",
        agent_id="research-expert",
        task_id="task-test1",
        state_dir=tmp_path,
    )
    assert rep.ok is True
    assert isinstance(rep.data, dict)
    art = rep.data["artifact"]
    assert art["kind"] == "report"
    assert Path(art["path"]).is_file()
    assert "a2ui" in rep.data and rep.data["a2ui"]["title"] == "Research Report Ready"

    body = Path(art["path"]).read_text(encoding="utf-8")
    assert "## Executive Summary" in body
    assert "## Findings & Analysis" in body
    assert "## Sources & Citations" in body
    assert "## Open Questions & Limitations" in body

    # Save valid code artifact
    code = save_agent_artifact(
        title="FizzBuzz Lesson",
        content=(
            "def fizzbuzz(n):\n"
            "    return ['Fizz' if i % 3 == 0 else str(i) for i in range(1, n + 1)]\n"
        ),
        kind="code",
        filename="fizzbuzz.py",
        agent_id="coding-teacher",
        state_dir=tmp_path,
    )
    assert code.ok is True
    assert code.data["artifact"]["filename"].endswith(".py")

    # Reject unsafe extension and path traversal
    bad_ext = save_agent_artifact(
        title="Bad Script", content="echo hi", filename="evil.bat", state_dir=tmp_path
    )
    assert bad_ext.ok is False
    bad_path = save_agent_artifact(
        title="Escape", content="nope", filename="../escape.md", state_dir=tmp_path
    )
    assert bad_path.ok is False

    # List & read back
    listed = list_agent_artifacts(state_dir=tmp_path)
    assert listed.ok is True and len(listed.data["artifacts"]) == 2
    read_back = read_agent_artifact(art["id"], state_dir=tmp_path)
    assert read_back.ok is True and "Q4_K_M" in read_back.data["content"]


@pytest.mark.anyio
async def test_scout_research_task_generates_report_and_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    install_prebuilt_agent("research-expert", nadia_home=tmp_path)

    # Case 1: Model explicitly calls save_research_report
    calls_1 = [
        '<tool_call>{"name":"save_research_report","args":{"title":"Adreno OpenCL Notes",'
        '"summary":"OpenCL works on Snapdragon X Plus with b13721.",'
        '"sections_markdown":"Keep --moe-cache-mib off on OpenCL MoEs.",'
        '"sources":"https://example.com/adreno"}}</tool_call>',
        "I completed the research and saved the cited Markdown report.",
    ]
    idx_1 = 0

    async def caller_1(msgs, model_id, think_off):
        nonlocal idx_1
        out = calls_1[idx_1]
        idx_1 += 1
        return out

    mgr = AgentTaskManager(nadia_home=tmp_path, llm_caller=caller_1)
    t1 = mgr.enqueue_task(
        "scout",
        "Research Adreno OpenCL settings and produce a report.",
        title="Adreno Research",
        start_background=False,
    )
    done_1 = await mgr.run_task(t1.id)
    assert done_1.status == "completed"
    assert "save_research_report" in done_1.tool_calls
    assert any(a.kind == "report" for a in done_1.artifacts)

    # Case 2: Model omits explicit save_research_report -> guaranteed fallback saves report!
    async def caller_2(msgs, model_id, think_off):
        return (
            "Summary: N.A.D.I.A. keeps idle RAM tiny using lazy COLD tools. "
            "Reference: https://example.com/nadia-arch"
        )

    mgr2 = AgentTaskManager(nadia_home=tmp_path, llm_caller=caller_2)
    t2 = mgr2.enqueue_task(
        "research-expert",
        "Summarize N.A.D.I.A. memory design.",
        title="Memory Design Report",
        start_background=False,
    )
    done_2 = await mgr2.run_task(t2.id)
    assert done_2.status == "completed"
    assert len(done_2.artifacts) == 1
    assert done_2.artifacts[0].kind == "report"
    assert Path(done_2.artifacts[0].path).is_file()


@pytest.mark.anyio
async def test_all_specialists_execute_real_tools_and_artifacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    # Seed the 3 starter agents first, then install all 17 specialists into isolated temp home
    list_agents(nadia_home=tmp_path, seed=True)
    for spec in PREBUILT_AGENTS:
        install_prebuilt_agent(spec.id, include_side_agents=False, nadia_home=tmp_path)

    # Representative end-to-end tool/artifact call per agent (covers all 17 + 3 starters)
    scripted_tool_calls: dict[str, tuple[str, dict[str, Any]]] = {
        "nadia-dev": (
            "create_custom_tool",
            {
                "name": "byte_double",
                "description": "Double a number",
                "kind": "formula",
                "params": "x",
                "expression": "x * 2",
            },
        ),
        "nadia-support": ("get_device_status", {}),
        "docker-expert": ("docker_draft_compose", {"service_id": "mealie"}),
        "podman-expert": (
            "save_agent_artifact",
            {
                "title": "Mealie Quadlet",
                "content": "[Container]\nImage=ghcr.io/mealie-recipes/mealie:v1\n",
                "kind": "config",
                "filename": "mealie.container",
            },
        ),
        "k8s-expert": (
            "save_agent_artifact",
            {
                "title": "K3s Deployment",
                "content": "apiVersion: apps/v1\nkind: Deployment\n",
                "kind": "yaml",
                "filename": "app.yaml",
            },
        ),
        "networking-expert": ("calculate", {"expression": "256 - 2"}),
        "research-expert": (
            "save_research_report",
            {
                "title": "Scout Report",
                "summary": "Verified report.",
                "sections_markdown": "Findings here.",
                "sources": "https://example.com",
            },
        ),
        "journalist-factcheck": (
            "save_research_report",
            {
                "title": "Fact Check",
                "summary": "Verdict: corroborated.",
                "sections_markdown": "Independent sources agree.",
                "sources": "https://example.org",
            },
        ),
        "coding-teacher": (
            "save_agent_artifact",
            {
                "title": "Loop Exercise",
                "content": "for i in range(5):\n    print(i)\n",
                "kind": "code",
                "filename": "loops.py",
            },
        ),
        "tech-teacher": ("ask_nadia_handbook", {"query": "serve-only"}),
        "teaching-assistant": (
            "ask_user_question",
            {"question": "What is 2+2?", "options": ["3", "4", "5"], "title": "Quick Quiz"},
        ),
        "cooking-expert": (
            "save_recipe",
            {
                "title": "Quick Pasta",
                "ingredients": "200g pasta, garlic, olive oil",
                "instructions": "Boil pasta and toss with garlic oil.",
            },
        ),
        "cook-researcher": ("calculate", {"expression": "240 * 1.5"}),
        "budget-coach": (
            "add_expense",
            {"amount": 42.5, "category": "groceries", "description": "Weekly veggies"},
        ),
        "smarthome-architect": ("get_current_datetime", {}),
        "security-auditor": ("get_device_status", {}),
        "writing-editor": (
            "save_agent_artifact",
            {
                "title": "Polished Email",
                "content": "# Subject: Update\n\nThank you for your note.\n",
                "kind": "markdown",
                "filename": "email.md",
            },
        ),
        # 3 starter agents
        "home-concierge": ("get_current_datetime", {}),
        "dev-research": ("calculate", {"expression": "1024 * 8"}),
        "study-coach": ("add_note", {"text": "Review spaced repetition flashcards."}),
    }

    for agent_id, (tool_name, tool_args) in scripted_tool_calls.items():
        agent = get_agent(agent_id, nadia_home=tmp_path)
        assert agent is not None, f"Missing agent {agent_id}"
        assert tool_name in agent.allowed_tools, f"{agent_id} missing {tool_name}"
        sys_p = build_agent_system_prompt(agent)
        assert tool_name in sys_p

        scoped = scope_tool_policy_for_agent(agent, ToolPolicy())
        res = execute_guarded_tool(tool_name, tool_args, policy=scoped)
        assert res.ok is True, f"{agent_id}.{tool_name} failed: {res.summary}"
        if agent_id == "docker-expert":
            assert Path(res.data["compose_path"]).is_file()
            assert "127.0.0.1" in Path(res.data["compose_path"]).read_text(encoding="utf-8")


@pytest.mark.anyio
async def test_serial_concurrency_cancel_and_restart_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    in_flight = 0
    max_seen = 0

    async def slow_caller(msgs, model_id, think_off):
        nonlocal in_flight, max_seen
        in_flight += 1
        max_seen = max(max_seen, in_flight)
        await asyncio.sleep(0.05)
        in_flight -= 1
        return "Finished serial task."

    mgr = AgentTaskManager(nadia_home=tmp_path, llm_caller=slow_caller, max_concurrent=1)
    t1 = mgr.enqueue_task("dev-research", "First task", start_background=True)
    t2 = mgr.enqueue_task("dev-research", "Second task", start_background=True)
    await asyncio.gather(mgr._futures[t1.id], mgr._futures[t2.id])
    assert max_seen == 1
    assert mgr.get_task(t1.id).status == "completed"
    assert mgr.get_task(t2.id).status == "completed"

    # Cancellation
    t3 = mgr.enqueue_task("dev-research", "Cancel me", start_background=False)
    cancelled = mgr.cancel_task(t3.id)
    assert cancelled is not None and cancelled.status == "cancelled"
    final_t3 = await mgr.run_task(t3.id)
    assert final_t3.status == "cancelled"

    # Stale running recovery
    store = AgentTaskStore(nadia_home=tmp_path)
    t4 = mgr.enqueue_task("dev-research", "Crash mid-run", start_background=False)
    t4.status = "running"
    store.upsert(t4)
    assert store.recover_stale_running() == 1
    assert store.get(t4.id).status == "failed"


@pytest.mark.anyio
async def test_live_scheduler_handoff_routes_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    list_agents(nadia_home=tmp_path, seed=True)
    install_prebuilt_agent("research-expert", nadia_home=tmp_path)

    async def quick_caller(msgs, model_id, think_off):
        return "Scheduled research complete."

    mgr = AgentTaskManager(nadia_home=tmp_path, llm_caller=quick_caller)
    set_active_task_manager(mgr)

    # COLD tool delegation by persona nickname ("scout")
    delegated = delegate_agent_task("scout", "Research WebGPU", title="WebGPU Check")
    assert delegated.ok is True
    tid = delegated.data["task"]["id"]
    assert list_agent_tasks_tool().ok is True
    assert get_agent_task_result_tool(tid).ok is True
    assert cancel_agent_task_tool(tid).ok is True

    # Schedule add + tick deduplication + manual Run Now + toggle
    sch_res = schedule_agent_task_tool(
        "scout", "daily-digest", "daily:07:30", "Compile daily AI digest."
    )
    assert sch_res.ok is True
    morning = dt.datetime(2027, 1, 3, 7, 35)
    fired_1 = tick_due_schedules(
        mgr, now=morning, nadia_home=tmp_path, start_background=False
    )
    fired_2 = tick_due_schedules(
        mgr, now=morning, nadia_home=tmp_path, start_background=False
    )
    assert len(fired_1) == 1
    assert len(fired_2) == 0

    add_agent_schedule(
        "dev-research",
        AgentSchedule(id="manual", label="Manual", schedule="every:3600", prompt="Ping"),
        nadia_home=tmp_path,
    )
    man_task = run_schedule_now(
        "dev-research", "manual", mgr, nadia_home=tmp_path, start_background=False
    )
    assert man_task.source == "schedule"
    toggled = toggle_agent_schedule("dev-research", "manual", nadia_home=tmp_path)
    assert toggled is not None and toggled.enabled is False

    # Gateway routes
    app = create_app()
    routes = {
        (m, r.path): r.endpoint
        for r in app.routes
        if hasattr(r, "endpoint") and hasattr(r, "methods")
        for m in (r.methods or ())
    }
    assert ("GET", "/nadia/ui/agents/tasks") in routes
    assert ("POST", "/nadia/ui/agents/tasks") in routes
    assert ("GET", "/nadia/ui/agents/artifacts") in routes
    assert ("POST", "/nadia/ui/schedules/{agent_id}/{schedule_id}/run") in routes
    assert ("POST", "/nadia/ui/schedules/{agent_id}/{schedule_id}/toggle") in routes

    created = await routes[("POST", "/nadia/ui/agents/tasks")](
        _make_request(
            "POST",
            "/nadia/ui/agents/tasks",
            {"agent_id": "scout", "prompt": "Route test research"},
        )
    )
    assert created["status"] == "queued"
    await asyncio.sleep(0.05)

    listing = await routes[("GET", "/nadia/ui/agents/tasks")]()
    assert listing["count"] >= 1

    # Conversation agent_id persistence
    c = create_conversation(title="Scout Chat", agent_id="research-expert", state_dir=tmp_path)
    assert c["agent_id"] == "research-expert"
    save_conversation(
        c["id"],
        [{"role": "user", "content": "Hi Scout"}],
        agent_id="research-expert",
        state_dir=tmp_path,
    )
    loaded = get_conversation(c["id"], state_dir=tmp_path)
    assert loaded is not None and loaded["agent_id"] == "research-expert"

    # CLI commands
    runner = CliRunner()
    assert runner.invoke(cli_app, ["agents", "list"]).exit_code == 0
    assert runner.invoke(cli_app, ["agents", "catalog"]).exit_code == 0
    assert runner.invoke(cli_app, ["agents", "tasks"]).exit_code == 0
    assert runner.invoke(cli_app, ["agents", "artifacts"]).exit_code == 0


def test_ui_collapsible_persona_picker_and_zero_context_contracts() -> None:
    root = Path(__file__).resolve().parents[1] / "src" / "nadia" / "ui" / "static"
    html = (root / "index.html").read_text(encoding="utf-8")
    js_agents = (root / "ui_agents_docker.js").read_text(encoding="utf-8")
    js_app = (root / "app.js").read_text(encoding="utf-8")

    # Strict DOM safety
    assert ".innerHTML" not in js_agents

    # Collapsible cards & new Phase 26 controls
    assert 'id="secEnabledAgents"' in html
    assert 'id="secAgentTasks"' in html
    assert 'id="secAgentSchedules"' in html
    assert 'id="secCreateAgent"' in html
    assert 'id="btnQuickPersona"' in html
    assert 'id="quickPersonaMenu"' in html
    assert 'id="artifactPreviewModal"' in html
    assert 'id="badgeNavAgents"' in html

    # Always fresh 0-context conversation on agent switch
    assert "selectAgentForChat" in js_app
    assert "if (freshChat) startNewConversation();" in js_app
    assert "refreshChatPersonaPicker" in js_app

    # Rendered Markdown modal + on-demand PDF download button
    assert 'id="artifactPreviewRendered"' in html
    assert 'id="lnkArtifactDownloadPdf"' in html
    assert 'id="btnArtifactToggleRaw"' in html
    assert "renderMarkdownInto" in js_agents
    assert "/pdf" in js_agents

    # Floating chat tab-aware default persona
    assert "TAB_DEFAULT_AGENTS" in js_app
    assert "docker-expert" in js_app
    assert "syncFloatingChatPersona" in js_app
    assert "nadia_agent: state.floatAgentId" in js_app


@pytest.mark.anyio
async def test_markdown_to_pdf_is_valid_and_strictly_on_demand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from nadia.tools.markdown_pdf import render_markdown_to_pdf

    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    long_md = (
        "# Quantization Report\n\n"
        "> Generated by **Scout** — edge analysis\n\n"
        "## Key Findings\n\n"
        "- Q4_K_M reduces RAM by ~4× vs FP16.\n"
        "- q8_0 KV cache halves memory on long contexts.\n\n"
        "```bash\nnadia serve gemma-4-e2b --kv-quant q8_0\n```\n\n"
        "| Format | Size | Speed |\n| --- | --- | --- |\n| Q4_K_M | 2.9 GB | Fast |\n\n"
        + "\n\n".join(
            f"Paragraph {i}: Testing automatic PDF pagination across multiple pages."
            for i in range(60)
        )
    )
    pdf_bytes = render_markdown_to_pdf(long_md, title="Quantization Report")
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert pdf_bytes.rstrip().endswith(b"%%EOF")
    assert b"/Count 2" in pdf_bytes or b"/Count 3" in pdf_bytes

    rep = save_research_report(
        title="On-Demand PDF Check",
        summary="Verify PDFs are never pre-generated on disk.",
        sections_markdown="### Section\n- Point A\n- Point B",
        sources="https://example.com",
        agent_id="research-expert",
        state_dir=tmp_path,
    )
    assert rep.ok is True
    art_id = rep.data["artifact"]["id"]

    # Zero PDFs exist on disk before download
    assert not list((tmp_path / "agent_artifacts").rglob("*.pdf"))

    app = create_app()
    routes = {
        (m, r.path): r.endpoint
        for r in app.routes
        if hasattr(r, "endpoint") and hasattr(r, "methods")
        for m in (r.methods or ())
    }
    resp = await routes[("GET", "/nadia/ui/agents/artifacts/{artifact_id}/pdf")](art_id)
    assert resp.status_code == 200
    assert resp.media_type == "application/pdf"
    assert ".pdf" in resp.headers.get("content-disposition", "")
    assert bytes(resp.body).startswith(b"%PDF-1.4")
    assert bytes(resp.body).rstrip().endswith(b"%%EOF")

    # Still zero PDFs persisted on disk after download
    assert not list((tmp_path / "agent_artifacts").rglob("*.pdf"))

