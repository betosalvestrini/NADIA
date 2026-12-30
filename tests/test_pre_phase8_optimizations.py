"""Unit tests for Pre-Phase 8 optimizations and small-model/QNN fixes."""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from nadia_profiler import StorageClass, simulate_profile
from starlette.requests import Request

from nadia.catalog.recommender import compute_optimal_context, find_model
from nadia.deploy.planner import DeploymentPlan
from nadia.server.chat_proxy import handle_qnn_chat, proxy_chat_stream
from nadia.server.routes_ui import register_ui_routes
from nadia.tools.assistant_prompt import (
    build_nadia_prompt_parts,
    should_enable_model_tool_calls,
)
from nadia.tools.guardrails import ToolPolicy
from nadia.tools.personal_tools import _load_state, _save_state
from nadia.ui.mascots import UiPreferences, load_ui_prefs, save_ui_prefs


def test_invariant_system_prompt_prefix_across_turns() -> None:
    s1, h1 = build_nadia_prompt_parts(
        voice_mode=False,
        web_search_enabled=True,
        tools_enabled=True,
        model_id="llama-3.2-1b-q4",
        enable_model_tool_calls=False,
        user_query="Explain how CPU caches work.",
    )
    s2, h2 = build_nadia_prompt_parts(
        voice_mode=False,
        web_search_enabled=True,
        tools_enabled=True,
        model_id="llama-3.2-1b-q4",
        enable_model_tool_calls=True,
        user_query="Save a pancake recipe to my notes",
    )
    # Static prefix stays byte-for-byte identical so llama-server preserves its KV cache.
    assert s1 == s2
    assert h1 == ""
    assert "save_recipe" in h2
    assert "<tool_call>" in h2


def test_should_enable_model_tool_calls_gating() -> None:
    assert should_enable_model_tool_calls("Explain TCP vs UDP") is False
    assert should_enable_model_tool_calls("Write a Python function to sort a list") is False
    assert should_enable_model_tool_calls("hello") is False
    assert should_enable_model_tool_calls("What is the weather?", tool_already_ran=True) is False
    assert should_enable_model_tool_calls("Turn on the living room lamp") is True
    assert should_enable_model_tool_calls("List files in Downloads") is True
    assert should_enable_model_tool_calls("Explain this file in Downloads") is True
    assert (
        should_enable_model_tool_calls(
            "Explain something", promoted_cold_tools=["manage_checklist"]
        )
        is True
    )
    assert (
        should_enable_model_tool_calls(
            "Explain what RAM bandwidth means in 2 short sentences.",
            promoted_cold_tools=["device_status"],
        )
        is False
    )


