"""Tests for live web search parser, query simplification, and gateway endpoints."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

from starlette.requests import Request
from typer.testing import CliRunner

from nadia.catalog.recommender import find_model
from nadia.cli import app
from nadia.deploy.planner import create_deployment_plan
from nadia.hardware import StorageClass, simulate_profile
from nadia.server.app import create_app
from nadia.tools.web_search import (
    WEB_SEARCH_TOOL_SCHEMA,
    SearchResult,
    _simplify_query,
    format_search_context,
    parse_duckduckgo_html,
)

runner = CliRunner()


def _run_coro(coro):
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


def test_simplify_query_and_ddg_parser() -> None:
    assert _simplify_query("What is the Snapdragon X Plus NPU rated in TOPS?") == (
        "Snapdragon X Plus NPU TOPS"
    )
    assert WEB_SEARCH_TOOL_SCHEMA["function"]["name"] == "web_search"

    sample_html = """
    <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa">
        Example Title
    </a>
    <a class="result__snippet">Concise snippet text here.</a>
    """
    parsed = parse_duckduckgo_html(sample_html, max_results=3)
    assert len(parsed) == 1
    assert parsed[0].title == "Example Title"
    assert parsed[0].url == "https://example.com/a"
    assert "Concise snippet" in parsed[0].snippet

    ctx = format_search_context("test", parsed)
    assert "[1] Example Title" in ctx


def test_gateway_search_and_chat_web_search_injection() -> None:
    profile = simulate_profile(16, StorageClass.NVME, channels=2)
    qwen = find_model("qwen2.5-1.5b-q4")
    assert qwen is not None
    plan = create_deployment_plan(qwen, profile, mode="serve")
    gw_app = create_app(plan=plan, profile=profile, upstream_url="http://127.0.0.1:18081")
    routes = {r.path: r.endpoint for r in gw_app.routes if hasattr(r, "endpoint")}

    fake_hits = [
        SearchResult(
            title="Qualcomm Hexagon",
            url="https://en.wikipedia.org/wiki/Qualcomm_Hexagon",
            snippet="45 TOPS NPU",
            source="wikipedia",
        )
    ]

    with patch("nadia.server.app.search_web_live", return_value=fake_hits):
        search_resp = _run_coro(routes["/nadia/search"](q="Hexagon NPU"))
        assert search_resp["count"] == 1

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "id": "cmpl-1",
            "choices": [{"message": {"role": "assistant", "content": "45 TOPS [1]"}}],
            "usage": {"completion_tokens": 6},
        }
        mock_client = MagicMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        req = _make_json_request(
            {
                "model": "qwen2.5-1.5b-q4",
                "messages": [{"role": "user", "content": "Snapdragon NPU TOPS?"}],
                "web_search": True,
            }
        )
        with patch("nadia.server.chat_proxy.httpx.AsyncClient", return_value=mock_client):
            chat_resp = _run_coro(routes["/v1/chat/completions"](req))

    assert chat_resp.status_code == 200
    sent = mock_client.post.call_args.kwargs["json"]
    assert sent["messages"][0]["role"] == "system"
    assert "45 TOPS" in sent["messages"][0]["content"]
    assert "web_search" not in sent
    body = json.loads(chat_resp.body.decode("utf-8"))
    assert body["nadia_sources"][0]["title"] == "Qualcomm Hexagon"


def test_cli_search_command() -> None:
    fake_hits = [
        SearchResult(title="Demo", url="https://example.com", snippet="hi", source="wikipedia")
    ]
    with patch("nadia.cli.search_web_live", return_value=fake_hits):
        res = runner.invoke(app, ["search", "demo", "--json"])
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert data[0]["title"] == "Demo"
