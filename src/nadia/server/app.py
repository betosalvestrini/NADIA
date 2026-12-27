"""OpenAI-compatible local API gateway with SSE streaming, tools, search, optical recall & QNN."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import anyio
import httpx
import psutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from nadia_compute import run_qnn_prompt, stream_qnn_prompt
from nadia_memory import ClassLruTracker, KvSessionStore
from nadia_profiler import HardwareProfile, compute_memory_budget, probe_hardware
from nadia_vision import OpticalMemoryIndex, SubprocessOcrWorker

from nadia import __version__
from nadia.catalog.recommender import load_catalog, recommend_models
from nadia.catalog.sidecars import SidecarKind, recommend_full_stack, recommend_sidecars
from nadia.deploy.planner import DeploymentPlan
from nadia.server.routes_multimodal import register_multimodal_routes
from nadia.server.routes_sessions import register_session_routes
from nadia.tools.agent_loop import parse_tool_call, strip_tool_call_markup
from nadia.tools.assistant_prompt import (
    build_nadia_system_prompt,
    normalize_stt_query,
    resolve_followup_search_query,
    should_auto_web_search,
)
from nadia.tools.assistant_tools import route_assistant_tool
from nadia.tools.guardrails import ToolPolicy, execute_guarded_tool
from nadia.tools.web_search import format_search_context, search_web_live


def _read_rss_gb(pid: int | None) -> float | None:
    if pid is None:
        return None
    try:
        return round(psutil.Process(pid).memory_info().rss / (1024**3), 3)
    except (psutil.Error, OSError):
        return None


def _last_user_text(messages: list[dict[str, Any]]) -> str:
    for msg in reversed(messages):
        if msg.get("role") == "user":
            return str(msg.get("content") or "").strip()
    return ""


def _inject_before_last_user(messages: list[dict[str, Any]], block: str) -> list[dict[str, Any]]:
    updated = list(messages)
    for i in range(len(updated) - 1, -1, -1):
        if updated[i].get("role") == "user":
            orig = str(updated[i].get("content") or "")
            updated[i] = {**updated[i], "content": f"{block}\n\n{orig}"}
            break
    return updated


def create_app(
    plan: DeploymentPlan | None = None,
    profile: HardwareProfile | None = None,
    upstream_url: str | None = None,
    backend_pid: int | None = None,
    web_search_enabled: bool = False,
    web_search_mode: str | None = None,
    assistant_tools_enabled: bool = False,
    allow_side_effects: bool = False,
    tool_policy: ToolPolicy | None = None,
    default_system_prompt: bool = False,
    optical_recall_enabled: bool = False,
    optical_archive_dir: Path | None = None,
    slot_save_dir: Path | None = None,
    kv_store_dir: Path | None = None,
) -> FastAPI:
    """Create a FastAPI gateway wrapping a local N.A.D.I.A. backend or in-process QNN NPU."""
    host_profile = profile if profile is not None else probe_hardware()
    mem_budget = compute_memory_budget(host_profile)
    catalog = load_catalog()
    metrics: dict[str, float | int] = {"requests": 0, "last_tok_s": 0.0}
    in_process_qnn = plan is not None and plan.backend == "qnn"
    qnn_lock = asyncio.Lock()
    optical_index = OpticalMemoryIndex(optical_archive_dir)
    nadia_home = Path(os.environ.get("NADIA_HOME", Path.home() / ".nadia"))
    resolved_slot_dir = slot_save_dir or (plan.slot_save_path if plan else None) or (
        nadia_home / "kv_slots"
    )
    kv_store = KvSessionStore(kv_store_dir or (nadia_home / "kv_sessions"))
    kv_store.cleanup_stale_tmp_files()
    moe_tracker = ClassLruTracker(storage_class=host_profile.storage_class)
    active_tool_policy = (
        tool_policy
        if tool_policy is not None
        else ToolPolicy(allow_side_effects=allow_side_effects)
    )

    if web_search_mode is not None:
        resolved_search_mode = web_search_mode.strip().lower()
    else:
        resolved_search_mode = "always" if web_search_enabled else "off"

    app = FastAPI(
        title="N.A.D.I.A. Local Inference Gateway",
        version=__version__,
        description="Hardware-aware OpenAI-compatible gateway for 4-16 GB local LLM deployment.",
    )

    register_multimodal_routes(
        app,
        optical_index=optical_index,
        nadia_home=nadia_home,
        upstream_url=upstream_url,
        model_id=plan.model.id if plan else "local",
        budget_gb=mem_budget.total_model_budget_gb,
        tool_policy=active_tool_policy,
    )
    register_session_routes(
        app,
        kv_store=kv_store,
        resolved_slot_dir=Path(resolved_slot_dir),
        upstream_url=upstream_url,
    )

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "ram_tier": host_profile.ram_tier.value,
            "active_model": plan.model.id if plan else None,
            "active_backend": plan.backend if plan else None,
            "upstream_configured": upstream_url is not None or in_process_qnn,
            "web_search_enabled": resolved_search_mode != "off",
            "web_search_mode": resolved_search_mode,
            "assistant_tools_enabled": assistant_tools_enabled,
            "default_system_prompt": default_system_prompt,
            "optical_recall_enabled": optical_recall_enabled,
            "backend_pid": backend_pid,
        }

    @app.get("/v1/models")
    async def list_v1_models() -> dict[str, Any]:
        now = int(time.time())
        if plan is not None:
            data = [
                {
                    "id": plan.model.id,
                    "object": "model",
                    "created": now,
                    "owned_by": "nadia-local",
                    "meta": {
                        "backend": plan.backend,
                        "ctx_tokens": plan.ctx_tokens,
                        "kv_quant": plan.kv_quant,
                    },
                }
            ]
        else:
            recs = recommend_models(host_profile, catalog=catalog)
            data = [
                {
                    "id": rec.model.id,
                    "object": "model",
                    "created": now,
                    "owned_by": "nadia-catalog",
                    "meta": {
                        "status": rec.status.value,
                        "est_tok_s_formula": rec.est_tok_s,
                        "backend": rec.recommended_backend,
                    },
                }
                for rec in recs
            ]
        return {"object": "list", "data": data}

    @app.get("/nadia/search")
    async def nadia_search(q: str, max_results: int = 4) -> dict[str, Any]:
        results = search_web_live(q, max_results=max(1, min(max_results, 8)))
        return {
            "query": q,
            "count": len(results),
            "results": [r.model_dump() for r in results],
        }

    @app.post("/v1/chat/completions")
    async def chat_completions(request: Request) -> Any:
        if not upstream_url and not in_process_qnn:
            raise HTTPException(
                status_code=503,
                detail=(
                    "No upstream inference backend process is attached. Launch via "
                    "'nadia serve <model-id>' with an installed native backend binary."
                ),
            )

        payload: dict[str, Any] = await request.json()
        req_ws = payload.pop("web_search", None)
        use_tools = bool(payload.pop("assistant_tools", assistant_tools_enabled))
        use_default_prompt = bool(payload.pop("use_default_prompt", default_system_prompt))
        voice_mode = bool(payload.pop("voice_mode", False))
        use_optical = bool(payload.pop("optical_recall", optical_recall_enabled))
        use_optical_ocr = bool(payload.pop("optical_ocr", False))
        recalled_pages = []
        search_hits = []
        tool_result = None
        messages = list(payload.get("messages") or [])
        user_query = _last_user_text(messages)
        context_blocks: list[str] = []

        has_system = any(m.get("role") == "system" for m in messages)
        if use_default_prompt and not has_system:
            sys_prompt = build_nadia_system_prompt(
                voice_mode=voice_mode,
                web_search_enabled=(req_ws is not False and resolved_search_mode != "off")
                or req_ws is True,
                tools_enabled=use_tools,
                model_id=plan.model.id if plan else None,
                enable_model_tool_calls=use_tools,
                tool_policy=active_tool_policy,
            )
            messages = [{"role": "system", "content": sys_prompt}, *messages]

        if use_optical and user_query:
            if use_optical_ocr:
                ocr_worker = SubprocessOcrWorker(engine="auto")
                pairs = await anyio.to_thread.run_sync(
                    lambda: optical_index.recall_with_ocr(
                        user_query, worker=ocr_worker, limit=3
                    )
                )
                recalled_pages = [p for p, _ in pairs]
                snippet_lines = [
                    f"- {r.extracted_text.strip()}"
                    if (r is not None and r.extracted_text.strip())
                    else f"- {p.summary}"
                    for p, r in pairs
                    if (r is not None and r.extracted_text.strip()) or p.summary
                ]
            else:
                recalled_pages = optical_index.search(user_query, limit=3)
                snippet_lines = [f"- {p.summary}" for p in recalled_pages if p.summary]
            if recalled_pages and snippet_lines:
                messages = _inject_before_last_user(
                    messages, "Archived snippets:\n" + "\n".join(snippet_lines)
                )

        if use_tools and user_query:
            tool_query = normalize_stt_query(user_query)
            tool_result = await anyio.to_thread.run_sync(
                lambda: route_assistant_tool(tool_query, messages=messages)
            )
            if tool_result is not None:
                context_blocks.append(f"[TOOL RESULT - {tool_result.tool}]\n{tool_result.summary}")

        if isinstance(req_ws, bool):
            do_search = req_ws
        elif isinstance(req_ws, str) and req_ws.strip().lower() in {"auto", "always", "off"}:
            mode = req_ws.strip().lower()
            do_search = (
                mode == "always"
                or (
                    mode == "auto"
                    and should_auto_web_search(user_query, tool_handled=tool_result is not None)
                )
            )
        else:
            do_search = (
                resolved_search_mode == "always"
                or (
                    resolved_search_mode == "auto"
                    and should_auto_web_search(user_query, tool_handled=tool_result is not None)
                )
            )

        if do_search and user_query:
            search_query = resolve_followup_search_query(messages, user_query)
            search_hits = search_web_live(search_query, max_results=4)
            if search_hits:
                context_blocks.append(
                    format_search_context(search_query, search_hits, voice_mode=voice_mode)
                )

        if context_blocks:
            joined_ctx = "\n\n".join(context_blocks)
            has_prior_assistant = any(m.get("role") == "assistant" for m in messages)
            if has_prior_assistant:
                # In multi-turn chats, place fresh tool/search facts right on the active turn
                # so small 2B-3B models never overlook them behind earlier conversation history.
                messages = _inject_before_last_user(messages, joined_ctx)
            elif messages and messages[0].get("role") == "system":
                messages[0] = {
                    **messages[0],
                    "content": f"{messages[0].get('content', '')}\n\n{joined_ctx}".strip(),
                }
            else:
                messages = [{"role": "system", "content": joined_ctx}, *messages]
        payload["messages"] = messages

        if in_process_qnn and plan is not None:
            return await _handle_qnn_chat(
                plan=plan,
                payload=payload,
                qnn_lock=qnn_lock,
                metrics=metrics,
                search_hits=search_hits,
                recalled_pages=recalled_pages,
                tool_result=tool_result,
            )

        payload.setdefault("cache_prompt", True)
        if (
            plan is not None
            and plan.model.supports_thinking_toggle
            and plan.thinking_disabled
            and "think" not in payload
        ):
            payload["think"] = False
            ctk = dict(payload.get("chat_template_kwargs") or {})
            ctk.setdefault("enable_thinking", False)
            payload["chat_template_kwargs"] = ctk

        assert upstream_url is not None
        target = f"{upstream_url.rstrip('/')}/v1/chat/completions"

        if payload.get("stream") is True:
            async def _stream_proxy() -> AsyncIterator[bytes]:
                metrics["requests"] = int(metrics["requests"]) + 1
                seen_calls: set[str] = set()
                cur_payload = dict(payload)
                async with httpx.AsyncClient(timeout=300.0) as client:
                    for hop in range(active_tool_policy.max_tool_hops + 1):
                        if not use_tools or hop >= active_tool_policy.max_tool_hops:
                            async with client.stream("POST", target, json=cur_payload) as resp:
                                async for chunk in resp.aiter_bytes():
                                    yield chunk
                            return

                        # Peek initial text buffer so normal replies stream immediately while
                        # <tool_call> directives are intercepted and executed under guardrails.
                        buf_lines: list[bytes] = []
                        buf_text = ""
                        intercepting = False
                        passthrough = False
                        done_early = False
                        async with client.stream("POST", target, json=cur_payload) as resp:
                            async for raw_line in resp.aiter_lines():
                                line_bytes = (raw_line + "\n").encode("utf-8")
                                if passthrough:
                                    yield line_bytes
                                    continue
                                if not raw_line.startswith("data: "):
                                    if not intercepting:
                                        buf_lines.append(line_bytes)
                                    continue
                                data_str = raw_line[6:].strip()
                                if data_str == "[DONE]":
                                    done_early = True
                                    if not intercepting:
                                        buf_lines.append(line_bytes)
                                    break
                                try:
                                    obj = json.loads(data_str)
                                    delta = (
                                        (obj.get("choices") or [{}])[0]
                                        .get("delta", {})
                                        .get("content")
                                        or ""
                                    )
                                except ValueError:
                                    delta = ""
                                buf_text += str(delta)
                                if not intercepting:
                                    stripped = buf_text.lstrip()
                                    if stripped.startswith("<tool_call"):
                                        intercepting = True
                                        continue
                                    # Wait while empty (role chunk) or prefix could match.
                                    if not stripped or (
                                        "<tool_call".startswith(stripped.lower())
                                        and len(stripped) < 12
                                    ):
                                        buf_lines.append(line_bytes)
                                        continue
                                    for b_line in buf_lines:
                                        yield b_line
                                    buf_lines.clear()
                                    yield line_bytes
                                    passthrough = True

                        if passthrough:
                            return
                        if not intercepting:
                            for b_line in buf_lines:
                                yield b_line
                            if not done_early:
                                yield b"data: [DONE]\n\n"
                            return

                        parsed = parse_tool_call(buf_text)
                        if parsed is None:
                            clean_txt = strip_tool_call_markup(buf_text)
                            ev = {
                                "id": f"chatcmpl-tool-{int(time.time())}",
                                "object": "chat.completion.chunk",
                                "created": int(time.time()),
                                "model": plan.model.id if plan else "local",
                                "choices": [
                                    {
                                        "index": 0,
                                        "delta": {"content": clean_txt},
                                        "finish_reason": "stop",
                                    }
                                ],
                            }
                            yield f"data: {json.dumps(ev)}\n\n".encode()
                            yield b"data: [DONE]\n\n"
                            return

                        t_name, t_args = parsed
                        sig = f"{t_name}:{json.dumps(t_args, sort_keys=True)}"
                        if sig in seen_calls:
                            break
                        seen_calls.add(sig)
                        res = await anyio.to_thread.run_sync(
                            lambda n=t_name, a=t_args: execute_guarded_tool(
                                n, a, policy=active_tool_policy
                            )
                        )
                        cur_msgs = list(cur_payload.get("messages") or [])
                        cur_msgs.append({"role": "assistant", "content": buf_text})
                        cur_msgs.append(
                            {
                                "role": "user",
                                "content": (
                                    f"[TOOL RESULT - {res.tool}]\n{res.summary}\n\n"
                                    "Now answer the user directly and naturally using this result."
                                ),
                            }
                        )
                        cur_payload["messages"] = cur_msgs

                yield b"data: [DONE]\n\n"

            return StreamingResponse(_stream_proxy(), media_type="text/event-stream")

        start = time.perf_counter()
        model_tool_calls: list[dict[str, Any]] = []
        seen_calls_sync: set[str] = set()
        cur_payload_sync = dict(payload)
        body: Any = None
        resp_status = 200
        try:
            async with httpx.AsyncClient(timeout=300.0) as client:
                max_hops = active_tool_policy.max_tool_hops if use_tools else 0
                for hop in range(max_hops + 1):
                    resp = await client.post(target, json=cur_payload_sync)
                    resp_status = resp.status_code
                    try:
                        body = resp.json()
                    except ValueError as exc:
                        raise HTTPException(
                            status_code=502, detail="Upstream backend returned non-JSON response."
                        ) from exc
                    if not isinstance(body, dict) or not use_tools or hop >= max_hops:
                        break
                    msg_txt = str(
                        ((body.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                    )
                    parsed = parse_tool_call(msg_txt)
                    if parsed is None:
                        break
                    t_name, t_args = parsed
                    sig = f"{t_name}:{json.dumps(t_args, sort_keys=True)}"
                    if sig in seen_calls_sync:
                        break
                    seen_calls_sync.add(sig)
                    t_res = await anyio.to_thread.run_sync(
                        lambda n=t_name, a=t_args: execute_guarded_tool(
                            n, a, policy=active_tool_policy
                        )
                    )
                    model_tool_calls.append(t_res.model_dump(mode="json"))
                    cur_msgs = list(cur_payload_sync.get("messages") or [])
                    cur_msgs.append({"role": "assistant", "content": msg_txt})
                    cur_msgs.append(
                        {
                            "role": "user",
                            "content": (
                                f"[TOOL RESULT - {t_res.tool}]\n{t_res.summary}\n\n"
                                "Now answer the user directly and naturally using this result."
                            ),
                        }
                    )
                    cur_payload_sync["messages"] = cur_msgs
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail=f"Upstream backend request failed: {exc}",
            ) from exc

        elapsed = max(time.perf_counter() - start, 1e-6)
        metrics["requests"] = int(metrics["requests"]) + 1

        if isinstance(body, dict):
            choices = body.get("choices") or []
            if choices and isinstance(choices[0], dict):
                msg_obj = choices[0].get("message")
                if isinstance(msg_obj, dict) and "<tool_call" in str(msg_obj.get("content") or ""):
                    msg_obj["content"] = strip_tool_call_markup(str(msg_obj["content"]))
            timings = body.get("timings")
            pred_tps = timings.get("predicted_per_second") if isinstance(timings, dict) else None
            usage = body.get("usage")
            if isinstance(pred_tps, (int, float)) and pred_tps > 0:
                metrics["last_tok_s"] = round(float(pred_tps), 2)
            elif isinstance(usage, dict) and isinstance(
                usage.get("completion_tokens"), (int, float)
            ):
                metrics["last_tok_s"] = round(float(usage["completion_tokens"]) / elapsed, 2)
            if search_hits:
                body["nadia_sources"] = [r.model_dump() for r in search_hits]
            if recalled_pages:
                body["nadia_recalled_pages"] = [p.model_dump(mode="json") for p in recalled_pages]
            if tool_result is not None:
                body["nadia_tool_result"] = tool_result.model_dump(mode="json")
            if model_tool_calls:
                body["nadia_tool_calls"] = model_tool_calls

        return JSONResponse(status_code=resp_status, content=body)

    @app.get("/nadia/probe")
    async def nadia_probe() -> dict[str, Any]:
        return {
            "hardware": host_profile.model_dump(mode="json"),
            "memory_budget": mem_budget.model_dump(mode="json"),
        }

    @app.get("/nadia/recommendations")
    async def nadia_recommendations(
        task: str | None = None,
        include_incompatible: bool = False,
    ) -> dict[str, Any]:
        recs = recommend_models(
            host_profile, catalog=catalog, task=task, include_incompatible=include_incompatible
        )
        return {
            "ram_tier": host_profile.ram_tier.value,
            "count": len(recs),
            "estimate_note": "est_tok_s values are formula estimates, not measured benchmarks.",
            "recommendations": [r.model_dump(mode="json") for r in recs],
        }

    @app.get("/nadia/sidecars")
    async def nadia_sidecars(
        kind: str | None = None,
        include_incompatible: bool = False,
    ) -> dict[str, Any]:
        kind_enum = SidecarKind(kind.strip().lower()) if kind else None
        recs = recommend_sidecars(
            host_profile, kind=kind_enum, include_incompatible=include_incompatible
        )
        return {
            "ram_tier": host_profile.ram_tier.value,
            "count": len(recs),
            "sidecars": [r.model_dump(mode="json") for r in recs],
        }

    @app.get("/nadia/stack")
    async def nadia_stack(task: str | None = None) -> dict[str, Any]:
        return recommend_full_stack(host_profile, task=task).model_dump(mode="json")

    @app.get("/nadia/moe-telemetry")
    async def nadia_moe_telemetry() -> dict[str, Any]:
        snap = moe_tracker.sample_process(backend_pid)
        return {
            "is_moe": bool(plan and plan.model.requires_moe_streaming),
            "offload_mode": plan.offload_mode if plan else None,
            **snap.model_dump(mode="json"),
        }

    @app.get("/nadia/telemetry")
    async def nadia_telemetry() -> dict[str, Any]:
        vm = psutil.virtual_memory()
        gw_rss_gb = round(psutil.Process(os.getpid()).memory_info().rss / (1024**3), 3)
        if in_process_qnn:
            backend_rss_gb: float | None = gw_rss_gb
            total_rss_gb = gw_rss_gb
        else:
            backend_rss_gb = _read_rss_gb(backend_pid)
            total_rss_gb = round(gw_rss_gb + (backend_rss_gb or 0.0), 3)
        avail_gb = round(vm.available / (1024**3), 2)
        try:
            swap = psutil.swap_memory()
            swap_used_mb: float | None = round(swap.used / (1024**2), 2)
            swap_percent: float | None = swap.percent
            swap_pressure_warning = avail_gb < 0.75 or swap.percent >= 85.0
        except (RuntimeError, OSError):
            swap_used_mb = None
            swap_percent = None
            swap_pressure_warning = avail_gb < 0.75

        payload_out: dict[str, Any] = {
            "gateway_rss_mb": round(gw_rss_gb * 1024, 2),
            "backend_rss_gb": backend_rss_gb,
            "total_rss_gb": total_rss_gb,
            "system_available_ram_gb": avail_gb,
            "system_ram_percent": vm.percent,
            "swap_used_mb": swap_used_mb,
            "swap_percent": swap_percent,
            "swap_pressure_warning": swap_pressure_warning,
            "active_backend": plan.backend if plan else None,
            "active_model": plan.model.id if plan else None,
            "requests_served": metrics["requests"],
            "last_tok_s": metrics["last_tok_s"],
        }
        if plan is not None and plan.model.requires_moe_streaming:
            payload_out["moe_telemetry"] = moe_tracker.sample_process(backend_pid).model_dump(
                mode="json"
            )
        return payload_out

    return app


async def _handle_qnn_chat(
    *,
    plan: DeploymentPlan,
    payload: dict[str, Any],
    qnn_lock: asyncio.Lock,
    metrics: dict[str, float | int],
    search_hits: list[Any],
    recalled_pages: list[Any],
    tool_result: Any,
) -> Any:
    qnn_messages = list(payload.get("messages") or [])
    max_toks = int(payload.get("max_tokens", 128))
    completion_id = f"chatcmpl-qnn-{int(time.time())}"
    created_ts = int(time.time())

    if payload.get("stream") is True:
        async def _qnn_sse_stream() -> AsyncIterator[bytes]:
            async with qnn_lock:
                it = stream_qnn_prompt(
                    model_dir=plan.model_path, messages=qnn_messages, max_tokens=max_toks
                )
                while True:
                    ev = await anyio.to_thread.run_sync(lambda: next(it, None))
                    if ev is None:
                        break
                    if ev["event"] == "token":
                        chunk = {
                            "id": completion_id,
                            "object": "chat.completion.chunk",
                            "created": created_ts,
                            "model": plan.model.id,
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": {"content": ev["delta"]},
                                    "finish_reason": None,
                                }
                            ],
                        }
                        yield f"data: {json.dumps(chunk)}\n\n".encode()
                    elif ev["event"] == "done":
                        m = ev["metrics"]
                        metrics["requests"] = int(metrics["requests"]) + 1
                        metrics["last_tok_s"] = m["decode_tok_s"]
                        final_chunk: dict[str, Any] = {
                            "id": completion_id,
                            "object": "chat.completion.chunk",
                            "created": created_ts,
                            "model": plan.model.id,
                            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                            "nadia_timings": m,
                        }
                        if search_hits:
                            final_chunk["nadia_sources"] = [r.model_dump() for r in search_hits]
                        if recalled_pages:
                            final_chunk["nadia_recalled_pages"] = [
                                p.model_dump(mode="json") for p in recalled_pages
                            ]
                        if tool_result is not None:
                            final_chunk["nadia_tool_result"] = tool_result.model_dump(mode="json")
                        yield f"data: {json.dumps(final_chunk)}\n\n".encode()
                yield b"data: [DONE]\n\n"

        return StreamingResponse(_qnn_sse_stream(), media_type="text/event-stream")

    async with qnn_lock:
        try:
            result = await anyio.to_thread.run_sync(
                lambda: run_qnn_prompt(
                    model_dir=plan.model_path, messages=qnn_messages, max_tokens=max_toks
                )
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    metrics["requests"] = int(metrics["requests"]) + 1
    metrics["last_tok_s"] = result["decode_tok_s"]
    body: dict[str, Any] = {
        "id": completion_id,
        "object": "chat.completion",
        "created": created_ts,
        "model": plan.model.id,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": result["text"]},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": result["prompt_tokens"],
            "completion_tokens": result["completion_tokens"],
            "total_tokens": result["prompt_tokens"] + result["completion_tokens"],
        },
        "nadia_timings": result,
    }
    if search_hits:
        body["nadia_sources"] = [r.model_dump() for r in search_hits]
    if recalled_pages:
        body["nadia_recalled_pages"] = [p.model_dump(mode="json") for p in recalled_pages]
    if tool_result is not None:
        body["nadia_tool_result"] = tool_result.model_dump(mode="json")
    return JSONResponse(status_code=200, content=body)
