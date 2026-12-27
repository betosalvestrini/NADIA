"""Unit tests for Phase 1.5 features: adaptive repack, optical recall gateway, QNN SSE, setup."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from nadia_profiler import StorageClass, simulate_profile
from starlette.requests import Request
from typer.testing import CliRunner

from nadia.catalog.recommender import find_model
from nadia.cli import app
from nadia.deploy.planner import create_deployment_plan
from nadia.server.app import create_app


def _make_request(payload: dict) -> Request:
    body = json.dumps(payload).encode("utf-8")

    async def _receive() -> dict:
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/nadia/test",
        "headers": [(b"content-type", b"application/json")],
    }
    return Request(scope, _receive)


def _get_endpoint(fastapi_app, path: str, method: str = "GET"):
    for route in fastapi_app.routes:
        if getattr(route, "path", None) == path and method in getattr(route, "methods", set()):
            return route.endpoint
    raise AssertionError(f"Route {method} {path} not found")


def test_adaptive_repack_and_cache_ram_sizing() -> None:
    spec_3b = find_model("llama-3.2-3b-q4")
    assert spec_3b is not None

    # Roomy free RAM (8.5 GB available > 2.0 * 2.5 = 5.0 GB) -> auto keeps repacking enabled.
    roomy = simulate_profile(16.0, StorageClass.NVME, channels=2).model_copy(
        update={"available_ram_gb": 8.5}
    )
    p_auto_roomy = create_deployment_plan(spec_3b, roomy, repack="auto")
    assert "--no-repack" not in p_auto_roomy.command
    assert "-cram" in p_auto_roomy.command

    # Force off -> emits --no-repack.
    p_off = create_deployment_plan(spec_3b, roomy, repack="off")
    assert "--no-repack" in p_off.command

    # Tight free RAM (3.5 GB < 5.0 GB) -> auto disables repacking.
    tight = simulate_profile(16.0, StorageClass.NVME, channels=2).model_copy(
        update={"available_ram_gb": 3.5}
    )
    p_auto_tight = create_deployment_plan(spec_3b, tight, repack="auto")
    assert "--no-repack" in p_auto_tight.command

    # Force on overrides tight heuristic.
    p_on = create_deployment_plan(spec_3b, tight, repack="on")
    assert "--no-repack" not in p_on.command


def test_optical_recall_gateway_and_qnn_sse_streaming(tmp_path: Path) -> None:
    spec_qnn = find_model("qwen2.5-1.5b-qnn")
    assert spec_qnn is not None
    profile = simulate_profile(16.0, StorageClass.NVME, channels=2)
    plan = create_deployment_plan(spec_qnn, profile, mode="serve", model_path=tmp_path)
    plan = plan.model_copy(update={"backend": "qnn"})

    fastapi_app = create_app(
        plan=plan,
        profile=profile,
        optical_recall_enabled=True,
        optical_archive_dir=tmp_path / "optical",
    )

    archive_ep = _get_endpoint(fastapi_app, "/nadia/archive", "POST")
    recall_ep = _get_endpoint(fastapi_app, "/nadia/recall", "GET")
    chat_ep = _get_endpoint(fastapi_app, "/v1/chat/completions", "POST")

    def _fake_stream(**kwargs):
        msgs = kwargs.get("messages") or []
        assert any("ZEBRA-7491-DELTA" in str(m.get("content", "")) for m in msgs)
        yield {"event": "token", "delta": "Hello "}
        yield {"event": "token", "delta": "ZEBRA-7491-DELTA"}
        yield {
            "event": "done",
            "metrics": {
                "text": "Hello ZEBRA-7491-DELTA",
                "prompt_tokens": 42,
                "completion_tokens": 4,
                "load_s": 0.0,
                "cached": True,
                "ttft_ms": 12.5,
                "prompt_tok_s": 500.0,
                "decode_tok_s": 60.0,
                "device": "npu_qnn_htp",
                "rss_gb": 1.9,
            },
        }

    async def _run() -> None:
        arch = await archive_ep(
            _make_request(
                {
                    "page_id": "sec-1",
                    "session_id": "s1",
                    "turn_range": "1-4",
                    "image_path": "sec-1.png",
                    "tags": ["zebra", "build", "code"],
                    "summary": "Build verification code is ZEBRA-7491-DELTA.",
                }
            )
        )
        assert arch["status"] == "archived"

        rec = await recall_ep(q="zebra build code", limit=3)
        assert rec["count"] == 1

        async def _inline_run_sync(fn, *args, **kwargs):
            return fn(*args)

        with (
            patch("nadia.server.chat_proxy.stream_qnn_prompt", side_effect=_fake_stream),
            patch("nadia.server.chat_proxy.anyio.to_thread.run_sync", side_effect=_inline_run_sync),
        ):
            resp = await chat_ep(
                _make_request(
                    {
                        "model": "qwen2.5-1.5b-qnn",
                        "messages": [{"role": "user", "content": "What is the zebra build code?"}],
                        "stream": True,
                        "max_tokens": 32,
                    }
                )
            )
            chunks = []
            async for chunk in resp.body_iterator:
                chunks.append(chunk.decode("utf-8") if isinstance(chunk, bytes) else str(chunk))
            joined = "".join(chunks)
            assert "ZEBRA-7491-DELTA" in joined
            assert "nadia_recalled_pages" in joined
            assert "data: [DONE]" in joined

    asyncio.run(_run())


def test_cli_setup_dry_run() -> None:
    runner = CliRunner()
    res = runner.invoke(app, ["setup", "--dry-run"])
    assert res.exit_code == 0, res.output
    assert "N.A.D.I.A. Zero-Config Setup" in res.output
    assert "Next steps:" in res.output


def test_qnn_gateway_serializes_concurrent_requests_and_recovers(tmp_path: Path) -> None:
    spec_qnn = find_model("qwen2.5-1.5b-qnn")
    assert spec_qnn is not None
    profile = simulate_profile(16.0, StorageClass.NVME, channels=2)
    plan = create_deployment_plan(spec_qnn, profile, mode="serve", model_path=tmp_path)
    plan = plan.model_copy(update={"backend": "qnn"})
    fastapi_app = create_app(plan=plan, profile=profile, optical_archive_dir=tmp_path / "opt")
    chat_ep = _get_endpoint(fastapi_app, "/v1/chat/completions", "POST")

    active = 0
    max_active = 0
    call_num = 0

    def _fake_run(**kwargs):
        nonlocal active, max_active, call_num
        call_num += 1
        active += 1
        max_active = max(max_active, active)
        try:
            if call_num == 1:
                raise RuntimeError("transient qnn error")
            return {
                "text": f"ok-{call_num}",
                "prompt_tokens": 5,
                "completion_tokens": 2,
                "load_s": 0.0,
                "cached": True,
                "prompt_tok_s": 100.0,
                "decode_tok_s": 50.0,
                "device": "qnn_ep_configured",
                "rss_gb": 1.9,
            }
        finally:
            active -= 1

    async def _inline_run_sync(fn, *args, **kwargs):
        await asyncio.sleep(0.02)
        return fn(*args)

    # First call fails, lock must be released so subsequent concurrent calls succeed serially.
    async def _run_full() -> None:
        with (
            patch("nadia.server.chat_proxy.run_qnn_prompt", side_effect=_fake_run),
            patch("nadia.server.chat_proxy.anyio.to_thread.run_sync", side_effect=_inline_run_sync),
        ):
            try:
                await chat_ep(
                    _make_request(
                        {
                            "model": "qwen2.5-1.5b-qnn",
                            "messages": [{"role": "user", "content": "fail"}],
                        }
                    )
                )
            except RuntimeError:
                pass

            res_a, res_b = await asyncio.gather(
                chat_ep(
                    _make_request(
                        {
                            "model": "qwen2.5-1.5b-qnn",
                            "messages": [{"role": "user", "content": "b"}],
                        }
                    )
                ),
                chat_ep(
                    _make_request(
                        {
                            "model": "qwen2.5-1.5b-qnn",
                            "messages": [{"role": "user", "content": "c"}],
                        }
                    )
                ),
            )
            assert res_a.status_code == 200
            assert res_b.status_code == 200
            assert max_active == 1

    asyncio.run(_run_full())
