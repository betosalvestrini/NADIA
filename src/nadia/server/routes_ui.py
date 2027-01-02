"""Companion UI, customizable mascot pack, theme, prefs & browser-voice gateway routes."""

from __future__ import annotations

import datetime as dt
import mimetypes
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import anyio
import psutil
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from nadia_profiler import AcceleratorKind, HardwareProfile, RamTier
from nadia_voice import (
    VoiceSidecarManager,
    select_voice_profile,
)

from nadia.catalog.recommender import load_catalog, recommend_models
from nadia.deploy.downloader import (
    ensure_model_downloaded,
    resolve_lora_path,
    resolve_model_path,
)
from nadia.tools.calendar_tools import list_calendar_events, load_calendar_sources
from nadia.tools.custom_tools import (
    CustomToolDef,
    build_tool_generation_prompt,
    delete_custom_tool,
    load_custom_tools,
    make_custom_tool_callable,
    save_custom_tool,
)
from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER, ToolRiskTier
from nadia.tools.lifecycle import LazyToolSpec, ToolTemperature
from nadia.tools.personal_tools import _load_state
from nadia.ui.conversations import (
    create_conversation,
    delete_conversation,
    get_conversation,
    list_conversations,
    save_conversation,
)
from nadia.ui.mascots import (
    BUILTIN_ACCESSORIES,
    BUILTIN_THEMES,
    UiPreferences,
    discover_mascot_packs,
    load_mascot_pack,
    load_ui_prefs,
    resolve_pack_asset,
    save_ui_prefs,
)

_STATIC_DIR = Path(__file__).resolve().parent.parent / "ui" / "static"
_ALLOWED_STATIC_EXTS: set[str] = {".css", ".js", ".svg", ".png", ".html", ".json"}
_MAX_AUDIO_BYTES = 10 * 1024 * 1024  # 10 MiB safety cap for mic uploads


def _resolve_tier_voice_dirs(
    mgr: VoiceSidecarManager,
    ram_tier: str,
    stt_choice: str = "auto",
    tts_choice: str = "auto",
) -> tuple[Path | None, Path | None, dict[str, Any]]:
    prof = select_voice_profile(ram_tier)
    if stt_choice.strip().lower() == "auto":
        stt_dir = mgr.resolve_stt_dir(prof["stt_id"]) or mgr.resolve_stt_dir("auto")
    else:
        stt_dir = mgr.resolve_stt_dir(stt_choice)
    if tts_choice.strip().lower() == "auto":
        tts_dir = mgr.resolve_tts_dir(prof["tts_id"]) or mgr.resolve_tts_dir("auto")
    else:
        tts_dir = mgr.resolve_tts_dir(tts_choice)
    return stt_dir, tts_dir, prof


def _weather_icon_state(condition: str) -> str:
    low = (condition or "").lower()
    if any(k in low for k in ("thunder", "storm")):
        return "storm"
    if any(k in low for k in ("snow", "sleet", "blizzard", "ice")):
        return "snow"
    if any(k in low for k in ("rain", "drizzle", "shower")):
        return "rain"
    if any(k in low for k in ("fog", "mist", "haze")):
        return "fog"
    if "overcast" in low:
        return "overcast"
    if "partly" in low:
        return "partly_cloudy"
    if any(k in low for k in ("cloud",)):
        return "cloudy"
    return "sunny"


def _register_custom_in_manager(spec: CustomToolDef) -> None:
    sig_params = ", ".join(f"{p}" for p in spec.params)
    lazy = LazyToolSpec(
        name=spec.name,
        risk_tier=ToolRiskTier.READ_ONLY,
        temperature=ToolTemperature.COLD,
        module_path="nadia.tools.custom_tools",
        attr_name="run_custom_tool",
        signature=f"{spec.name}({sig_params})",
        description=spec.description,
        keywords=spec.keywords or [spec.name.replace("_", " ")],
        idle_ttl_s=90.0,
    )
    DEFAULT_TOOL_MANAGER.register_custom_spec(lazy, make_custom_tool_callable(spec))


def _compute_optimal_context(
    host_profile: HardwareProfile,
    cur_plan: Any,
    avail_gb: float,
) -> dict[str, Any]:
    if cur_plan is not None:
        from nadia.catalog.recommender import compute_optimal_context as _model_opt_ctx

        cur_ctx = int(cur_plan.ctx_tokens)
        cur_kv = str(cur_plan.kv_quant)
        opt_ctx, opt_kv, reason = _model_opt_ctx(
            cur_plan.model,
            host_profile,
            available_ram_gb=avail_gb,
        )
        return {
            "current_ctx": cur_ctx,
            "current_kv_quant": cur_kv,
            "optimal_ctx": opt_ctx,
            "optimal_kv_quant": opt_kv,
            "needs_optimize": opt_ctx != cur_ctx or opt_kv != cur_kv,
            "reason": reason,
        }
    cur_ctx = 4096
    cur_kv = "q4_0"
    tier = host_profile.ram_tier.value
    if tier == "4gb":
        opt_ctx, opt_kv = 4096, "q4_0"
        reason = "4 GB host: keeping 4,096 tokens with q4_0 KV cache protects OS headroom."
    elif tier == "8gb":
        opt_ctx = 8192 if avail_gb >= 2.0 else 4096
        opt_kv = "q4_0"
        reason = (
            f"8 GB host ({avail_gb:.1f} GB free): {opt_ctx:,} tokens with q4_0 KV cache "
            "balances recall and RAM safety."
        )
    else:
        opt_ctx = 16384 if avail_gb >= 3.0 else 8192
        opt_kv = "q4_0"
        reason = (
            f"{tier} host ({avail_gb:.1f} GB free): {opt_ctx:,} tokens with q4_0 KV cache "
            "maximizes usable context without swap pressure."
        )
    return {
        "current_ctx": cur_ctx,
        "current_kv_quant": cur_kv,
        "optimal_ctx": opt_ctx,
        "optimal_kv_quant": opt_kv,
        "needs_optimize": opt_ctx != cur_ctx or opt_kv != cur_kv,
        "reason": reason,
    }