def test_mtime_cache_ui_prefs_and_personal_state(tmp_path: Path) -> None:
    prefs = UiPreferences(persona_name="Nova", theme_id="cyber-teal")
    save_ui_prefs(prefs, nadia_home=tmp_path)
    p1 = load_ui_prefs(nadia_home=tmp_path)
    assert p1.persona_name == "Nova"
    # Mutating returned copy must not poison the cached instance.
    p1.persona_name = "Mutated"
    p2 = load_ui_prefs(nadia_home=tmp_path)
    assert p2.persona_name == "Nova"

    # External disk edit invalidates cache cleanly.
    prefs_file = tmp_path / "ui_prefs.json"
    raw = json.loads(prefs_file.read_text(encoding="utf-8"))
    raw["persona_name"] = "Atlas-Longer"
    prefs_file.write_text(json.dumps(raw), encoding="utf-8")
    p3 = load_ui_prefs(nadia_home=tmp_path)
    assert p3.persona_name == "Atlas-Longer"

    state_file = tmp_path / "assistant_state.json"
    _save_state({"notes": [{"id": 1, "text": "alpha"}], "reminders": [], "timers": []}, state_file)
    s1 = _load_state(state_file)
    s1["notes"].append({"id": 2, "text": "poison"})
    s2 = _load_state(state_file)
    assert len(s2["notes"]) == 1

    time.sleep(0.01)
    updated = {"notes": [{"id": 1, "text": "alpha"}, {"id": 2, "text": "beta"}]}
    state_file.write_text(json.dumps(updated), encoding="utf-8")
    st = state_file.stat()
    os.utime(state_file, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    s3 = _load_state(state_file)
    assert len(s3["notes"]) == 2


def test_widgets_includes_merged_telemetry(tmp_path: Path) -> None:
    app = FastAPI()
    prof = simulate_profile(16.0, StorageClass.NVME)
    register_ui_routes(
        app,
        host_profile=prof,
        nadia_home=tmp_path,
        telemetry_provider=lambda: {
            "active_model": "llama-3.2-1b-q4",
            "active_backend": "ik_llama",
            "last_tok_s": 77.5,
            "backend_rss_gb": 1.2,
            "swap_pressure_warning": True,
        },
    )
    widgets_ep = next(
        r.endpoint for r in app.routes if getattr(r, "path", None) == "/nadia/ui/widgets"
    )
    out = asyncio.run(widgets_ep(refresh_weather=False))
    assert "telemetry" in out
    assert out["telemetry"]["swap_pressure_warning"] is True
    assert out["telemetry"]["active_model"] == "llama-3.2-1b-q4"
    assert out["telemetry"]["last_tok_s"] == 77.5


def test_proxy_chat_stream_real_httpx_bytes_passthrough() -> None:
    async def _handler(request: httpx.Request) -> httpx.Response:
        sse = (
            b'data: {"choices":[{"delta":{"content":"Hello"}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":" world"}}]}\n\n'
            b"data: [DONE]\n\n"
        )
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    async def _run() -> bytes:
        transport = httpx.MockTransport(_handler)
        async with httpx.AsyncClient(transport=transport) as client:
            resp = await proxy_chat_stream(
                target="http://mock.local/v1/chat/completions",
                payload={"model": "m", "messages": [{"role": "user", "content": "hi"}]},
                model_id="m",
                use_tools=True,
                active_tool_policy=ToolPolicy(),
                metrics={"requests": 0, "last_tok_s": 0.0},
                ui_events=True,
                http_client=client,
            )
            chunks = [c async for c in resp.body_iterator]
            return b"".join(
                c if isinstance(c, bytes) else c.encode("utf-8") for c in chunks
            )

    body = asyncio.run(_run()).decode("utf-8")
    assert '"nadia_state": "speaking"' in body
    assert '"Hello"' in body
    assert '" world"' in body
    assert "data: [DONE]" in body


def test_qnn_sse_stream_single_thread_and_error_chunk(tmp_path: Path) -> None:
    spec = find_model("qwen2.5-1.5b-qnn")
    assert spec is not None
    fake_plan = DeploymentPlan(
        model=spec,
        model_path=tmp_path,
        backend="qnn",
        binary_path="in-process:onnxruntime-genai",
        mode="serve",
        command=["in-process:qnn"],
        env={},
        offload_mode="npu",
        gpu_layers=0,
        ctx_tokens=4096,
        kv_quant="q8_0",
        est_ram_gb=1.6,
        est_tok_s=25.0,
        use_mmap=True,
        use_mlock=False,
        warnings=[],
    )

    def _boom_gen(*args, **kwargs):
        yield {"event": "token", "delta": "Hi"}
        raise RuntimeError("synthetic native error")

    async def _run() -> str:
        with patch("nadia.server.chat_proxy.stream_qnn_prompt", side_effect=_boom_gen):
            resp = await handle_qnn_chat(
                plan=fake_plan,
                payload={"stream": True, "messages": [{"role": "user", "content": "hi"}]},
                qnn_lock=asyncio.Lock(),
                metrics={"requests": 0, "last_tok_s": 0.0},
                search_hits=[],
                recalled_pages=[],
                tool_result=None,
            )
            chunks = [c async for c in resp.body_iterator]
            return b"".join(
                c if isinstance(c, bytes) else c.encode("utf-8") for c in chunks
            ).decode("utf-8")

    out = asyncio.run(_run())
    assert '"Hi"' in out
    assert "synthetic native error" in out
    assert "data: [DONE]" in out


def test_deepseek_r1_15b_thinking_toggle_and_q8_kv() -> None:
    spec = find_model("deepseek-r1-1.5b-q4")
    assert spec is not None
    assert spec.supports_thinking_toggle is True
    _ctx, kv, _reason = compute_optimal_context(spec, simulate_profile(16.0, StorageClass.NVME))
    assert kv == "q8_0"


def test_household_routes_registered_after_split(tmp_path: Path) -> None:
    app = FastAPI()
    register_ui_routes(
        app, host_profile=simulate_profile(8.0, StorageClass.NVME), nadia_home=tmp_path
    )
    paths = {getattr(r, "path", None) for r in app.routes}
    for expected in (
        "/nadia/ui/tasks",
        "/nadia/ui/calendars",
        "/nadia/ui/calendar/events",
        "/nadia/ui/memory",
        "/nadia/voice/voices",
    ):
        assert expected in paths
    # Verify Starlette Request import stays valid if future async POST checks are added.
    assert Request is not None and SimpleNamespace is not None
