"""OpenAI-compatible local API gateway with SSE streaming, tools, search, optical recall & QNN."""

from __future__ import annotations

import asyncio
import os
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
import httpx
import psutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from nadia_memory import ClassLruTracker, KvSessionStore
from nadia_profiler import HardwareProfile, compute_memory_budget, probe_hardware
from nadia_vision import OpticalMemoryIndex, SubprocessOcrWorker

from nadia import __version__
from nadia.catalog.recommender import load_catalog, recommend_models
from nadia.catalog.sidecars import SidecarKind, recommend_full_stack, recommend_sidecars
from nadia.deploy.planner import DeploymentPlan
from nadia.server.auth import install_gateway_auth_middleware
from nadia.server.chat_proxy import (
    extract_data_url_images,
    handle_qnn_chat,
    inject_before_last_user,
    last_user_text,
    proxy_chat_stream,
    proxy_chat_sync,
    read_rss_gb,
    strip_image_url_parts,
)
from nadia.server.pairing import parse_client_caps
from nadia.server.routes_agents import register_agents_routes
from nadia.server.routes_appliance import register_appliance_routes
from nadia.server.routes_cluster import register_cluster_routes
from nadia.server.routes_docker import register_docker_routes
from nadia.server.routes_docs import register_docs_routes
from nadia.server.routes_mcp import register_mcp_routes
from nadia.server.routes_memory_learn import register_memory_learn_routes
from nadia.server.routes_multimodal import register_multimodal_routes
from nadia.server.routes_pool import register_pool_routes
from nadia.server.routes_privacy import register_privacy_routes
from nadia.server.routes_sessions import register_session_routes
from nadia.server.routes_ui import register_ui_routes
from nadia.tools.assistant_prompt import (
    build_nadia_prompt_parts,
    normalize_stt_query,
    resolve_followup_search_query,
    should_enable_model_tool_calls,
)
from nadia.tools.assistant_tools import route_assistant_tool
from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER, ToolPolicy
from nadia.tools.web_search import format_search_context, search_web_live

_SETUP_CONCIERGE_RE = re.compile(
    r"\b(?:help me set ?up|setup options|configure nadia|connect my phone|pair my phone|"
    r"show qr code|phone pairing)\b",
    flags=re.I,
)

