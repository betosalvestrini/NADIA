"""Chat completion proxy helpers: SSE <tool_call> interception, sync loop & QNN handler."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import AsyncIterator
from typing import Any

import anyio
import httpx
import psutil
from fastapi import HTTPException
from fastapi.responses import JSONResponse, StreamingResponse
from nadia_compute import run_qnn_prompt, stream_qnn_prompt

from nadia.deploy.planner import DeploymentPlan
from nadia.tools.agent_loop import parse_tool_call, strip_tool_call_markup
from nadia.tools.guardrails import ToolPolicy, execute_guarded_tool


def read_rss_gb(pid: int | None) -> float | None:
    if pid is None:
        return None
    try:
        return round(psutil.Process(pid).memory_info().rss / (1024**3), 3)
    except (psutil.Error, OSError):
        return None


def _content_to_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = [
            str(item.get("text") or "")
            for item in content
            if isinstance(item, dict) and item.get("type") == "text"
        ]
        return " ".join(p for p in parts if p)
    return str(content or "")


def last_user_text(messages: list[dict[str, Any]]) -> str:
    for msg in reversed(messages):
        if msg.get("role") == "user":
            return _content_to_text(msg.get("content")).strip()
    return ""


def inject_before_last_user(messages: list[dict[str, Any]], block: str) -> list[dict[str, Any]]:
    updated = list(messages)
    for i in range(len(updated) - 1, -1, -1):
        if updated[i].get("role") == "user":
            orig = updated[i].get("content")
            if isinstance(orig, list):
                new_parts = list(orig)
                for j, item in enumerate(new_parts):
                    if isinstance(item, dict) and item.get("type") == "text":
                        txt = str(item.get("text") or "")
                        new_parts[j] = {**item, "text": f"{block}\n\n{txt}"}
                        break
                else:
                    new_parts.insert(0, {"type": "text", "text": block})
                updated[i] = {**updated[i], "content": new_parts}
            else:
                orig_str = str(orig or "")
                updated[i] = {**updated[i], "content": f"{block}\n\n{orig_str}"}
            break
    return updated


def extract_data_url_images(messages: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """Return list of (mime_subtype, base64_data) from image_url parts in the last user msg."""
    for msg in reversed(messages):
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if not isinstance(content, list):
            return []
        out: list[tuple[str, str]] = []
        for item in content:
            if not isinstance(item, dict) or item.get("type") != "image_url":
                continue
            url_obj = item.get("image_url")
            url = str(url_obj.get("url") if isinstance(url_obj, dict) else url_obj or "")
            if url.startswith("data:image/") and ";base64," in url:
                header, b64 = url.split(",", 1)
                mime_sub = header[len("data:image/") :].split(";", 1)[0].strip().lower() or "png"
                out.append((mime_sub, b64))
        return out
    return []


def strip_image_url_parts(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove image_url content items so non-VLM llama-server instances never return HTTP 400."""
    cleaned: list[dict[str, Any]] = []
    for msg in messages:
        content = msg.get("content")
        if isinstance(content, list):
            kept = [
                it
                for it in content
                if not (isinstance(it, dict) and it.get("type") == "image_url")
            ]
            if len(kept) == 1 and isinstance(kept[0], dict) and kept[0].get("type") == "text":
                cleaned.append({**msg, "content": str(kept[0].get("text") or "")})
            else:
                cleaned.append({**msg, "content": _content_to_text(kept)})
        else:
            cleaned.append(msg)
    return cleaned


def _extract_sse_line_delta(line_str: str) -> tuple[bool, bool, str]:
    """Parse one SSE line -> (is_data_line, is_done, content_delta)."""
    if not line_str.startswith("data: "):
        return False, False, ""
    data_str = line_str[6:].strip()
    if data_str == "[DONE]":
        return True, True, ""
    try:
        obj = json.loads(data_str)
        delta = (obj.get("choices") or [{}])[0].get("delta", {}).get("content") or ""
    except ValueError:
        delta = ""
    return True, False, str(delta)


