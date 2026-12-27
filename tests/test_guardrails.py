"""Adversarial & functional unit tests for N.A.D.I.A.'s guardrailed tool runtime."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from nadia.server.app import create_app
from nadia.tools import (
    ToolPolicy,
    execute_guarded_tool,
    list_files,
    parse_tool_call,
    read_audit_log,
    read_text_file,
    strip_tool_call_markup,
    validate_public_url,
    validate_safe_path,
)


def test_path_sandbox_blocks_traversal_and_secrets(tmp_path) -> None:
    allowed = tmp_path / "Downloads"
    allowed.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("top secret", encoding="utf-8")
    env_file = allowed / ".env"
    env_file.write_text("API_KEY=123", encoding="utf-8")
    ok_file = allowed / "notes.md"
    ok_file.write_text("hello world", encoding="utf-8")

    pol = ToolPolicy(allowed_roots=[allowed], audit_log_path=tmp_path / "audit.jsonl")

    # Traversal outside sandbox -> blocked
    with pytest.raises(PermissionError):
        validate_safe_path(str(outside), pol)
    with pytest.raises(PermissionError):
        validate_safe_path("../secret.txt", pol)
    # Sensitive filename inside sandbox -> blocked
    with pytest.raises(PermissionError):
        validate_safe_path(str(env_file), pol)
    with pytest.raises(PermissionError):
        validate_safe_path("~/.ssh/id_rsa", pol)

    # list_files hides .env and returns notes.md
    listed = list_files(str(allowed), policy=pol)
    assert listed.ok is True
    names = [f["name"] for f in listed.data["files"]]
    assert "notes.md" in names
    assert ".env" not in names

    # read_text_file reads allowed text file
    read_res = read_text_file(str(ok_file), policy=pol)
    assert read_res.ok is True
    assert "hello world" in read_res.summary

    # read_text_file blocks unsafe extensions
    exe = allowed / "bad.exe"
    exe.write_bytes(b"MZ")
    with pytest.raises(PermissionError):
        read_text_file(str(exe), policy=pol)


def test_ssrf_guard_blocks_internal_and_non_http_urls() -> None:
    for bad in (
        "http://127.0.0.1:8080/health",
        "http://localhost/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/status",
        "http://192.168.1.1/",
        "file:///C:/Windows/win.ini",
        "javascript:alert(1)",
    ):
        with pytest.raises(PermissionError):
            validate_public_url(bad)


def test_allowlist_side_effect_opt_in_truncation_and_audit(tmp_path) -> None:
    audit = tmp_path / "tool_audit.jsonl"
    pol_safe = ToolPolicy(
        allowed_roots=[tmp_path],
        allow_side_effects=False,
        max_output_chars=250,
        audit_log_path=audit,
    )

    # Unknown tool blocked
    r_unk = execute_guarded_tool("run_shell", {"cmd": "whoami"}, policy=pol_safe)
    assert r_unk.ok is False and "[BLOCKED]" in r_unk.summary

    # Side-effect tool blocked by default
    r_side = execute_guarded_tool("open_url", {"url": "https://example.com"}, policy=pol_safe)
    assert r_side.ok is False and "[BLOCKED]" in r_side.summary

    # Allowed with explicit opt-in (mocked browser & DNS)
    pol_opt = pol_safe.model_copy(update={"allow_side_effects": True})
    with (
        patch("nadia.tools.sandbox_tools.validate_public_url", return_value="https://example.com"),
        patch("nadia.tools.sandbox_tools.webbrowser.open", return_value=True) as mock_open,
    ):
        r_ok = execute_guarded_tool("open_url", {"url": "https://example.com"}, policy=pol_opt)
        assert r_ok.ok is True
        mock_open.assert_called_once_with("https://example.com")

    # Output truncation works
    big = tmp_path / "big.txt"
    big.write_text("A" * 3000, encoding="utf-8")
    r_big = execute_guarded_tool("read_text_file", {"path": str(big)}, policy=pol_safe)
    assert r_big.ok is True
    assert "[truncated]" in r_big.summary

    entries = read_audit_log(limit=10, policy=pol_safe)
    assert len(entries) == 4
    assert entries[0]["tool"] == "run_shell" and entries[0]["allowed"] is False
    assert entries[1]["tool"] == "open_url" and entries[1]["allowed"] is False
    assert entries[2]["tool"] == "open_url" and entries[2]["allowed"] is True


def test_parse_and_strip_tool_call() -> None:
    raw = '<tool_call>{"name": "calculate", "args": {"expression": "12 * 15"}}</tool_call>'
    assert parse_tool_call(raw) == ("calculate", {"expression": "12 * 15"})

    fenced = '```json\n<tool_call>{"name": "list_notes", "args": {}}</tool_call>\n```'
    assert parse_tool_call(fenced) == ("list_notes", {})

    assert parse_tool_call('<tool_call>{bad json}</tool_call>') is None
    assert parse_tool_call("Just a normal answer.") is None
    assert strip_tool_call_markup(f"Hello {raw} world") == "Hello world"


def test_gateway_multihop_tool_call_loop_and_audit(tmp_path) -> None:
    audit = tmp_path / "audit.jsonl"
    pol = ToolPolicy(allowed_roots=[tmp_path], audit_log_path=audit)
    app = create_app(
        upstream_url="http://127.0.0.1:18081",
        assistant_tools_enabled=True,
        default_system_prompt=True,
        tool_policy=pol,
    )
    client = TestClient(app)

    resp1 = MagicMock()
    resp1.status_code = 200
    resp1.json.return_value = {
        "id": "c1",
        "choices": [
            {
                "message": {
                    "role": "assistant",
                    "content": (
                        '<tool_call>{"name":"calculate","args":{"expression":"12 * 15"}}'
                        "</tool_call>"
                    ),
                }
            }
        ],
    }
    resp2 = MagicMock()
    resp2.status_code = 200
    resp2.json.return_value = {
        "id": "c2",
        "choices": [{"message": {"role": "assistant", "content": "12 times 15 equals 180."}}],
    }
    mock_client = MagicMock()
    mock_client.post = AsyncMock(side_effect=[resp1, resp2])
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)

    with patch("nadia.server.chat_proxy.httpx.AsyncClient", return_value=mock_client):
        r = client.post(
            "/v1/chat/completions",
            json={
                "model": "local",
                "messages": [{"role": "user", "content": "Multiply twelve by fifteen."}],
            },
        )
    assert r.status_code == 200
    body = r.json()
    assert "180" in body["choices"][0]["message"]["content"]
    assert len(body["nadia_tool_calls"]) == 1
    assert body["nadia_tool_calls"][0]["tool"] == "calculate"
    assert "180" in body["nadia_tool_calls"][0]["summary"]

    audit_resp = client.get("/nadia/tools/audit?limit=5").json()
    assert audit_resp["count"] == 1
    assert audit_resp["entries"][0]["tool"] == "calculate"


def test_gateway_streaming_passthrough_and_tool_call(tmp_path) -> None:
    import json

    audit = tmp_path / "stream_audit.jsonl"
    pol = ToolPolicy(allowed_roots=[tmp_path], audit_log_path=audit)
    app = create_app(
        upstream_url="http://127.0.0.1:18081",
        assistant_tools_enabled=True,
        default_system_prompt=True,
        tool_policy=pol,
    )
    client = TestClient(app)

    def _sse_lines(chunks: list[dict]) -> list[str]:
        out: list[str] = []
        for ch in chunks:
            out.append(f"data: {json.dumps(ch)}")
            out.append("")
        out.append("data: [DONE]")
        out.append("")
        return out

    class _FakeStreamResp:
        def __init__(self, lines: list[str]) -> None:
            self._lines = lines
            self._consumed = False

        async def __aenter__(self) -> _FakeStreamResp:
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def aiter_lines(self):
            if self._consumed:
                raise RuntimeError("StreamConsumed: aiter_lines called twice")
            self._consumed = True
            for ln in self._lines:
                yield ln

    def _make_client(line_batches: list[list[str]]) -> MagicMock:
        it = iter(line_batches)
        mc = MagicMock()
        mc.stream = lambda *a, **kw: _FakeStreamResp(next(it))
        mc.__aenter__ = AsyncMock(return_value=mc)
        mc.__aexit__ = AsyncMock(return_value=None)
        return mc

    # 1. Normal multi-chunk streaming reply (must not call aiter_lines twice)
    normal_lines = _sse_lines([
        {"choices": [{"delta": {"role": "assistant"}}]},
        {"choices": [{"delta": {"content": "Hello "}}]},
        {"choices": [{"delta": {"content": "world!"}}]},
    ])
    mock_client = _make_client([normal_lines])
    with patch("nadia.server.chat_proxy.httpx.AsyncClient", return_value=mock_client):
        r = client.post(
            "/v1/chat/completions",
            json={
                "model": "local",
                "messages": [{"role": "user", "content": "Say hi."}],
                "stream": True,
            },
        )
    assert r.status_code == 200
    assert "Hello " in r.text and "world!" in r.text and "[DONE]" in r.text

    # 2. Streaming <tool_call> interception -> guarded execute -> streamed final answer
    tc_lines = _sse_lines([
        {"choices": [{"delta": {"content": '<tool_call>{"name":"calculate",'}}]},
        {"choices": [{"delta": {"content": '"args":{"expression":"6 * 7"}}</tool_call>'}}]},
    ])
    final_lines = _sse_lines([
        {"choices": [{"delta": {"content": "Forty-two (42)."}}]},
    ])
    with patch(
        "nadia.server.chat_proxy.httpx.AsyncClient",
        return_value=_make_client([tc_lines, final_lines]),
    ):
        r2 = client.post(
            "/v1/chat/completions",
            json={
                "model": "local",
                "messages": [{"role": "user", "content": "Multiply six by seven."}],
                "stream": True,
            },
        )
    assert r2.status_code == 200
    assert "42" in r2.text and "<tool_call" not in r2.text
