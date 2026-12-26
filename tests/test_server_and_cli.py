"""Tests for the N.A.D.I.A. CLI and OpenAI-compatible FastAPI gateway."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

from starlette.requests import Request
from typer.testing import CliRunner

from nadia.catalog.recommender import find_model
from nadia.cli import app
from nadia.deploy.planner import create_deployment_plan
from nadia.hardware.models import StorageClass
from nadia.hardware.probe import simulate_profile
from nadia.server.app import create_app

runner = CliRunner()


def test_cli_probe_json() -> None:
    result = runner.invoke(app, ["probe", "--json"])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert "hardware" in data
    assert "memory_budget" in data


def test_cli_models_list_simulated() -> None:
    r4 = runner.invoke(
        app,
        ["models", "list", "--simulate-ram", "4", "--simulate-storage", "hdd", "--json"],
    )
    assert r4.exit_code == 0, r4.output
    payload4 = json.loads(r4.output)
    ids4 = {item["model"]["id"] for item in payload4["recommendations"]}
    assert "bitnet-b1.58-2b4t" in ids4
    assert "qwen3-30b-a3b" not in ids4

    r16 = runner.invoke(
        app,
        ["models", "list", "--simulate-ram", "16", "--simulate-storage", "nvme", "--json"],
    )
    assert r16.exit_code == 0, r16.output
    payload16 = json.loads(r16.output)
    ids16 = {item["model"]["id"] for item in payload16["recommendations"]}
    assert "qwen3-30b-a3b" in ids16


def test_cli_models_info_and_dry_run_deploy() -> None:
    info = runner.invoke(app, ["models", "info", "bitnet-b1.58-2b4t"])
    assert info.exit_code == 0, info.output
    assert "BitNet b1.58 2B4T" in info.output

    dry = runner.invoke(
        app,
        ["deploy", "bitnet-b1.58-2b4t", "--simulate-ram", "4", "--dry-run"],
    )
    assert dry.exit_code == 0, dry.output
    assert "DRY RUN" in dry.output

    # Regression tests for P0 launch bugs reported in FINDINGS_AND_SUGGESTIONS.md:
    run_dry = runner.invoke(
        app,
        ["run", "llama-3.2-3b-q4", "--prompt", "hello", "--max-tokens", "16", "--dry-run"],
    )
    assert run_dry.exit_code == 0, run_dry.output
    assert "DRY RUN" in run_dry.output

    deploy_srv_dry = runner.invoke(
        app,
        ["deploy", "llama-3.2-3b-q4", "--serve", "--backend-port", "18082", "--dry-run"],
    )
    assert deploy_srv_dry.exit_code == 0, deploy_srv_dry.output
    assert "18082" in deploy_srv_dry.output


def test_cli_tune_and_backend_list() -> None:
    tune_res = runner.invoke(app, ["tune", "--check"])
    assert tune_res.exit_code == 0, tune_res.output

    be_res = runner.invoke(app, ["backend", "list"])
    assert be_res.exit_code == 0, be_res.output
    assert "ik_llama" in be_res.output
    assert "bitnet" in be_res.output


def _run_coro(coro):
    """Drive an async coroutine without creating a loopback socketpair."""
    try:
        coro.send(None)
    except StopIteration as stop:
        return stop.value
    raise AssertionError("Unexpected pending await inside in-process route test")


def _make_json_request(body: dict) -> Request:
    raw = json.dumps(body).encode("utf-8")
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw, "more_body": False}
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/v1/chat/completions",
        "headers": [(b"content-type", b"application/json")],
    }
    return Request(scope, receive)


def test_gateway_endpoints_and_no_think_injection() -> None:
    profile = simulate_profile(ram_gb=16, storage=StorageClass.NVME, channels=2)
    qwen = find_model("qwen3-8b-q4")
    assert qwen is not None
    plan = create_deployment_plan(qwen, profile, no_think=True, mode="serve")

    gw_app = create_app(plan=plan, profile=profile, upstream_url="http://127.0.0.1:18081")
    routes = {r.path: r.endpoint for r in gw_app.routes if hasattr(r, "endpoint")}

    assert _run_coro(routes["/health"]())["status"] == "ok"
    assert _run_coro(routes["/v1/models"]())["data"][0]["id"] == "qwen3-8b-q4"
    assert "hardware" in _run_coro(routes["/nadia/probe"]())
    assert _run_coro(routes["/nadia/recommendations"]())["count"] >= 1
    assert "swap_pressure_warning" in _run_coro(routes["/nadia/telemetry"]())

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "id": "chatcmpl-test",
        "choices": [{"message": {"role": "assistant", "content": "ok"}}],
        "usage": {"completion_tokens": 12},
    }
    mock_post = AsyncMock(return_value=mock_resp)
    mock_client = MagicMock()
    mock_client.post = mock_post
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)

    req = _make_json_request(
        {"model": "qwen3-8b-q4", "messages": [{"role": "user", "content": "hi"}]}
    )
    with patch("nadia.server.app.httpx.AsyncClient", return_value=mock_client):
        resp = _run_coro(routes["/v1/chat/completions"](req))

    assert resp.status_code == 200
    sent_json = mock_post.call_args.kwargs["json"]
    assert sent_json["think"] is False