async def proxy_chat_stream(
    *,
    target: str,
    payload: dict[str, Any],
    model_id: str,
    use_tools: bool,
    active_tool_policy: ToolPolicy,
    metrics: dict[str, float | int],
    ui_events: bool = False,
    ui_prelude: list[dict[str, Any]] | None = None,
    tool_result: Any = None,
    http_client: httpx.AsyncClient | None = None,
) -> StreamingResponse:
    """Stream SSE chat completions while intercepting native <tool_call> directives."""

    async def _stream_proxy() -> AsyncIterator[bytes]:
        metrics["requests"] = int(metrics["requests"]) + 1
        seen_calls: set[str] = set()
        if tool_result is not None and getattr(tool_result, "tool", None):
            seen_calls.add(f"__pre__:{tool_result.tool}")
        cur_payload = dict(payload)
        emitted_speaking = False
        if ui_events and ui_prelude:
            for ev in ui_prelude:
                yield f"data: {json.dumps(ev)}\n\n".encode()
        if http_client is not None:
            client_cm = None
            client = http_client
        else:
            client_cm = httpx.AsyncClient(timeout=300.0)
            client = await client_cm.__aenter__()
        try:
            for hop in range(active_tool_policy.max_tool_hops + 1):
                if not use_tools or hop >= active_tool_policy.max_tool_hops:
                    if ui_events and not emitted_speaking:
                        yield b'data: {"nadia_state": "speaking"}\n\n'
                        emitted_speaking = True
                    async with client.stream("POST", target, json=cur_payload) as resp:
                        if isinstance(resp, httpx.Response) or hasattr(resp, "aiter_bytes"):
                            async for chunk in resp.aiter_bytes():
                                yield chunk
                        else:
                            async for raw_line in resp.aiter_lines():
                                yield (raw_line + "\n").encode("utf-8")
                    return

                buf_lines: list[bytes] = []
                buf_text = ""
                intercepting = False
                passthrough = False
                done_early = False
                async with client.stream("POST", target, json=cur_payload) as resp:
                    if isinstance(resp, httpx.Response):
                        raw_buf = b""
                        async for chunk in resp.aiter_bytes():
                            if passthrough:
                                yield chunk
                                continue
                            raw_buf += chunk
                            while b"\n" in raw_buf:
                                raw_b, raw_buf = raw_buf.split(b"\n", 1)
                                line_bytes = raw_b + b"\n"
                                raw_line = raw_b.decode("utf-8", errors="replace").rstrip("\r")
                                is_data, is_done, delta = _extract_sse_line_delta(raw_line)
                                if not is_data:
                                    if not intercepting:
                                        buf_lines.append(line_bytes)
                                    continue
                                if is_done:
                                    done_early = True
                                    if not intercepting:
                                        buf_lines.append(line_bytes)
                                    break
                                buf_text += delta
                                if not intercepting:
                                    stripped = buf_text.lstrip()
                                    if stripped.startswith("<tool_call"):
                                        intercepting = True
                                        continue
                                    if not stripped or (
                                        "<tool_call".startswith(stripped.lower())
                                        and len(stripped) < 12
                                    ):
                                        buf_lines.append(line_bytes)
                                        continue
                                    if ui_events and not emitted_speaking:
                                        yield b'data: {"nadia_state": "speaking"}\n\n'
                                        emitted_speaking = True
                                    for b_line in buf_lines:
                                        yield b_line
                                    buf_lines.clear()
                                    yield line_bytes
                                    passthrough = True
                                    if raw_buf:
                                        yield raw_buf
                                        raw_buf = b""
                                    break
                            if done_early:
                                break
                        if passthrough and raw_buf:
                            yield raw_buf
                    else:
                        async for raw_line in resp.aiter_lines():
                            line_bytes = (raw_line + "\n").encode("utf-8")
                            if passthrough:
                                yield line_bytes
                                continue
                            is_data, is_done, delta = _extract_sse_line_delta(raw_line)
                            if not is_data:
                                if not intercepting:
                                    buf_lines.append(line_bytes)
                                continue
                            if is_done:
                                done_early = True
                                if not intercepting:
                                    buf_lines.append(line_bytes)
                                break
                            buf_text += delta
                            if not intercepting:
                                stripped = buf_text.lstrip()
                                if stripped.startswith("<tool_call"):
                                    intercepting = True
                                    continue
                                if not stripped or (
                                    "<tool_call".startswith(stripped.lower())
                                    and len(stripped) < 12
                                ):
                                    buf_lines.append(line_bytes)
                                    continue
                                if ui_events and not emitted_speaking:
                                    yield b'data: {"nadia_state": "speaking"}\n\n'
                                    emitted_speaking = True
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
                    if not clean_txt.strip() and hop == 0:
                        retry_msgs = [
                            *list(cur_payload.get("messages") or []),
                            {
                                "role": "user",
                                "content": (
                                    "Please answer the user's request directly in plain text "
                                    "without any <tool_call> tags."
                                ),
                            },
                        ]
                        retry_payload = {**cur_payload, "messages": retry_msgs}
                        if ui_events and not emitted_speaking:
                            yield b'data: {"nadia_state": "speaking"}\n\n'
                            emitted_speaking = True
                        async with client.stream("POST", target, json=retry_payload) as r_resp:
                            if isinstance(r_resp, httpx.Response) or hasattr(
                                r_resp, "aiter_bytes"
                            ):
                                async for r_chunk in r_resp.aiter_bytes():
                                    yield r_chunk
                            else:
                                async for r_line in r_resp.aiter_lines():
                                    yield (r_line + "\n").encode("utf-8")
                        return
                    ev = {
                        "id": f"chatcmpl-tool-{int(time.time())}",
                        "object": "chat.completion.chunk",
                        "created": int(time.time()),
                        "model": model_id,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": clean_txt},
                                "finish_reason": "stop",
                            }
                        ],
                    }
                    if ui_events and not emitted_speaking:
                        yield b'data: {"nadia_state": "speaking"}\n\n'
                    yield f"data: {json.dumps(ev)}\n\n".encode()
                    yield b"data: [DONE]\n\n"
                    return

                t_name, t_args = parsed
                sig = f"{t_name}:{json.dumps(t_args, sort_keys=True)}"
                if sig in seen_calls or f"__pre__:{t_name}" in seen_calls:
                    fallback = (
                        str(tool_result.summary)
                        if tool_result is not None and getattr(tool_result, "summary", None)
                        else strip_tool_call_markup(buf_text)
                    )
                    if fallback:
                        ev = {
                            "id": f"chatcmpl-tool-{int(time.time())}",
                            "object": "chat.completion.chunk",
                            "created": int(time.time()),
                            "model": model_id,
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": {"content": fallback},
                                    "finish_reason": "stop",
                                }
                            ],
                        }
                        if ui_events and not emitted_speaking:
                            yield b'data: {"nadia_state": "speaking"}\n\n'
                        yield f"data: {json.dumps(ev)}\n\n".encode()
                    yield b"data: [DONE]\n\n"
                    return
                seen_calls.add(sig)
                if ui_events:
                    ev_s = {"nadia_state": "searching", "detail": f"Running {t_name}..."}
                    yield f"data: {json.dumps(ev_s)}\n\n".encode()
                res = await anyio.to_thread.run_sync(
                    lambda n=t_name, a=t_args: execute_guarded_tool(
                        n, a, policy=active_tool_policy
                    )
                )
                if ui_events:
                    yield f"data: {json.dumps({'nadia_tool_call': res.tool})}\n\n".encode()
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
        finally:
            if client_cm is not None:
                await client_cm.__aexit__(None, None, None)

    return StreamingResponse(_stream_proxy(), media_type="text/event-stream")