# Re-export helpers for backward compatibility
_read_rss_gb = read_rss_gb
_last_user_text = last_user_text
_inject_before_last_user = inject_before_last_user
_handle_qnn_chat = handle_qnn_chat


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
    model_switcher: Any = None,
    runtime_ctx: dict[str, Any] | None = None,
    api_key: str | None = None,
    model_pool: Any = None,
    cluster_token: str | None = None,
    serve_only: bool = False,
    node_name: str | None = None,
    advertised_host: str = "127.0.0.1",
    advertised_port: int = 8080,
) -> FastAPI:
    """Create a FastAPI gateway wrapping a local N.A.D.I.A. backend or in-process QNN NPU."""
    host_profile = profile if profile is not None else probe_hardware()
    mem_budget = compute_memory_budget(host_profile)
    catalog = load_catalog()
    metrics: dict[str, float | int] = {"requests": 0, "last_tok_s": 0.0}
    ctx: dict[str, Any] = runtime_ctx if runtime_ctx is not None else {}
    ctx.setdefault("plan", plan)
    ctx.setdefault("upstream_url", upstream_url)
    ctx.setdefault("backend_pid", backend_pid)
    ctx.setdefault("in_process_qnn", plan is not None and plan.backend == "qnn")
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

    from nadia.agents.scheduler import tick_due_schedules
    from nadia.agents.tasks import AgentTaskManager, set_active_task_manager

    task_manager = AgentTaskManager(
        nadia_home=nadia_home,
        runtime_ctx=ctx,
        base_tool_policy=active_tool_policy,
    )
    task_manager.store.recover_stale_running()
    set_active_task_manager(task_manager)

    @asynccontextmanager
    async def _lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        client = httpx.AsyncClient(
            timeout=300.0,
            limits=httpx.Limits(max_connections=16, max_keepalive_connections=8),
        )
        app_instance.state.http_client = client
        app_instance.state.agent_task_manager = task_manager
        stop_sched = asyncio.Event()

        async def _scheduler_loop() -> None:
            while not stop_sched.is_set():
                try:
                    tick_due_schedules(task_manager, nadia_home=nadia_home, start_background=True)
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(stop_sched.wait(), timeout=30.0)
                except asyncio.TimeoutError:
                    continue

        sched_task = asyncio.create_task(_scheduler_loop())
        try:
            yield
        finally:
            stop_sched.set()
            sched_task.cancel()
            try:
                await sched_task
            except (asyncio.CancelledError, Exception):
                pass
            await client.aclose()
            app_instance.state.http_client = None

    app = FastAPI(
        title="N.A.D.I.A. Local Inference Gateway",
        version=__version__,
        description="Hardware-aware OpenAI-compatible gateway for 4-16 GB local LLM deployment.",
        lifespan=_lifespan,
    )
    app.state.http_client = None
    if api_key:
        install_gateway_auth_middleware(app, api_key)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "tauri://localhost",
            "http://tauri.localhost",
            "https://tauri.localhost",
            "capacitor://localhost",
            "ionic://localhost",
            "http://localhost",
            "https://localhost",
        ],
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-NADIA-Token",
            "X-NADIA-Client-Caps",
            "X-NADIA-Agent",
            "X-NADIA-Profile",
        ],
        expose_headers=[
            "X-NADIA-Client-Caps-Ack",
            "X-NADIA-Agent-Handoff",
            "X-NADIA-Context-Guard",
        ],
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
    register_pool_routes(
        app,
        host_profile=host_profile,
        model_pool=model_pool,
        runtime_ctx=ctx,
    )
    register_cluster_routes(
        app,
        host_profile=host_profile,
        cluster_token=cluster_token,
        runtime_ctx=ctx,
    )
    def _build_telemetry_snapshot(*, full: bool = False) -> dict[str, Any]:
        vm = psutil.virtual_memory()
        gw_rss_gb = round(psutil.Process(os.getpid()).memory_info().rss / (1024**3), 3)
        cur_plan = ctx.get("plan")
        cur_pid = ctx.get("backend_pid")
        cur_qnn = bool(ctx.get("in_process_qnn"))
        b_rss: float | None = gw_rss_gb if cur_qnn else read_rss_gb(cur_pid)
        avail_gb = round(vm.available / (1024**3), 2)
        snap: dict[str, Any] = {
            "active_model": cur_plan.model.id if cur_plan else None,
            "active_backend": cur_plan.backend if cur_plan else None,
            "gateway_rss_mb": round(gw_rss_gb * 1024, 2),
            "backend_rss_gb": b_rss,
            "system_available_ram_gb": avail_gb,
            "system_ram_percent": vm.percent,
            "last_tok_s": metrics["last_tok_s"],
        }
        if not full:
            snap["ctx_tokens"] = cur_plan.ctx_tokens if cur_plan else None
            snap["kv_quant"] = cur_plan.kv_quant if cur_plan else None
            return snap
        total_rss_gb = gw_rss_gb if cur_qnn else round(gw_rss_gb + (b_rss or 0.0), 3)
        try:
            swap = psutil.swap_memory()
            swap_used_mb: float | None = round(swap.used / (1024**2), 2)
            swap_percent: float | None = swap.percent
            swap_pressure_warning = avail_gb < 0.75 or swap.percent >= 85.0
        except (RuntimeError, OSError):
            swap_used_mb = None
            swap_percent = None
            swap_pressure_warning = avail_gb < 0.75
        snap.update(
            {
                "total_rss_gb": total_rss_gb,
                "swap_used_mb": swap_used_mb,
                "swap_percent": swap_percent,
                "swap_pressure_warning": swap_pressure_warning,
                "requests_served": metrics["requests"],
            }
        )
        if cur_plan is not None and cur_plan.model.requires_moe_streaming:
            snap["moe_telemetry"] = moe_tracker.sample_process(cur_pid).model_dump(mode="json")
        if model_pool is not None and len(model_pool.list_slots()) > 1:
            snap["pool"] = model_pool.status_summary()["slots"]
        return snap

    def _collect_telemetry() -> dict[str, Any]:
        return _build_telemetry_snapshot(full=False)

    if not serve_only:
        register_ui_routes(
            app,
            host_profile=host_profile,
            nadia_home=nadia_home,
            telemetry_provider=_collect_telemetry,
            model_switcher=model_switcher,
            runtime_ctx=ctx,
            optical_index=optical_index,
            tool_policy=active_tool_policy,
        )
    register_appliance_routes(
        app,
        host_profile=host_profile,
        runtime_ctx=ctx,
        serve_only=serve_only,
        node_name=node_name,
        advertised_host=advertised_host,
        advertised_port=advertised_port,
        gateway_token=api_key or "",
    )
    register_docs_routes(app)
    register_mcp_routes(app)
    register_memory_learn_routes(app, nadia_home=nadia_home)
    register_agents_routes(app, nadia_home=nadia_home, task_manager=task_manager)
    register_docker_routes(app, host_profile=host_profile, nadia_home=nadia_home)
    register_privacy_routes(app, nadia_home=nadia_home)

    from nadia.ops import HibernateController

    hibernate_ctrl = HibernateController(
        on_save_kv=None,
        on_stop_backend=None,
        on_wake_backend=None,
    )
    app.state.hibernate_ctrl = hibernate_ctrl

    @app.get("/health")
    async def health() -> dict[str, Any]:
        cur_plan = ctx.get("plan")
        cur_upstream = ctx.get("upstream_url")
        cur_qnn = bool(ctx.get("in_process_qnn"))
        return {
            "status": "ok",
            "version": __version__,
            "ram_tier": host_profile.ram_tier.value,
            "serve_only": bool(serve_only),
            "active_model": cur_plan.model.id if cur_plan else None,
            "active_backend": cur_plan.backend if cur_plan else None,
            "vision_ready": bool(cur_plan and getattr(cur_plan, "mmproj_path", None)),
            "upstream_configured": cur_upstream is not None or cur_qnn,
            "web_search_enabled": resolved_search_mode != "off",
            "web_search_mode": resolved_search_mode,
            "assistant_tools_enabled": assistant_tools_enabled,
            "default_system_prompt": default_system_prompt,
            "optical_recall_enabled": optical_recall_enabled,
            "backend_pid": ctx.get("backend_pid"),
        }

    @app.get("/v1/models")
    async def list_v1_models() -> dict[str, Any]:
        now = int(time.time())
        cur_plan = ctx.get("plan")
        if cur_plan is not None:
            data = [
                {
                    "id": cur_plan.model.id,
                    "object": "model",
                    "created": now,
                    "owned_by": "nadia-local",
                    "meta": {
                        "backend": cur_plan.backend,
                        "ctx_tokens": cur_plan.ctx_tokens,
                        "kv_quant": cur_plan.kv_quant,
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
        payload: dict[str, Any] = await request.json()
        req_model = str(payload.get("model") or "")
        if req_model.startswith("cloud:"):
            from nadia.server.cloud_providers import call_cloud_chat, stream_cloud_chat

            temp = float(payload.get("temperature") or 0.7)
            max_tok = int(payload.get("max_tokens") or 1024)
            msgs = list(payload.get("messages") or [])
            try:
                if bool(payload.get("stream")):
                    return StreamingResponse(
                        stream_cloud_chat(req_model, msgs, temperature=temp, max_tokens=max_tok),
                        media_type="text/event-stream",
                    )
                cloud_resp = await anyio.to_thread.run_sync(
                    lambda: call_cloud_chat(
                        req_model,
                        msgs,
                        temperature=temp,
                        max_tokens=max_tok,
                    )
                )
            except (PermissionError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return JSONResponse(cloud_resp)

        cur_plan = ctx.get("plan")
        cur_upstream = ctx.get("upstream_url")
        cur_qnn = bool(ctx.get("in_process_qnn"))
        selected_slot = None
        if model_pool is not None and model_pool.list_slots():
            from nadia.server.multi_model_router import resolve_pool_slot

            selected_slot, _slot_reason = resolve_pool_slot(
                model_pool,
                requested_model=req_model,
                messages=list(payload.get("messages") or []),
                task_hint=payload.pop("task", None),
                has_tools=bool(payload.get("assistant_tools", assistant_tools_enabled)),
            )
            if selected_slot is not None and selected_slot.upstream_url:
                cur_upstream = selected_slot.upstream_url
        if not cur_upstream and not cur_qnn:
            raise HTTPException(
                status_code=503,
                detail=(
                    "No upstream inference backend process is attached. Launch via "
                    "'nadia serve <model-id>' with an installed native backend binary."
                ),
            )

        req_ws = payload.pop("web_search", None)
        grammar_mode = payload.pop("grammar_mode", None)
        verify_pass = bool(
            payload.pop("verify_pass", False)
            or request.headers.get("x-nadia-verify") == "1"
        )
        use_tools = bool(payload.pop("assistant_tools", assistant_tools_enabled))
        use_default_prompt = bool(payload.pop("use_default_prompt", default_system_prompt))
        voice_mode = bool(payload.pop("voice_mode", False))
        use_optical = bool(payload.pop("optical_recall", optical_recall_enabled))
        use_optical_ocr = bool(payload.pop("optical_ocr", False))
        optical_session_id = payload.pop("optical_session_id", None)
        raw_doc_rag = payload.pop("doc_rag", False)
        use_doc_rag = (
            raw_doc_rag
            if isinstance(raw_doc_rag, bool)
            else str(raw_doc_rag or "").strip().lower() in {"true", "1", "on", "always"}
        )
        raw_doc_ids = payload.pop("doc_ids", None)
        doc_ids_filter = (
            [str(d) for d in raw_doc_ids if str(d).strip()]
            if isinstance(raw_doc_ids, list)
            else None
        )
        ui_events = bool(payload.pop("nadia_ui_events", False))
        req_agent_id = payload.pop("nadia_agent", None)
        req_pii_redact = bool(payload.pop("pii_redaction", False))
        ui_prelude: list[dict[str, Any]] = []
        recalled_pages = []
        doc_hits = []
        handbook_hits = []
        search_hits = []
        a2ui_surfaces: list[dict[str, Any]] = []
        tool_result = None
        redacted_count = 0
        messages = list(payload.get("messages") or [])
        user_query = last_user_text(messages)
        context_blocks: list[str] = []

        # Phase 16A: Adaptive user learning, invariant core card & <1 ms correction aliases
        from nadia.memory_learn import (
            LearnedMemoryStore,
            detect_learning_candidate,
            format_learned_memory_context,
        )
        from nadia.ui.a2ui import build_ask_remember_surface, build_setup_concierge_surface
        from nadia.ui.mascots import load_ui_prefs

        ui_prefs_turn = load_ui_prefs(nadia_home=nadia_home)
        client_caps = parse_client_caps(request.headers.get("x-nadia-client-caps"))
        learn_store: LearnedMemoryStore | None = None
        core_card_text = ""
        if ui_prefs_turn.learning_mode != "off" and user_query:
            from nadia.memory_learn.store import default_learned_memory_db_path

            if default_learned_memory_db_path(nadia_home).is_file():
                learn_store = LearnedMemoryStore(nadia_home=nadia_home)
                core_card_text = learn_store.get_core_card("admin").text
                rewritten_q, rule_hints = learn_store.apply_correction_rules(user_query)
                if rewritten_q != user_query:
                    user_query = rewritten_q
                ep_hits = learn_store.search_memories(
                    user_query,
                    profile_id="admin",
                    agent_id=str(req_agent_id or ""),
                    limit=2,
                )
                mem_block = format_learned_memory_context(ep_hits, rule_hints)
                if mem_block:
                    context_blocks.append(mem_block)
            cand = detect_learning_candidate(user_query)
            if cand is not None:
                if ui_prefs_turn.learning_mode == "auto":
                    if learn_store is None:
                        learn_store = LearnedMemoryStore(nadia_home=nadia_home)
                    if cand.rule_type and cand.trigger_phrase and cand.replacement:
                        learn_store.add_correction_rule(
                            cand.trigger_phrase,
                            cand.replacement,
                            rule_type=cand.rule_type,
                        )
                    else:
                        learn_store.add_memory(cand.text, kind=cand.kind)
                elif ui_prefs_turn.learning_mode == "ask":
                    surf = build_ask_remember_surface(
                        kind=cand.kind,
                        text=cand.text,
                        reason=cand.reason,
                        trigger_phrase=cand.trigger_phrase,
                        rule_type=cand.rule_type,
                        replacement=cand.replacement,
                    )
                    a2ui_surfaces.append(surf.model_dump(mode="json"))
        if user_query and _SETUP_CONCIERGE_RE.search(user_query):
            setup_surf = build_setup_concierge_surface(
                web_cache_enabled=ui_prefs_turn.web_cache_enabled,
                learning_mode=ui_prefs_turn.learning_mode,
            )
            a2ui_surfaces.append(setup_surf.model_dump(mode="json"))

        # Phase 10: Independent Persona Agent resolution + bounded @mention handoff
        from nadia.agents.runtime import (
            build_agent_system_prompt,
            resolve_active_agent,
            scope_tool_policy_for_agent,
        )

        active_agent, cleaned_agent_query, _agent_handoff = resolve_active_agent(
            str(req_agent_id) if req_agent_id else None,
            user_query,
            nadia_home=nadia_home,
            audit_path=active_tool_policy.resolved_audit_path(),
        )
        effective_policy = active_tool_policy
        if active_agent is not None:
            effective_policy = scope_tool_policy_for_agent(active_agent, active_tool_policy)
            if not optical_session_id:
                optical_session_id = active_agent.resolved_optical_namespace()
            if _agent_handoff and cleaned_agent_query != user_query:
                user_query = cleaned_agent_query
            if not any(m.get("role") == "system" for m in messages):
                messages = [
                    {"role": "system", "content": build_agent_system_prompt(active_agent)},
                    *messages,
                ]
            if ui_events:
                ui_prelude.append(
                    {
                        "nadia_meta": {
                            "agent": {
                                "id": active_agent.id,
                                "name": active_agent.name,
                                "handoff": _agent_handoff,
                            }
                        }
                    }
                )
        # Ensure downstream tool/prompt code respects agent policy ceiling
        active_tool_policy_turn = effective_policy
        # When talking to the default companion (Mochi), surface enabled specialists only when
        # the query references delegation/background work or an enabled agent's name/ID.
        if active_agent is None and use_tools and user_query:
            from nadia.agents.store import list_agents as _list_enabled_agents

            q_del = user_query.lower()
            delegation_kw = any(
                k in q_del
                for k in (
                    "delegate",
                    "hand off",
                    "handoff",
                    "background",
                    "schedule",
                    "research report",
                    "report on",
                    "agent",
                )
            )
            enabled_list = [a for a in _list_enabled_agents(nadia_home) if a.enabled]
            name_hit = any(
                (a.id.lower() in q_del)
                or (a.persona_name and a.persona_name.lower() in q_del)
                for a in enabled_list
            )
            if enabled_list and (delegation_kw or name_hit):
                roster = ", ".join(f"{a.display_name()} ({a.id})" for a in enabled_list[:12])
                context_blocks.append(
                    f"[ENABLED SPECIALIST AGENTS] You can hand off background tasks via "
                    f"`delegate_agent_task(agent_id, task)`: {roster}."
                )

        # Vision handling: native --mmproj passthrough when loaded, else transient OCR fallback.
        attached_imgs = extract_data_url_images(messages)
        vision_ready = bool(cur_plan and getattr(cur_plan, "mmproj_path", None))
        if attached_imgs and not vision_ready and client_caps.get("ocr") != "device":
            import base64 as _b64
            import tempfile as _tf

            from nadia.rag.extractors import extract_image_ocr_text

            ocr_texts: list[str] = []
            max_img_bytes = 8 * 1024 * 1024
            for idx_img, (ext_sub, b64_str) in enumerate(attached_imgs[:4], start=1):
                try:
                    raw_img = _b64.b64decode(b64_str, validate=False)
                except Exception:
                    continue
                if len(raw_img) > max_img_bytes:
                    continue
                suffix = f".{ext_sub if ext_sub in {'png', 'jpg', 'jpeg', 'webp'} else 'png'}"
                with _tf.TemporaryDirectory(prefix="nadia_chat_img_") as td_img:
                    img_p = Path(td_img) / f"img_{idx_img}{suffix}"
                    img_p.write_bytes(raw_img)
                    txt = await anyio.to_thread.run_sync(lambda p=img_p: extract_image_ocr_text(p))
                    if txt:
                        ocr_texts.append(f"Image {idx_img}:\n{txt}")
            messages = strip_image_url_parts(messages)
            if ocr_texts:
                context_blocks.append("[ATTACHED IMAGE OCR]\n" + "\n\n".join(ocr_texts))
            else:
                context_blocks.append(
                    "[ATTACHED IMAGE NOTICE]\nNo readable text was detected by local OCR. "
                    "Pass --mmproj <projector.gguf> to 'nadia serve' with a vision-capable model "
                    "for full visual understanding."
                )

        def _ha_llm_resolver(
            target_name: str, entities: list[dict[str, Any]]
        ) -> dict[str, Any] | None:
            if not cur_upstream:
                return None
            import json as _json

            import httpx as _httpx

            lines = [
                f"- {e.get('entity_id')}: {e.get('name')}"
                for e in entities[:80]
                if e.get("entity_id")
            ]
            prompt_sys = (
                "Match the user's device description to Home Assistant entity_id(s). "
                "Reply ONLY with compact JSON: "
                '{"entity_id": "<id>"} for one clear match, '
                '{"ambiguous": ["<id1>", "<id2>"]} if multiple match similarly, '
                'or {"entity_id": null} if none match.'
            )
            prompt_usr = f"Requested device: {target_name}\nDevices:\n" + "\n".join(lines)
            req_body = {
                "model": cur_plan.model.id if cur_plan else "local",
                "messages": [
                    {"role": "system", "content": prompt_sys},
                    {"role": "user", "content": prompt_usr},
                ],
                "temperature": 0,
                "max_tokens": 96,
                "chat_template_kwargs": {"enable_thinking": False},
            }
            try:
                url_up = f"{str(cur_upstream).rstrip('/')}/v1/chat/completions"
                with _httpx.Client(timeout=8.0) as client:
                    r = client.post(url_up, json=req_body)
                    r.raise_for_status()
                    txt = str(r.json()["choices"][0]["message"]["content"] or "").strip()
                m_obj = re.search(r"\{.*?\}", txt, flags=re.S)
                if not m_obj:
                    return None
                parsed = _json.loads(m_obj.group(0))
                return parsed if isinstance(parsed, dict) else None
            except Exception:
                return None

        if use_tools and user_query:
            tool_query = normalize_stt_query(user_query)
            tool_result = await anyio.to_thread.run_sync(
                lambda: route_assistant_tool(
                    tool_query,
                    messages=messages,
                    policy=active_tool_policy_turn,
                    llm_resolver=_ha_llm_resolver if cur_upstream else None,
                )
            )
            if tool_result is not None:
                context_blocks.append(f"[TOOL RESULT - {tool_result.tool}]\n{tool_result.summary}")
                t_data = getattr(tool_result, "data", None)
                if isinstance(t_data, dict) and isinstance(t_data.get("a2ui"), dict):
                    a2ui_surfaces.append(t_data["a2ui"])

        # Keep short follow-ups ("yeah go ahead", "yes please") anchored to the previous
        # user turn so COLD builder/connector tools stay promoted across confirmation turns.
        tool_match_query = user_query
        if user_query and len(user_query.strip()) < 48:
            prev_users = [
                str(m.get("content") or "")
                for m in messages
                if m.get("role") == "user" and isinstance(m.get("content"), str)
            ]
            if len(prev_users) >= 2:
                tool_match_query = f"{prev_users[-2]} {user_query}"

        has_system = any(m.get("role") == "system" for m in messages)
        needs_model_tools = use_tools and not cur_qnn and (tool_result is None)
        if active_agent is not None and use_tools and not cur_qnn:
            from nadia.tools.agent_loop import format_agent_tool_prompt

            agent_tool_hint = format_agent_tool_prompt(
                active_agent,
                effective_policy,
                user_query=tool_match_query,
                tool_already_ran=(tool_result is not None),
            )
            if agent_tool_hint:
                context_blocks.insert(0, agent_tool_hint)
        if use_default_prompt and not has_system:
            promoted_cold: list[str] = []
            if use_tools and not cur_qnn and tool_result is None:
                _, promoted_cold = DEFAULT_TOOL_MANAGER.select_prompt_specs(
                    tool_match_query, active_tool_policy_turn
                )
            needs_model_tools = (
                use_tools
                and not cur_qnn
                and should_enable_model_tool_calls(
                    tool_match_query,
                    tool_already_ran=(tool_result is not None),
                    promoted_cold_tools=promoted_cold,
                )
            )
            sys_prompt, turn_hint = build_nadia_prompt_parts(
                voice_mode=voice_mode,
                web_search_enabled=(req_ws is not False and resolved_search_mode != "off")
                or req_ws is True,
                tools_enabled=use_tools,
                model_id=cur_plan.model.id if cur_plan else None,
                enable_model_tool_calls=needs_model_tools,
                tool_policy=active_tool_policy_turn,
                user_query=tool_match_query,
                tool_already_ran=(tool_result is not None),
            )
            if core_card_text:
                sys_prompt = f"{sys_prompt}\nUser profile: {core_card_text}"
            messages = [{"role": "system", "content": sys_prompt}, *messages]
            if turn_hint:
                context_blocks.insert(0, turn_hint)

        q_low = user_query.lower()
        recall_intent = any(
            k in q_low
            for k in (
                "last conversation",
                "previous conversation",
                "earlier conversation",
                "our conversation",
                "recall",
                "archived",
                "we talked about",
                "we discussed",
                "what did we",
            )
        )
        should_optical = bool(user_query) and (
            use_optical or (recall_intent and bool(optical_index.list_pages()))
        )
        if should_optical:
            sid = str(optical_session_id).strip() if optical_session_id else None
            if sid and not optical_index.list_pages(session_id=sid):
                sid = None
            if use_optical_ocr or recall_intent:
                ocr_worker = SubprocessOcrWorker(engine="auto")
                pairs = await anyio.to_thread.run_sync(
                    lambda: optical_index.recall_with_ocr(
                        user_query, worker=ocr_worker, session_id=sid, limit=2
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
                recalled_pages = optical_index.search(user_query, session_id=sid, limit=3)
                snippet_lines = [f"- {p.summary}" for p in recalled_pages if p.summary]
            if recalled_pages and snippet_lines:
                messages = inject_before_last_user(
                    messages, "Archived snippets:\n" + "\n".join(snippet_lines)
                )

        if (use_doc_rag or doc_ids_filter) and user_query:
            from nadia.rag.store import LocalDocIndex, format_doc_context_block

            doc_hits = await anyio.to_thread.run_sync(
                lambda: LocalDocIndex().search(
                    user_query, limit=4, doc_ids=doc_ids_filter or None
                )
            )
            if doc_hits:
                context_blocks.append(format_doc_context_block(doc_hits))

        # Phase 16C: Offline N.A.D.I.A. Handbook injection (zero web search needed)
        from nadia.knowledge import (
            NadiaHandbookIndex,
            format_handbook_context,
            is_nadia_self_help_query,
        )

        if user_query and is_nadia_self_help_query(user_query):
            handbook_hits = await anyio.to_thread.run_sync(
                lambda: NadiaHandbookIndex().search(user_query, limit=3)
            )
            if handbook_hits:
                context_blocks.append(format_handbook_context(handbook_hits))

        if isinstance(req_ws, bool):
            do_search = req_ws
        elif recalled_pages or doc_hits or handbook_hits:
            # Never pollute archived recall, local doc RAG, or offline self-help with web hits.
            do_search = False
        elif isinstance(req_ws, str) and req_ws.strip().lower() in {"auto", "always", "off"}:
            mode = req_ws.strip().lower()
            # In 'auto' mode, do NOT eagerly inject web search snippets before the LLM runs;
            # keep `web_search` available as a HOT tool so the LLM invokes it to verify,
            # fact-check, or look up information it lacks. Only 'always' forces pre-turn search.
            do_search = mode == "always"
        else:
            do_search = resolved_search_mode == "always"

        if do_search and user_query:
            search_query = resolve_followup_search_query(messages, user_query)
            if req_pii_redact:
                from nadia.privacy.redactor import redact_outbound_text

                red = redact_outbound_text(search_query)
                search_query = red.text
                redacted_count += red.redacted_count
            search_hits = await anyio.to_thread.run_sync(
                lambda: search_web_live(
                    search_query,
                    max_results=4,
                    use_cache=ui_prefs_turn.web_cache_enabled,
                )
            )
            if search_hits:
                context_blocks.append(
                    format_search_context(search_query, search_hits, voice_mode=voice_mode)
                )

        if context_blocks:
            joined_ctx = "\n\n".join(context_blocks)
            has_user_msg = any(m.get("role") == "user" for m in messages)
            if has_user_msg:
                messages = inject_before_last_user(messages, joined_ctx)
            elif messages and messages[0].get("role") == "system":
                messages[0] = {
                    **messages[0],
                    "content": f"{messages[0].get('content', '')}\n\n{joined_ctx}".strip(),
                }
            else:
                messages = [{"role": "system", "content": joined_ctx}, *messages]

        from nadia.frontier.context_guard import apply_hierarchical_context_guard

        ctx_cap = cur_plan.ctx_tokens if cur_plan is not None else 4096
        messages, _guard_rep = apply_hierarchical_context_guard(
            messages,
            max_ctx_tokens=ctx_cap,
            working_turns=6,
        )
        payload["messages"] = messages

        if ui_events:
            if doc_hits:
                ui_prelude.append(
                    {"nadia_state": "searching", "detail": "Searching local documents..."}
                )
            elif recalled_pages:
                ui_prelude.append(
                    {"nadia_state": "searching", "detail": "Recalling archived optical memory..."}
                )
            elif tool_result is not None:
                ui_prelude.append(
                    {"nadia_state": "searching", "detail": f"Using tool: {tool_result.tool}"}
                )
            elif search_hits:
                ui_prelude.append(
                    {"nadia_state": "searching", "detail": "Searching the live web..."}
                )
            if (
                search_hits
                or recalled_pages
                or doc_hits
                or handbook_hits
                or a2ui_surfaces
                or tool_result is not None
                or redacted_count
            ):
                ui_prelude.append(
                    {
                        "nadia_meta": {
                            "sources": [r.model_dump() for r in search_hits],
                            "recalled_pages": [p.model_dump(mode="json") for p in recalled_pages],
                            "docs": [
                                {"doc_id": h.doc_id, "citation": h.citation, "score": h.score}
                                for h in doc_hits
                            ],
                            "handbook": [h.section for h in handbook_hits],
                            "a2ui": a2ui_surfaces,
                            "redacted_count": redacted_count,
                            "tool": tool_result.model_dump(mode="json") if tool_result else None,
                        }
                    }
                )

        # Never let small local models contradict a deterministic Home Assistant action/notice.
        if tool_result is not None and getattr(tool_result, "tool", "") in {
            "ha_control_by_name",
            "ha_execute_actions",
        }:
            direct_text = str(tool_result.summary)
            model_name = cur_plan.model.id if cur_plan else "local"
            if payload.get("stream") is True:
                import json as _json

                async def _ha_direct_stream():
                    if ui_events:
                        for ev in ui_prelude:
                            yield f"data: {_json.dumps(ev)}\n\n".encode()
                        yield b'data: {"nadia_state": "speaking"}\n\n'
                    chunk = {
                        "id": "chatcmpl-ha-direct",
                        "object": "chat.completion.chunk",
                        "model": model_name,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"role": "assistant", "content": direct_text},
                                "finish_reason": "stop",
                            }
                        ],
                    }
                    yield f"data: {_json.dumps(chunk)}\n\n".encode()
                    yield b"data: [DONE]\n\n"

                return StreamingResponse(_ha_direct_stream(), media_type="text/event-stream")
            return JSONResponse(
                {
                    "id": "chatcmpl-ha-direct",
                    "object": "chat.completion",
                    "model": model_name,
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": direct_text},
                            "finish_reason": "stop",
                        }
                    ],
                }
            )

        if cur_qnn and cur_plan is not None:
            return await handle_qnn_chat(
                plan=cur_plan,
                payload=payload,
                qnn_lock=qnn_lock,
                metrics=metrics,
                search_hits=search_hits,
                recalled_pages=recalled_pages,
                tool_result=tool_result,
                ui_events=ui_events,
                ui_prelude=ui_prelude,
            )

        payload.setdefault("cache_prompt", True)
        if (
            cur_plan is not None
            and cur_plan.model.supports_thinking_toggle
            and cur_plan.thinking_disabled
            and "think" not in payload
        ):
            payload["think"] = False
            ctk = dict(payload.get("chat_template_kwargs") or {})
            ctk.setdefault("enable_thinking", False)
            payload["chat_template_kwargs"] = ctk

        if (
            isinstance(grammar_mode, str)
            and grammar_mode.strip().lower() in {"tool_call", "json", "a2ui"}
            and cur_plan is not None
            and cur_plan.backend in {"ik_llama", "llama"}
            and "grammar" not in payload
        ):
            from nadia.frontier.grammars import build_grammar_payload

            payload["grammar"] = build_grammar_payload(grammar_mode.strip().lower())[
                "grammar"
            ]  # type: ignore[arg-type]

        assert cur_upstream is not None
        target = f"{str(cur_upstream).rstrip('/')}/v1/chat/completions"
        shared_client = getattr(app.state, "http_client", None)

        stream_use_tools = (
            use_tools and (tool_result is None) and needs_model_tools
            if (use_default_prompt and not has_system)
            else (use_tools and (tool_result is None))
        )
        if payload.get("stream") is True:
            resp_obj = await proxy_chat_stream(
                target=target,
                payload=payload,
                model_id=(
                    selected_slot.model_id
                    if selected_slot is not None
                    else (cur_plan.model.id if cur_plan else "local")
                ),
                use_tools=stream_use_tools,
                active_tool_policy=active_tool_policy_turn,
                metrics=metrics,
                ui_events=ui_events,
                ui_prelude=ui_prelude,
                tool_result=tool_result,
                http_client=shared_client,
            )
        else:
            resp_obj = await proxy_chat_sync(
                target=target,
                payload=payload,
                use_tools=stream_use_tools,
                active_tool_policy=active_tool_policy_turn,
                metrics=metrics,
                search_hits=search_hits,
                recalled_pages=recalled_pages,
                tool_result=tool_result,
                http_client=shared_client,
            )
            if verify_pass and isinstance(resp_obj, JSONResponse) and resp_obj.status_code == 200:
                import json as _json

                from nadia.frontier.reflection import run_reflection_pass

                raw_data = _json.loads(bytes(resp_obj.body).decode("utf-8"))
                choices = raw_data.get("choices") or []
                draft_txt = (
                    str((choices[0].get("message") or {}).get("content") or "") if choices else ""
                )
                if draft_txt:
                    async def _verify_call(v_msgs: list[dict[str, str]]) -> str:
                        v_pay = {
                            "model": payload.get("model", "local"),
                            "messages": v_msgs,
                            "stream": False,
                            "temperature": 0.0,
                        }
                        v_resp = await proxy_chat_sync(
                            target=target,
                            payload=v_pay,
                            use_tools=False,
                            active_tool_policy=active_tool_policy_turn,
                            metrics=metrics,
                            search_hits=[],
                            recalled_pages=[],
                            tool_result=None,
                            http_client=shared_client,
                        )
                        v_json = _json.loads(bytes(v_resp.body).decode("utf-8"))
                        v_choices = v_json.get("choices") or []
                        return (
                            str((v_choices[0].get("message") or {}).get("content") or "")
                            if v_choices
                            else ""
                        )

                    ref = await run_reflection_pass(draft_txt, user_query, _verify_call)
                    raw_data["choices"][0]["message"]["content"] = ref.final_answer
                    raw_data["nadia_verified"] = True
                    raw_data["nadia_verify_improved"] = ref.improved
                    resp_obj = JSONResponse(raw_data, status_code=200)
        if _guard_rep.triggered:
            resp_obj.headers["X-NADIA-Context-Guard"] = (
                f"triggered;evicted={_guard_rep.evicted_turns};"
                f"anchors={len(_guard_rep.anchors_extracted)};"
                f"before={_guard_rep.estimated_tokens_before};"
                f"after={_guard_rep.estimated_tokens_after}"
            )
        if selected_slot is not None:
            resp_obj.headers["X-NADIA-Slot-Model"] = selected_slot.model_id
            resp_obj.headers["X-NADIA-Slot-Role"] = selected_slot.role
        if active_agent is not None:
            resp_obj.headers["X-NADIA-Agent"] = active_agent.id
            if _agent_handoff:
                resp_obj.headers["X-NADIA-Agent-Handoff"] = "1"
        if client_caps:
            resp_obj.headers["X-NADIA-Client-Caps-Ack"] = ",".join(
                f"{k}={v}" for k, v in sorted(client_caps.items())
            )
        return resp_obj

    @app.get("/nadia/frontier/status")
    async def nadia_frontier_status() -> dict[str, Any]:
        """Return Phase 22 frontier small-model capabilities & Golden v3 summary."""
        from nadia.eval import GOLDEN_V3_CASES

        return {
            "ok": True,
            "context_guard": True,
            "prefilter": ["bm25_extract_sentences", "project_json_for_query"],
            "grammar_modes": ["tool_call", "json", "a2ui"],
            "reflection_loop": "opt-in (verify_pass / X-NADIA-Verify: 1)",
            "citation_cross_checker": True,
            "golden_v3_cases": len(GOLDEN_V3_CASES),
            "imatrix_ready": True,
        }

    @app.post("/nadia/frontier/cross-check")
    async def nadia_frontier_cross_check(request: Request) -> dict[str, Any]:
        """Cross-check a claim across provided or live/cached independent sources."""
        from nadia.frontier import cross_check_sources

        body: dict[str, Any] = await request.json()
        claim = str(body.get("claim") or "").strip()
        if not claim:
            raise HTTPException(status_code=400, detail="Provide a non-empty 'claim'.")
        raw_sources = body.get("sources")
        if isinstance(raw_sources, list) and raw_sources:
            src_list = raw_sources
        else:
            hits = await anyio.to_thread.run_sync(
                lambda: search_web_live(claim, max_results=5)
            )
            src_list = [
                {
                    "title": getattr(h, "title", ""),
                    "url": getattr(h, "url", ""),
                    "snippet": getattr(h, "snippet", ""),
                }
                for h in hits
            ]
        return cross_check_sources(claim, src_list).model_dump(mode="json")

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
        cur_plan = ctx.get("plan")
        cur_pid = ctx.get("backend_pid")
        snap = moe_tracker.sample_process(cur_pid)
        return {
            "is_moe": bool(cur_plan and cur_plan.model.requires_moe_streaming),
            "offload_mode": cur_plan.offload_mode if cur_plan else None,
            **snap.model_dump(mode="json"),
        }

    @app.get("/nadia/telemetry")
    async def nadia_telemetry() -> dict[str, Any]:
        return _build_telemetry_snapshot(full=True)

    @app.post("/v1/completions")
    async def fim_completions(request: Request) -> Any:
        """Phase 15 OpenAI-compatible FIM autocomplete bridge forwarding to llama-server."""
        cur_upstream = ctx.get("upstream_url")
        if not cur_upstream:
            raise HTTPException(status_code=503, detail="No upstream inference backend attached.")
        body: dict[str, Any] = await request.json()
        body.setdefault("cache_prompt", True)
        target = f"{str(cur_upstream).rstrip('/')}/v1/completions"
        client = getattr(app.state, "http_client", None)
        try:
            if client is not None:
                resp = await client.post(target, json=body)
            else:
                async with httpx.AsyncClient(timeout=60.0) as tmp_c:
                    resp = await tmp_c.post(target, json=body)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail=f"Upstream FIM failed: {exc}") from exc
        return JSONResponse(status_code=resp.status_code, content=resp.json())

    @app.get("/nadia/hibernate/status")
    async def nadia_hibernate_status() -> dict[str, Any]:
        return hibernate_ctrl.status()

    @app.post("/nadia/hibernate")
    async def nadia_hibernate(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = {}
        try:
            body = await request.json()
        except Exception:
            pass
        sid = str(body.get("session_id") or "hibernate-last").strip() or "hibernate-last"
        return hibernate_ctrl.hibernate(session_id=sid)

    @app.post("/nadia/wake")
    async def nadia_wake() -> dict[str, Any]:
        return hibernate_ctrl.wake()

    @app.get("/nadia/governor")
    async def nadia_governor() -> dict[str, Any]:
        from nadia_profiler import read_power_thermal

        from nadia.ops import evaluate_power_thermal_policy

        snap = read_power_thermal()
        return evaluate_power_thermal_policy(host_profile, snap)

    @app.get("/nadia/doctor")
    async def nadia_doctor_endpoint() -> dict[str, Any]:
        from nadia.ops import run_doctor

        return await anyio.to_thread.run_sync(lambda: run_doctor(nadia_home=nadia_home))

    return app
