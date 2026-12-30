"""Tests for Phase 23 opt-in pre-built persona agents & 17 specialist pixel-art mascots."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from starlette.requests import Request
from typer.testing import CliRunner

from nadia.agents.catalog import (
    GROUP_LABELS,
    PREBUILT_AGENTS,
    catalog_status_payload,
    get_prebuilt_agent,
    install_prebuilt_agent,
    list_prebuilt_agents,
)
from nadia.agents.runtime import resolve_active_agent
from nadia.agents.store import list_agents
from nadia.cli import app as cli_app
from nadia.server.app import create_app
from nadia.tools.agent_creator_tools import install_prebuilt_agent_tool, list_prebuilt_agents_tool
from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER
from nadia.ui.mascots import (
    REQUIRED_MASCOT_STATES,
    discover_mascot_packs,
    discover_specialist_mascot_packs,
    load_mascot_pack,
)

EXPECTED_SPECIALIST_MASCOTS = {
    "shiba-dev",
    "shiba-support",
    "whale-docker",
    "mole-podman",
    "octopus-k8s",
    "pigeon-net",
    "fox-research",
    "raven-press",
    "owl-code",
    "owl-tech",
    "owl-ta",
    "redpanda-chef",
    "mouse-souschef",
    "hedgehog-budget",
    "firefly-home",
    "tortoise-shield",
    "crane-writer",
}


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


def test_all_17_specialist_mascots_valid_and_lazy_loaded() -> None:
    # Default discovery MUST remain strictly the 10 core mascots (0 MB idle bloat)
    core_packs = discover_mascot_packs()
    assert len(core_packs) == 10

    spec_packs = discover_specialist_mascot_packs()
    spec_ids = {p.id for p in spec_packs}
    assert spec_ids == EXPECTED_SPECIALIST_MASCOTS

    for pack in spec_packs:
        assert pack.pixel_grid is not None
        g = pack.pixel_grid
        assert g.width == 28 and g.height == 28
        for st in REQUIRED_MASCOT_STATES:
            assert st in g.frames and len(g.frames[st]) >= 2
            assert st in g.frame_offsets and len(g.frame_offsets[st]) == len(g.frames[st])
        # Lazy single-pack load works without loading all specialists
        loaded = load_mascot_pack(pack.id)
        assert loaded is not None and loaded.id == pack.id

    with_spec = discover_mascot_packs(include_specialists=True)
    assert len(with_spec) == 27


def test_prebuilt_catalog_invariants_and_zero_auto_seed(tmp_path: Path) -> None:
    assert len(PREBUILT_AGENTS) == 17
    assert {s.group for s in PREBUILT_AGENTS} == set(GROUP_LABELS.keys())
    assert {s.mascot_id for s in PREBUILT_AGENTS} == EXPECTED_SPECIALIST_MASCOTS

    valid_tools = set(DEFAULT_TOOL_MANAGER.specs.keys())
    for spec in PREBUILT_AGENTS:
        manifest = spec.to_manifest()
        assert manifest.allow_writes is False
        assert load_mascot_pack(spec.mascot_id) is not None
        for tool_name in spec.allowed_tools:
            assert tool_name in valid_tools, f"{spec.id} references unknown tool '{tool_name}'"

    # Opt-in only: starter agents stay strictly the 3 default ones, zero specialists seeded
    seeded = list_agents(nadia_home=tmp_path, seed=True)
    seeded_ids = {a.id for a in seeded}
    prebuilt_ids = {s.id for s in PREBUILT_AGENTS}
    assert not (seeded_ids & prebuilt_ids)

    # Filtering works cleanly
    assert len(list_prebuilt_agents("23.1")) == 2
    assert len(list_prebuilt_agents("23.2")) == 4
    assert len(list_prebuilt_agents("23.3")) == 2
    assert len(list_prebuilt_agents("23.4")) == 3
    assert len(list_prebuilt_agents("23.5")) == 6

    # Journalist cross-check tool wired
    journ = get_prebuilt_agent("journalist-factcheck")
    assert journ is not None and "cross_check_claim" in journ.allowed_tools


def test_cooking_expert_installs_side_agent_and_handoff(tmp_path: Path) -> None:
    installed = install_prebuilt_agent(
        "cooking-expert", include_side_agents=True, nadia_home=tmp_path
    )
    ids = {a.id for a in installed}
    assert ids == {"cooking-expert", "cook-researcher"}

    agent, cleaned, handoff = resolve_active_agent(
        "cooking-expert",
        "@cook-researcher what substitutes for buttermilk?",
        nadia_home=tmp_path,
        audit_path=tmp_path / "audit.jsonl",
    )
    assert handoff is True
    assert agent is not None and agent.id == "cook-researcher"
    assert "buttermilk" in cleaned


@pytest.mark.anyio
async def test_phase23_gateway_routes_cli_cold_tools_and_dom_safety(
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

    cat = await routes[("GET", "/nadia/ui/agents/catalog")](group="")
    assert cat["count"] == 17
    assert all(not s["installed"] for s in cat["specialists"])

    inst = await routes[("POST", "/nadia/ui/agents/catalog/{agent_id}/install")](
        "docker-expert",
        _make_request("POST", "/nadia/ui/agents/catalog/docker-expert/install", {}),
    )
    assert inst["status"] == "installed"
    assert inst["count"] == 1

    cat_after = catalog_status_payload(nadia_home=tmp_path)
    docker_row = next(s for s in cat_after["specialists"] if s["id"] == "docker-expert")
    assert docker_row["installed"] is True

    # COLD tools registered and work
    assert "list_prebuilt_agents" in DEFAULT_TOOL_MANAGER.specs
    assert "install_prebuilt_agent" in DEFAULT_TOOL_MANAGER.specs
    assert list_prebuilt_agents_tool("23.4").ok is True
    assert install_prebuilt_agent_tool("tech-teacher").ok is True

    # Zero .innerHTML in ui_agents_docker.js
    js_path = Path(__file__).resolve().parents[1] / "src" / "nadia" / "ui" / "static" / (
        "ui_agents_docker.js"
    )
    assert ".innerHTML" not in js_path.read_text(encoding="utf-8")

    # CLI commands work cleanly
    runner = CliRunner()
    assert runner.invoke(cli_app, ["agents", "catalog"]).exit_code == 0
    assert runner.invoke(cli_app, ["agents", "catalog", "--group", "23.3"]).exit_code == 0
    r_inst = runner.invoke(cli_app, ["agents", "install", "writing-editor"])
    assert r_inst.exit_code == 0
    assert "writing-editor" in r_inst.stdout