async def proxy_chat_sync(
    *,
    target: str,
    payload: dict[str, Any],
    use_tools: bool,
    active_tool_policy: ToolPolicy,
    metrics: dict[str, float | int],
    search_hits: list[Any],
    recalled_pages: list[Any],
    tool_result: Any,
    http_client: httpx.AsyncClient | None = None,
) -> JSONResponse:
    """Forward non-streaming chat completions with optional bounded <tool_call> loop."""
    start = time.perf_counter()
    model_tool_calls: list[dict[str, Any]] = []
    seen_calls_sync: set[str] = set()
    if tool_result is not None and getattr(tool_result, "tool", None):
        seen_calls_sync.add(f"__pre__:{tool_result.tool}")
    cur_payload_sync = dict(payload)
    body: Any = None
    resp_status = 200
    if http_client is not None:
        client_cm = None
        client = http_client
    else:
        client_cm = httpx.AsyncClient(timeout=300.0)
        client = await client_cm.__aenter__()
    try:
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
            if sig in seen_calls_sync or f"__pre__:{t_name}" in seen_calls_sync:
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
    finally:
        if client_cm is not None:
            await client_cm.__aexit__(None, None, None)

    elapsed = max(time.perf_counter() - start, 1e-6)
    metrics["requests"] = int(metrics["requests"]) + 1

    if isinstance(body, dict):
        choices = body.get("choices") or []
        if choices and isinstance(choices[0], dict):
            msg_obj = choices[0].get("message")
            if isinstance(msg_obj, dict):
                raw_content = str(msg_obj.get("content") or "")
                had_tool_markup = "<tool_call" in raw_content
                if had_tool_markup:
                    msg_obj["content"] = strip_tool_call_markup(raw_content)
                if not str(msg_obj.get("content") or "").strip():
                    if tool_result is not None and getattr(tool_result, "summary", None):
                        msg_obj["content"] = str(tool_result.summary)
                    elif had_tool_markup and resp_status == 200:
                        retry_msgs = [
                            *list(cur_payload_sync.get("messages") or []),
                            {
                                "role": "user",
                                "content": (
                                    "Please answer the user's request directly in plain text "
                                    "without any <tool_call> tags."
                                ),
                            },
                        ]
                        retry_payload = {**cur_payload_sync, "messages": retry_msgs}
                        try:
                            async with httpx.AsyncClient(timeout=300.0) as retry_client:
                                retry_resp = await retry_client.post(target, json=retry_payload)
                            if retry_resp.status_code == 200:
                                retry_body = retry_resp.json()
                                retry_txt = str(
                                    (
                                        (retry_body.get("choices") or [{}])[0].get("message")
                                        or {}
                                    ).get("content")
                                    or ""
                                )
                                retry_clean = strip_tool_call_markup(retry_txt).strip()
                                if retry_clean:
                                    msg_obj["content"] = retry_clean
                        except (httpx.HTTPError, ValueError):
                            pass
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