def register_ui_routes(
    app: FastAPI,
    *,
    host_profile: HardwareProfile,
    nadia_home: Path,
    telemetry_provider: Callable[[], dict[str, Any]] | None = None,
    model_switcher: Callable[[str], dict[str, Any]] | None = None,
    runtime_ctx: dict[str, Any] | None = None,
    optical_index: Any = None,
    tool_policy: Any = None,
) -> None:
    """Attach Companion UI, mascot packs, prefs, conversations, widgets, models & tools."""
    ram_tier = host_profile.ram_tier.value
    warm_enabled = host_profile.total_ram_gb >= 11.5
    cached_stt: dict[str, Any] = {"dir": None, "worker": None}
    cached_tts: dict[str, Any] = {"dir": None, "engine": None}
    weather_cache: dict[str, Any] = {"loc": "", "ts": 0.0, "data": None}
    calendar_cache: dict[str, Any] = {"ts": 0.0, "data": None}
    connector_widget_cache: dict[str, dict[str, Any]] = {}
    # Load persisted disabled_tools & custom tools into DEFAULT_TOOL_MANAGER once at boot.
    init_prefs = load_ui_prefs(nadia_home=nadia_home)
    DEFAULT_TOOL_MANAGER.set_disabled_tools(init_prefs.disabled_tools)
    if tool_policy is not None and init_prefs.allow_calendar_writes:
        tool_policy.allow_side_effects = True
    for ct in load_custom_tools():
        _register_custom_in_manager(ct)
    from nadia.server.routes_connectors import register_connector_routes
    from nadia.server.routes_household import register_household_routes

    register_connector_routes(app)
    register_household_routes(app)
    # Prime non-blocking CPU percent counter.
    psutil.cpu_percent(interval=None)

    @app.get("/", include_in_schema=False)
    async def ui_root_redirect() -> RedirectResponse:
        return RedirectResponse(url="/ui")

    @app.get("/ui", include_in_schema=False)
    async def ui_index() -> HTMLResponse:
        index_path = _STATIC_DIR / "index.html"
        if not index_path.is_file():
            raise HTTPException(status_code=404, detail="Companion UI assets missing.")
        return HTMLResponse(
            content=index_path.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/ui/static/{filename}", include_in_schema=False)
    async def ui_static_file(filename: str) -> FileResponse:
        if not filename or "/" in filename or "\\" in filename or ".." in filename:
            raise HTTPException(status_code=403, detail="Forbidden static asset path.")
        if Path(filename).suffix.lower() not in _ALLOWED_STATIC_EXTS:
            raise HTTPException(status_code=403, detail="Disallowed static asset extension.")
        root = _STATIC_DIR.resolve()
        candidate = (root / filename).resolve()
        if root not in candidate.parents or not candidate.is_file():
            raise HTTPException(status_code=404, detail=f"Static asset not found: {filename}")
        media_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
        return FileResponse(
            candidate,
            media_type=media_type,
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/nadia/ui/mascots")
    async def ui_mascots_list(include_specialists: bool = False) -> dict[str, Any]:
        packs = discover_mascot_packs(
            nadia_home=nadia_home, include_specialists=bool(include_specialists)
        )
        items = [
            {
                "id": p.id,
                "name": p.name,
                "author": p.author,
                "version": p.version,
                "description": p.description,
                "builtin": p.builtin,
                "sprite_mode": p.sprite_mode,
                "persona_name": p.persona_name,
                "default_theme": p.default_theme,
                "default_accessory": p.default_accessory,
            }
            for p in packs
        ]
        return {"count": len(items), "mascots": items}

    @app.get("/nadia/ui/mascots/{pack_id}")
    async def ui_mascot_detail(pack_id: str) -> dict[str, Any]:
        pack = load_mascot_pack(pack_id, nadia_home=nadia_home)
        if pack is None:
            raise HTTPException(status_code=404, detail=f"Mascot pack not found: {pack_id}")
        return pack.model_dump(mode="json")

    @app.get("/nadia/ui/mascots/{pack_id}/asset/{filename}")
    async def ui_mascot_asset(pack_id: str, filename: str) -> FileResponse:
        try:
            asset_path = resolve_pack_asset(pack_id, filename, nadia_home=nadia_home)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        media_type = mimetypes.guess_type(asset_path.name)[0] or "application/octet-stream"
        return FileResponse(asset_path, media_type=media_type)

    @app.get("/nadia/ui/themes")
    async def ui_themes() -> dict[str, Any]:
        return {
            "themes": [t.model_dump(mode="json") for t in BUILTIN_THEMES],
            "accessories": BUILTIN_ACCESSORIES,
        }

    @app.get("/nadia/ui/prefs")
    async def ui_get_prefs() -> dict[str, Any]:
        prefs = load_ui_prefs(nadia_home=nadia_home)
        eff_tier = (
            "lite"
            if (prefs.ui_tier == "lite" or (prefs.ui_tier == "auto" and ram_tier == "4gb"))
            else "full"
        )
        out = prefs.model_dump(mode="json")
        out["host_ram_tier"] = ram_tier
        out["effective_ui_tier"] = eff_tier
        return out

    @app.post("/nadia/ui/prefs")
    async def ui_save_prefs(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        current = load_ui_prefs(nadia_home=nadia_home).model_dump(mode="json")
        current.update({k: v for k, v in body.items() if k in UiPreferences.model_fields})
        prefs = UiPreferences.model_validate(current)
        saved = save_ui_prefs(prefs, nadia_home=nadia_home)
        return saved.model_dump(mode="json")

    # --- Phase 4.6+ Conversations Persistence ---
    @app.get("/nadia/ui/conversations")
    async def ui_conversations_list() -> dict[str, Any]:
        items = list_conversations()
        return {"count": len(items), "conversations": items}

    @app.post("/nadia/ui/conversations")
    async def ui_conversations_create(request: Request) -> dict[str, Any]:
        try:
            body: dict[str, Any] = await request.json()
        except Exception:
            body = {}
        return create_conversation(
            title=str(body.get("title") or ""),
            agent_id=body.get("agent_id"),
        )

    @app.get("/nadia/ui/conversations/{conv_id}")
    async def ui_conversations_get(conv_id: str) -> dict[str, Any]:
        conv = get_conversation(conv_id)
        if conv is None:
            raise HTTPException(status_code=404, detail=f"Conversation not found: {conv_id}")
        return conv

    @app.put("/nadia/ui/conversations/{conv_id}")
    async def ui_conversations_save(conv_id: str, request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        msgs = list(body.get("messages") or [])
        title = body.get("title")
        return save_conversation(
            conv_id,
            msgs,
            title=str(title) if title else None,
            agent_id=body.get("agent_id") if "agent_id" in body else None,
        )

    @app.delete("/nadia/ui/conversations/{conv_id}")
    async def ui_conversations_delete(conv_id: str) -> dict[str, Any]:
        if not delete_conversation(conv_id):
            raise HTTPException(status_code=404, detail=f"Conversation not found: {conv_id}")
        return {"status": "deleted", "id": conv_id}

    # --- Customizable Dashboard Widgets ---
    @app.get("/nadia/ui/widgets")
    async def ui_widgets(refresh_weather: bool = False) -> dict[str, Any]:
        prefs = load_ui_prefs(nadia_home=nadia_home)
        enabled = set(prefs.widgets)
        tel = telemetry_provider() if telemetry_provider is not None else {}
        vm = psutil.virtual_memory()
        cur_plan = runtime_ctx.get("plan") if runtime_ctx is not None else None
        load_1m = None
        try:
            load_1m = round(psutil.getloadavg()[0], 2)
        except (AttributeError, OSError):
            load_1m = None
        out: dict[str, Any] = {
            "enabled": list(prefs.widgets),
            "widget_sizes": dict(prefs.widget_sizes),
            "context": _compute_optimal_context(
                host_profile, cur_plan, round(vm.available / (1024**3), 2)
            ),
            "model_speed": {
                "model": tel.get("active_model") or "catalog",
                "backend": tel.get("active_backend") or "—",
                "tok_s": tel.get("last_tok_s") or 0.0,
            },
            "ram": {
                "available_gb": round(vm.available / (1024**3), 2),
                "used_gb": round(vm.used / (1024**3), 2),
                "total_gb": round(vm.total / (1024**3), 2),
                "percent": vm.percent,
                "backend_rss_gb": tel.get("backend_rss_gb"),
            },
            "cpu": {
                "percent": round(psutil.cpu_percent(interval=None), 1),
                "cores": host_profile.physical_cores,
                "load_avg_1m": load_1m,
            },
            "telemetry": {
                "swap_pressure_warning": bool(tel.get("swap_pressure_warning", False)),
                "active_model": tel.get("active_model"),
                "last_tok_s": tel.get("last_tok_s") or 0.0,
                "backend_rss_gb": tel.get("backend_rss_gb"),
                "vision_ready": bool(cur_plan and getattr(cur_plan, "mmproj_path", None)),
            },
        }
        p_state = _load_state()
        city = (prefs.widget_location or "").strip() or str(
            (p_state.get("context") or {}).get("last_location") or ""
        ).strip()
        out["location"] = {
            "city": city or "Not set",
            "time": dt.datetime.now().strftime("%H:%M"),
            "date": dt.datetime.now().strftime("%a, %b %d"),
        }
        if "weather" in enabled or refresh_weather:
            if not city:
                out["weather"] = {"configured": False}
            else:
                age = time.monotonic() - float(weather_cache["ts"])
                if refresh_weather or weather_cache["loc"].lower() != city.lower() or age > 600:
                    from nadia.tools.web_tools import get_weather

                    wx_res = await anyio.to_thread.run_sync(lambda: get_weather(city))
                    if wx_res.ok:
                        d = wx_res.data
                        cond = str(d.get("condition") or "")
                        raw_fc = list(d.get("daily_forecast") or [])
                        forecast = [
                            {
                                **item,
                                "icon_state": _weather_icon_state(str(item.get("condition") or "")),
                            }
                            for item in raw_fc
                        ]
                        weather_cache.update(
                            {
                                "loc": city,
                                "ts": time.monotonic(),
                                "data": {
                                    "configured": True,
                                    "city": d.get("location", city),
                                    "temp_c": d.get("temperature_c"),
                                    "temp_f": d.get("temperature_f"),
                                    "feels_like_c": d.get("feels_like_c"),
                                    "wind_kmh": d.get("wind_kmh"),
                                    "low_c": d.get("low_c"),
                                    "high_c": d.get("high_c"),
                                    "condition": cond,
                                    "icon_state": _weather_icon_state(cond),
                                    "rain_prob": d.get("rain_prob_today"),
                                    "umbrella_advice": d.get("umbrella_advice", ""),
                                    "forecast": forecast,
                                },
                            }
                        )
                    else:
                        weather_cache.update(
                            {
                                "loc": city,
                                "ts": time.monotonic(),
                                "data": {"configured": False, "city": city, "error": True},
                            }
                        )
                out["weather"] = weather_cache["data"] or {"configured": False}

        if "calendar_next" in enabled:
            now_cal = time.monotonic()
            if (
                calendar_cache["data"] is not None
                and (now_cal - float(calendar_cache["ts"])) < 15.0
            ):
                out["calendar_next"] = calendar_cache["data"]
            else:
                cal_sources = load_calendar_sources()
                cal_res = await anyio.to_thread.run_sync(lambda: list_calendar_events("upcoming"))
                evs = (cal_res.data.get("events") or [])[:6]
                cal_data = {
                    "sources_count": sum(1 for s in cal_sources if s.enabled),
                    "events": [
                        {
                            "title": e.get("title", ""),
                            "start_iso": e.get("start_iso", ""),
                            "calendar": e.get("calendar", "local"),
                        }
                        for e in evs
                    ],
                }
                calendar_cache.update({"ts": now_cal, "data": cal_data})
                out["calendar_next"] = cal_data

        if "tasks" in enabled:
            rems = [r for r in (p_state.get("reminders") or []) if not r.get("done")]
            todo_list = (p_state.get("checklists") or {}).get("todo") or []
            todo_items = [str(it.get("text", "")) for it in todo_list if not it.get("done")]
            pending_chk = sum(
                1
                for lst in (p_state.get("checklists") or {}).values()
                for it in lst
                if not it.get("done")
            )
            out["tasks"] = {
                "reminders": len(rems),
                "checklists_pending": pending_chk,
                "notes": len(p_state.get("notes") or []),
                "todo_items": todo_items[:6],
                "reminder_items": [str(r.get("text", "")) for r in rems[:4]],
            }

        if "tools_status" in enabled:
            rows = DEFAULT_TOOL_MANAGER.status_snapshot()
            out["tools_status"] = {
                "hot": sum(1 for r in rows if r["temperature"] == "hot"),
                "cold": sum(1 for r in rows if r["temperature"] == "cold"),
                "cold_loaded": sum(1 for r in rows if r["temperature"] == "cold" and r["loaded"]),
            }

        # Optional read-only connector metric widget cards (Phase 7)
        from nadia.connectors.runtime import _extract_dotted, execute_connector_action
        from nadia.connectors.store import load_connectors

        conn_cards: list[dict[str, Any]] = []
        now_ts = time.monotonic()
        for m in load_connectors():
            if not (m.enabled and m.protocol == "rest" and m.widget and m.widget.enabled):
                continue
            if not m.widget.action_name:
                continue
            action = next(
                (a for a in m.actions if a.name == m.widget.action_name and not a.is_write),
                None,
            )
            if action is None:
                continue
            cached = connector_widget_cache.get(m.id)
            if cached and (now_ts - float(cached.get("ts", 0.0))) < m.widget.refresh_s:
                conn_cards.append(cached["card"])
                continue
            try:
                res = await anyio.to_thread.run_sync(
                    lambda mm=m, aa=action: execute_connector_action(mm, aa)
                )
                payload = res.data.get("result") if isinstance(res.data, dict) else res.data
                is_ha_list = (
                    res.ok
                    and isinstance(payload, list)
                    and (
                        m.id == "homeassistant"
                        or (
                            bool(payload)
                            and isinstance(payload[0], dict)
                            and "entity_id" in payload[0]
                            and "state" in payload[0]
                        )
                    )
                )
                if is_ha_list:
                    from nadia.tools.homeassistant_tools import summarize_ha_entities

                    summ = summarize_ha_entities(payload)
                    card = {
                        "id": m.id,
                        "kind": "homeassistant",
                        "title": m.widget.title or m.name,
                        "value": summ["headline"],
                        "sub": summ["sub"],
                        "details": summ,
                        "ok": True,
                    }
                else:
                    val = (
                        _extract_dotted(payload, m.widget.value_path)
                        if m.widget.value_path
                        else None
                    )
                    sub = (
                        _extract_dotted(payload, m.widget.sub_path)
                        if m.widget.sub_path
                        else None
                    )
                    if val is not None:
                        val_str = str(val)
                    elif res.ok and isinstance(payload, list):
                        val_str = f"{len(payload)} items"
                    elif res.ok:
                        val_str = res.summary[:60]
                    else:
                        val_str = "—"
                    card = {
                        "id": m.id,
                        "title": m.widget.title or m.name,
                        "value": val_str,
                        "sub": (
                            str(sub) if sub is not None else (m.name if res.ok else "Unavailable")
                        ),
                        "ok": bool(res.ok),
                    }
            except Exception as exc:
                card = {
                    "id": m.id,
                    "title": m.widget.title or m.name,
                    "value": "—",
                    "sub": str(exc)[:60] or "Error",
                    "ok": False,
                }
            connector_widget_cache[m.id] = {"ts": now_ts, "card": card}
            conn_cards.append(card)
        if conn_cards:
            out["connector_widgets"] = conn_cards

        return out

    @app.post("/nadia/ui/ha/action")
    async def ui_ha_action(request: Request) -> dict[str, Any]:
        from nadia.tools.homeassistant_tools import ha_call_service

        body: dict[str, Any] = await request.json()
        entity_id = str(body.get("entity_id") or "").strip().lower()
        action = str(body.get("action") or "toggle").strip().lower()
        confirmed = bool(body.get("confirmed", False))
        if "." not in entity_id:
            raise HTTPException(status_code=400, detail="Provide a valid 'entity_id'.")
        if action not in {"turn_on", "turn_off", "toggle"}:
            raise HTTPException(
                status_code=400, detail="action must be 'turn_on', 'turn_off', or 'toggle'."
            )
        domain = entity_id.split(".", 1)[0]
        try:
            res = await anyio.to_thread.run_sync(
                lambda: ha_call_service(domain, action, entity_id, confirmed=confirmed)
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        connector_widget_cache.pop("homeassistant", None)
        return {"ok": res.ok, "summary": res.summary, "data": res.data}

    from nadia.server.routes_ui_household import register_ui_household_routes

    register_ui_household_routes(
        app,
        nadia_home=nadia_home,
        tool_policy=tool_policy,
        optical_index=optical_index,
    )

    # --- Settings: Local Models Selector ---
    @app.post("/nadia/ui/context/optimize")
    async def ui_context_optimize(request: Request) -> dict[str, Any]:
        try:
            body: dict[str, Any] = await request.json()
        except Exception:
            body = {}
        cur_plan = runtime_ctx.get("plan") if runtime_ctx is not None else None
        avail_gb = round(psutil.virtual_memory().available / (1024**3), 2)
        rec = _compute_optimal_context(host_profile, cur_plan, avail_gb)
        target_ctx = int(body.get("ctx_tokens") or rec["optimal_ctx"])
        target_kv = str(body.get("kv_quant") or rec["optimal_kv_quant"])
        model_id = cur_plan.model.id if cur_plan is not None else None
        if model_switcher is not None and model_id is not None:
            try:
                res = await anyio.to_thread.run_sync(
                    lambda: model_switcher(
                        model_id, ctx_override=target_ctx, kv_quant_override=target_kv
                    )
                )
                return {
                    "status": "optimized",
                    "ctx_tokens": target_ctx,
                    "kv_quant": target_kv,
                    "reason": rec["reason"],
                    "result": res,
                }
            except TypeError:
                pass
            except Exception as exc:
                raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {
            "status": "recommended",
            "ctx_tokens": target_ctx,
            "kv_quant": target_kv,
            "reason": rec["reason"],
            "command": (
                f"nadia serve {model_id or '<model>'} "
                f"--ctx {target_ctx} --kv-quant {target_kv}"
            ),
        }

    @app.get("/nadia/ui/models")
    async def ui_models_list() -> dict[str, Any]:
        tier_rank = {
            RamTier.TIER_4GB: 0,
            RamTier.TIER_8GB: 1,
            RamTier.TIER_12_16GB: 2,
            RamTier.TIER_16GB_PLUS: 3,
            RamTier.TIER_32GB: 4,
            RamTier.TIER_64GB_PLUS: 5,
        }
        host_rank = tier_rank.get(host_profile.ram_tier, 0)
        has_qnn_npu = any(
            acc.kind == AcceleratorKind.SNAPDRAGON_NPU
            or any(k in f"{acc.name} {acc.vendor}".lower() for k in ("qualcomm", "hexagon", "qnn"))
            for acc in host_profile.accelerators
        )

        tel = telemetry_provider() if telemetry_provider is not None else {}
        vm = psutil.virtual_memory()
        active_rss = float(tel.get("backend_rss_gb") or 0.0)
        switch_avail_gb = min(
            round(host_profile.total_ram_gb * 0.85, 2),
            round(vm.available / (1024**3) + active_rss, 2),
        )
        eval_profile = host_profile.model_copy(
            update={"available_ram_gb": max(host_profile.available_ram_gb, switch_avail_gb)}
        )

        cat = load_catalog()
        recs = recommend_models(eval_profile, catalog=cat, include_incompatible=True)
        active_id = None
        if runtime_ctx is not None and runtime_ctx.get("plan") is not None:
            active_id = runtime_ctx["plan"].model.id
        elif telemetry_provider is not None:
            active_id = tel.get("active_model")

        task_labels = {
            "chat": "General Chat",
            "coding": "Coding",
            "reasoning": "Reasoning",
            "rag": "RAG & Search",
            "summarization": "Summarization",
            "vision": "Vision",
        }

        def _model_best_for(model: Any) -> str:
            labels = [task_labels.get(str(t).lower(), str(t).title()) for t in (model.tasks or [])]
            head = f"Best for: {', '.join(labels)}" if labels else "General purpose local model"
            note = str(model.notes or "").strip()
            return f"{head} — {note}" if note else head

        items: list[dict[str, Any]] = []
        for rec in recs:
            m = rec.model
            target = resolve_model_path(m)
            downloaded = (
                (target.exists() and any(target.iterdir()))
                if m.hf_filename == "*"
                else target.is_file()
            )
            # Filter strictly by host hardware capability (not temporarily occupied free RAM).
            if tier_rank.get(m.min_tier, 2) > host_rank:
                continue
            if m.active_ram_gb > host_profile.total_ram_gb * 0.70:
                continue
            if m.requires_moe_streaming and host_profile.ram_tier == RamTier.TIER_4GB:
                continue
            if m.preferred_backend == "qnn" and not has_qnn_npu:
                continue
            if not downloaded and m.disk_gb > host_profile.free_disk_gb:
                continue
            ui_status = rec.status.value
            if ui_status == "incompatible":
                ui_status = "tight"
            items.append(
                {
                    "id": m.id,
                    "name": m.name,
                    "backend": rec.recommended_backend,
                    "arch": m.arch,
                    "total_params_b": m.total_params_b,
                    "active_params_b": m.active_params_b,
                    "max_context": m.max_context,
                    "tasks": list(m.tasks),
                    "best_for": _model_best_for(m),
                    "disk_gb": m.disk_gb,
                    "active_ram_gb": m.active_ram_gb,
                    "min_tier": m.min_tier.value,
                    "status": ui_status,
                    "downloaded": downloaded,
                    "downloadable": bool(m.hf_repo and m.hf_filename),
                    "active": m.id == active_id,
                    "can_switch": model_switcher is not None,
                    "notes": m.notes,
                }
            )
        items.sort(key=lambda x: (not x["active"], not x["downloaded"], x["active_ram_gb"]))
        from nadia.server.cloud_providers import list_cloud_providers

        for cp in list_cloud_providers():
            if cp.get("has_key") and cp.get("default_model"):
                cid = f"cloud:{cp['id']}/{cp['default_model']}"
                items.append(
                    {
                        "id": cid,
                        "name": f"{cp['id'].title()} · {cp['default_model']} (Cloud)",
                        "backend": "cloud",
                        "arch": "cloud",
                        "total_params_b": 0.0,
                        "active_params_b": 0.0,
                        "max_context": 128000,
                        "tasks": ["chat", "coding", "reasoning"],
                        "best_for": (
                            "Best for: General Chat, Coding, Reasoning — "
                            "Opt-in cloud frontier API model (routed per-request)."
                        ),
                        "disk_gb": 0.0,
                        "active_ram_gb": 0.0,
                        "min_tier": "cloud",
                        "status": "optimal",
                        "downloaded": True,
                        "cloud": True,
                        "active": cid == active_id,
                        "can_switch": True,
                        "notes": "Opt-in cloud frontier API model (routed per-request).",
                    }
                )
        return {
            "host_ram_gb": host_profile.total_ram_gb,
            "host_ram_tier": host_profile.ram_tier.value,
            "count": len(items),
            "active_model": active_id,
            "can_switch": model_switcher is not None,
            "models": items,
        }

    @app.post("/nadia/ui/models/download")
    async def ui_models_download(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        model_id = str(body.get("model_id") or "").strip()
        if not model_id:
            raise HTTPException(status_code=400, detail="Provide 'model_id'.")
        cat = load_catalog()
        model = next((m for m in cat if m.id == model_id), None)
        if model is None:
            raise HTTPException(status_code=404, detail=f"Unknown model: {model_id}")
        target = resolve_model_path(model)
        already = (
            (target.exists() and any(target.iterdir()))
            if model.hf_filename == "*"
            else (
                target.is_file()
                and (not model.lora_hf_filename or resolve_lora_path(model) is not None)
            )
        )
        if already:
            return {
                "status": "already_downloaded",
                "model_id": model.id,
                "path": str(target),
            }
        if not (model.hf_repo and model.hf_filename):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Model '{model.id}' requires manual download "
                    "(no Hugging Face repo/filename configured)."
                ),
            )
        try:
            downloaded_path = await anyio.to_thread.run_sync(ensure_model_downloaded, model)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {
            "status": "downloaded",
            "model_id": model.id,
            "path": str(downloaded_path),
        }

    @app.post("/nadia/ui/models/select")
    async def ui_models_select(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        model_id = str(body.get("model_id") or "").strip()
        if not model_id:
            raise HTTPException(status_code=400, detail="Provide 'model_id'.")
        if model_switcher is None:
            return {
                "status": "restart_required",
                "model_id": model_id,
                "command": f"nadia serve {model_id}",
            }
        try:
            res = await anyio.to_thread.run_sync(model_switcher, model_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except (ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return res

    # --- Settings: Tools Enable/Disable, Custom Add & AI Tool Generator ---
    @app.get("/nadia/ui/tools")
    async def ui_tools_list() -> dict[str, Any]:
        from nadia.connectors.store import has_connector_secret, load_connectors

        rows = DEFAULT_TOOL_MANAGER.status_snapshot(include_disabled=True)
        connectors_out = [
            c.public_summary(has_secret=has_connector_secret(c.auth, connector_id=c.id))
            for c in load_connectors()
        ]
        return {
            "count": len(rows),
            "hot_count": sum(1 for r in rows if r["temperature"] == "hot"),
            "cold_count": sum(1 for r in rows if r["temperature"] == "cold"),
            "cold_loaded_count": sum(
                1 for r in rows if r["temperature"] == "cold" and r["loaded"]
            ),
            "custom_count": sum(1 for r in rows if r.get("custom")),
            "disabled_count": sum(1 for r in rows if not r.get("enabled", True)),
            "tools": rows,
            "connectors": connectors_out,
        }

    @app.post("/nadia/ui/tools/{name}/toggle")
    async def ui_tools_toggle(name: str, request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        enabled = bool(body.get("enabled", True))
        if DEFAULT_TOOL_MANAGER.get_spec(name) is None:
            raise HTTPException(status_code=404, detail=f"Unknown tool: {name}")
        prefs = load_ui_prefs(nadia_home=nadia_home)
        disabled = set(prefs.disabled_tools)
        if enabled:
            disabled.discard(name)
        else:
            disabled.add(name)
        updated_prefs = prefs.model_copy(update={"disabled_tools": sorted(disabled)})
        save_ui_prefs(updated_prefs, nadia_home=nadia_home)
        DEFAULT_TOOL_MANAGER.set_disabled_tools(updated_prefs.disabled_tools)
        return {"status": "ok", "tool": name, "enabled": enabled}

    @app.post("/nadia/ui/tools/custom")
    async def ui_tools_custom_add(request: Request) -> dict[str, Any]:
        body: dict[str, Any] = await request.json()
        try:
            spec = CustomToolDef.model_validate(body)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        save_custom_tool(spec)
        _register_custom_in_manager(spec)
        return {"status": "saved", "tool": spec.model_dump(mode="json")}

    @app.delete("/nadia/ui/tools/custom/{name}")
    async def ui_tools_custom_delete(name: str) -> dict[str, Any]:
        if not delete_custom_tool(name):
            raise HTTPException(status_code=404, detail=f"Custom tool not found: {name}")
        DEFAULT_TOOL_MANAGER.unregister_spec(name)
        return {"status": "deleted", "name": name}

    @app.post("/nadia/ui/tools/generate")
    async def ui_tools_generate(request: Request) -> dict[str, Any]:
        import json as _json
        import re as _re

        import httpx as _httpx

        body: dict[str, Any] = await request.json()
        idea = str(body.get("idea") or "").strip()
        if not idea:
            raise HTTPException(status_code=400, detail="Provide a non-empty 'idea'.")

        upstream = runtime_ctx.get("upstream_url") if runtime_ctx else None
        if not upstream:
            raise HTTPException(
                status_code=503,
                detail="No HTTP LLM backend attached to draft a custom tool right now.",
            )
        gen_prompt = build_tool_generation_prompt(idea)
        payload = {
            "model": (
                runtime_ctx["plan"].model.id
                if runtime_ctx and runtime_ctx.get("plan")
                else "local"
            ),
            "messages": [{"role": "user", "content": gen_prompt}],
            "temperature": 0.0,
            "max_tokens": 280,
            "think": False,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        try:
            async with _httpx.AsyncClient(timeout=60.0) as client:
                r = await client.post(
                    f"{str(upstream).rstrip('/')}/v1/chat/completions", json=payload
                )
                r.raise_for_status()
                raw_txt = str(
                    ((r.json().get("choices") or [{}])[0].get("message") or {}).get("content") or ""
                )
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Tool generation failed: {exc}") from exc

        cleaned = _re.sub(r"^```(?:json)?\s*|\s*```$", "", raw_txt.strip(), flags=_re.S | _re.I)
        m_obj = _re.search(r"\{.*\}", cleaned, flags=_re.S)
        if not m_obj:
            raise HTTPException(
                status_code=502, detail=f"Model did not return JSON: {raw_txt[:160]}"
            )
        try:
            draft = CustomToolDef.model_validate(_json.loads(m_obj.group(0)))
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Invalid tool draft: {exc}") from exc
        return {"status": "draft", "tool": draft.model_dump(mode="json")}

    @app.get("/nadia/ui/onboarding/plan")
    async def ui_onboarding_plan(
        workload: str = "",
        reserve_gb: float | None = None,
    ) -> dict[str, Any]:
        """Return hardware-aware Phase 20/27 first-run wizard options & current prefs."""
        from nadia_profiler import compute_memory_budget

        from nadia.bench.setup_eval import load_setup_eval_results
        from nadia.ops.installers import build_rescue_plan
        from nadia.setup_wizard import (
            build_setup_evaluation,
            recommended_service_reserve_gb,
            suggest_agents_for_workload,
        )

        pr = load_ui_prefs(nadia_home=nadia_home)
        wl = (workload or pr.workload_profile or "llm_only").strip().lower()
        if wl not in {"llm_only", "with_services"}:
            wl = "llm_only"
        default_svc_res = recommended_service_reserve_gb(host_profile)
        if reserve_gb is not None:
            resolved_reserve = max(0.0, min(float(reserve_gb), 12.0))
        elif wl == "with_services":
            resolved_reserve = pr.reserve_ram_gb if pr.reserve_ram_gb > 0 else default_svc_res
        else:
            resolved_reserve = 0.0

        budget = compute_memory_budget(host_profile)
        eff_budget = max(1.0, round(budget.total_model_budget_gb - resolved_reserve, 2))
        saved_eval = load_setup_eval_results(nadia_home=nadia_home)
        models = build_setup_evaluation(
            host_profile,
            workload_profile=wl,
            reserve_ram_gb=resolved_reserve,
            eval_results=saved_eval,
        )
        mascots = [
            {
                "id": p.id,
                "name": p.name,
                "persona_name": p.persona_name,
                "default_theme": p.default_theme,
            }
            for p in discover_mascot_packs(nadia_home=nadia_home)
        ]
        themes = [t.model_dump(mode="json") for t in BUILTIN_THEMES]

        return {
            "ok": True,
            "rescue_plan": build_rescue_plan(
                host_profile,
                workload_profile=wl,
                reserve_ram_gb=resolved_reserve,
            ),
            "workload_defaults": {
                "workload_profile": wl,
                "reserve_ram_gb": resolved_reserve,
                "llm_only_reserve_gb": 0.0,
                "with_services_reserve_gb": default_svc_res,
                "total_ram_gb": round(host_profile.total_ram_gb, 2),
                "safe_model_budget_gb": round(budget.total_model_budget_gb, 2),
                "effective_model_budget_gb": eff_budget,
            },
            "models": models,
            "suggested_agents": suggest_agents_for_workload(wl, nadia_home=nadia_home),
            "mascots": mascots,
            "themes": themes,
            "eval_results": saved_eval,
            "prefs": {
                "onboarding_completed": pr.onboarding_completed,
                "deployment_role": pr.deployment_role,
                "workload_profile": pr.workload_profile,
                "reserve_ram_gb": pr.reserve_ram_gb,
                "run_mode": pr.run_mode,
                "selected_model": pr.selected_model,
                "learning_mode": pr.learning_mode,
                "ui_mode": pr.ui_mode,
                "ui_tier": pr.ui_tier,
                "web_cache_enabled": pr.web_cache_enabled,
                "capture_local_feedback": pr.capture_local_feedback,
                "adaptive_tool_promotion": pr.adaptive_tool_promotion,
                "allow_idle_consolidation": pr.allow_idle_consolidation,
                "mascot_id": pr.mascot_id,
                "theme_id": pr.theme_id,
                "persona_name": pr.persona_name,
            },
        }

    def _bench_state() -> dict[str, Any]:
        st = getattr(app.state, "onboarding_bench_state", None)
        if not isinstance(st, dict):
            st = {
                "status": "idle",
                "progress_pct": 0,
                "detail": "",
                "results": None,
                "error": "",
            }
            app.state.onboarding_bench_state = st
        return st

    @app.get("/nadia/ui/onboarding/benchmarks")
    async def ui_onboarding_benchmarks() -> dict[str, Any]:
        """Return live setup shootout progress or latest saved results."""
        from nadia.bench.setup_eval import load_setup_eval_results

        st = _bench_state()
        if st.get("results") is None:
            saved = load_setup_eval_results(nadia_home=nadia_home)
            if saved is not None:
                return {**st, "status": "completed", "progress_pct": 100, "results": saved}
        return dict(st)

    @app.post("/nadia/ui/onboarding/run-benchmarks")
    async def ui_onboarding_run_benchmarks(request: Request) -> dict[str, Any]:
        """Start a background Context Window & Anti-Hallucination Quality shootout."""
        import threading

        from nadia.bench.setup_eval import run_setup_shootout

        st = _bench_state()
        if st.get("status") == "running":
            return {"ok": True, "status": "running", "detail": st.get("detail", "")}

        body: dict[str, Any] = {}
        try:
            body = await request.json()
        except Exception:
            pass
        wl = str(body.get("workload_profile") or "llm_only")
        reserve = float(body.get("reserve_ram_gb") or 0.0)
        max_models = max(1, min(int(body.get("max_models") or 3), 5))
        raw_ids = body.get("model_ids")
        model_ids = (
            [str(x) for x in raw_ids if str(x).strip()]
            if isinstance(raw_ids, list)
            else None
        )

        st.update(
            {
                "status": "running",
                "progress_pct": 2,
                "detail": "Starting context & anti-hallucination shootout…",
                "results": None,
                "error": "",
            }
        )

        def _worker() -> None:
            try:
                res = run_setup_shootout(
                    host_profile,
                    workload_profile=wl,
                    reserve_ram_gb=reserve,
                    model_ids=model_ids,
                    max_models=max_models,
                    on_progress=lambda pct, msg: st.update(
                        {"progress_pct": pct, "detail": msg}
                    ),
                    nadia_home=nadia_home,
                )
                st.update(
                    {
                        "status": "completed",
                        "progress_pct": 100,
                        "detail": "Shootout complete!",
                        "results": res,
                    }
                )
            except Exception as exc:
                st.update(
                    {
                        "status": "failed",
                        "error": str(exc),
                        "detail": f"Benchmark failed: {exc}",
                    }
                )

        threading.Thread(target=_worker, name="nadia-setup-shootout", daemon=True).start()
        return {"ok": True, "status": "running"}

    @app.post("/nadia/ui/onboarding/complete")
    async def ui_onboarding_complete(request: Request) -> dict[str, Any]:
        """Persist Phase 20/27 visual first-run wizard choices & enable selected agents."""
        from nadia.agents.catalog import install_prebuilt_agent
        from nadia.ops.installers import build_rescue_plan
        from nadia.setup_wizard import apply_setup_choices

        body: dict[str, Any] = await request.json()
        cur = load_ui_prefs(nadia_home=nadia_home)

        wl = str(body.get("workload_profile") or cur.workload_profile)
        if wl not in {"llm_only", "with_services"}:
            wl = "llm_only"
        reserve = max(0.0, min(float(body.get("reserve_ram_gb", cur.reserve_ram_gb) or 0.0), 12.0))
        run_mode = str(body.get("run_mode") or cur.run_mode)
        if run_mode not in {"full_simple", "full_pro", "lite", "serve", "headless"}:
            run_mode = "full_simple"

        # Preserve explicit legacy role/ui_mode overrides if caller sent them directly
        role = str(body.get("deployment_role") or "")
        if role not in {"companion", "rescue_serve_only", "remote_client"}:
            role = "rescue_serve_only" if run_mode == "serve" else "companion"
        learn = str(body.get("learning_mode") or cur.learning_mode)
        if learn not in {"ask", "auto", "off"}:
            learn = "ask"
        ui_mode = str(body.get("ui_mode") or "")
        if ui_mode not in {"simple", "pro"}:
            ui_mode = "pro" if run_mode in {"full_pro", "headless"} else "simple"
        ui_tier = str(body.get("ui_tier") or "")
        if ui_tier not in {"auto", "lite", "full"}:
            ui_tier = "lite" if run_mode in {"lite", "serve", "headless"} else "full"

        plan = build_rescue_plan(host_profile, workload_profile=wl, reserve_ram_gb=reserve)
        sel_model = str(
            body.get("selected_model") or cur.selected_model or plan["recommended_model"]
        )
        opt_ctx = int(body.get("optimal_ctx") or 4096)
        opt_kv = str(body.get("optimal_kv") or "q8_0")
        mascot_id = str(body.get("mascot_id") or cur.mascot_id)
        theme_id = str(body.get("theme_id") or cur.theme_id)
        persona_name = str(body.get("persona_name") or cur.persona_name or "Mochi")

        enable_agents_raw = body.get("enable_agents")
        enable_agents = (
            [str(a).strip() for a in enable_agents_raw if str(a).strip()]
            if isinstance(enable_agents_raw, list)
            else []
        )
        installed_agents: list[str] = []
        for aid in enable_agents:
            try:
                res = install_prebuilt_agent(aid, include_side_agents=True, nadia_home=nadia_home)
                installed_agents.extend(a.id for a in res)
            except Exception:
                continue

        updated = cur.model_copy(
            update={
                "deployment_role": role,
                "workload_profile": wl,
                "reserve_ram_gb": reserve,
                "run_mode": run_mode,
                "selected_model": sel_model,
                "learning_mode": learn,
                "ui_mode": ui_mode,
                "ui_tier": ui_tier,
                "web_cache_enabled": bool(body.get("web_cache_enabled", cur.web_cache_enabled)),
                "capture_local_feedback": bool(
                    body.get("capture_local_feedback", cur.capture_local_feedback)
                ),
                "adaptive_tool_promotion": bool(
                    body.get("adaptive_tool_promotion", cur.adaptive_tool_promotion)
                ),
                "allow_idle_consolidation": bool(
                    body.get("allow_idle_consolidation", cur.allow_idle_consolidation)
                ),
                "mascot_id": mascot_id,
                "theme_id": theme_id,
                "persona_name": persona_name,
                "onboarding_completed": True,
            }
        )
        save_ui_prefs(updated, nadia_home=nadia_home)

        apply_setup_choices(
            selected_model=sel_model,
            optimal_ctx=opt_ctx,
            optimal_kv=opt_kv,
            enabled_skill_packs=list(body.get("enabled_skill_packs") or [
                "core", "calendar", "productivity", "files_memory", "system_web"
            ]),
            ui_tier=ui_tier,
            mascot_id=mascot_id,
            theme_id=theme_id,
            persona_name=persona_name,
            learning_mode=learn,
            capture_local_feedback=updated.capture_local_feedback,
            adaptive_tool_promotion=updated.adaptive_tool_promotion,
            allow_idle_consolidation=updated.allow_idle_consolidation,
            workload_profile=wl,
            reserve_ram_gb=reserve,
            run_mode=run_mode,
            enable_prebuilt_agents=[],
            nadia_home=nadia_home,
        )

        cmd_map = {
            "full_simple": plan["full_simple_cmd"],
            "full_pro": plan["full_pro_cmd"],
            "lite": plan["lite_cmd"],
            "serve": plan["serve_only_cmd"],
            "headless": plan["headless_cmd"],
        }
        return {
            "ok": True,
            "prefs": updated.model_dump(mode="json"),
            "rescue_plan": plan,
            "installed_agents": sorted(set(installed_agents)),
            "launch_cmd": cmd_map.get(run_mode, plan["companion_cmd"]),
        }

    from nadia.server.routes_ui_voice import register_ui_voice_routes

    register_ui_voice_routes(
        app,
        nadia_home=nadia_home,
        ram_tier=ram_tier,
        warm_enabled=warm_enabled,
        cached_stt=cached_stt,
        cached_tts=cached_tts,
    )