async def handle_qnn_chat(
    *,
    plan: DeploymentPlan,
    payload: dict[str, Any],
    qnn_lock: asyncio.Lock,
    metrics: dict[str, float | int],
    search_hits: list[Any],
    recalled_pages: list[Any],
    tool_result: Any,
    ui_events: bool = False,
    ui_prelude: list[dict[str, Any]] | None = None,
) -> Any:
    """Handle in-process Qualcomm Hexagon NPU chat completions (sync or SSE)."""
    qnn_messages = list(payload.get("messages") or [])
    max_toks = int(payload.get("max_tokens", 128))
    completion_id = f"chatcmpl-qnn-{int(time.time())}"
    created_ts = int(time.time())

    if payload.get("stream") is True:
        async def _qnn_sse_stream() -> AsyncIterator[bytes]:
            if ui_events and ui_prelude:
                for ev_p in ui_prelude:
                    yield f"data: {json.dumps(ev_p)}\n\n".encode()
            emitted_speaking = False
            async with qnn_lock:
                loop = asyncio.get_running_loop()
                queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()
                cancel_ev = threading.Event()

                def _worker() -> None:
                    try:
                        for item in stream_qnn_prompt(
                            model_dir=plan.model_path,
                            messages=qnn_messages,
                            max_tokens=max_toks,
                        ):
                            if cancel_ev.is_set():
                                break
                            loop.call_soon_threadsafe(queue.put_nowait, ("event", item))
                    except Exception as exc:
                        loop.call_soon_threadsafe(queue.put_nowait, ("error", str(exc)))
                    finally:
                        loop.call_soon_threadsafe(queue.put_nowait, ("eof", None))

                worker = threading.Thread(target=_worker, name="nadia-qnn-stream", daemon=True)
                worker.start()
                try:
                    while True:
                        kind, item = await queue.get()
                        if kind == "eof":
                            break
                        if kind == "error":
                            err_chunk = {
                                "id": completion_id,
                                "object": "chat.completion.chunk",
                                "created": created_ts,
                                "model": plan.model.id,
                                "error": {"message": f"QNN runtime error: {item}"},
                                "choices": [
                                    {"index": 0, "delta": {}, "finish_reason": "stop"}
                                ],
                            }
                            yield f"data: {json.dumps(err_chunk)}\n\n".encode()
                            break
                        ev = item
                        if ev["event"] == "token":
                            if ui_events and not emitted_speaking:
                                yield b'data: {"nadia_state": "speaking"}\n\n'
                                emitted_speaking = True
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
                                final_chunk["nadia_sources"] = [
                                    r.model_dump() for r in search_hits
                                ]
                            if recalled_pages:
                                final_chunk["nadia_recalled_pages"] = [
                                    p.model_dump(mode="json") for p in recalled_pages
                                ]
                            if tool_result is not None:
                                final_chunk["nadia_tool_result"] = tool_result.model_dump(
                                    mode="json"
                                )
                            yield f"data: {json.dumps(final_chunk)}\n\n".encode()
                finally:
                    cancel_ev.set()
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
