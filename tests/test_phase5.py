"""Tests for Phase 5: High-end tiers, ctx sweep, Home Assistant, LAN, recipes, budget & cloud."""

from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from nadia_profiler import (
    AcceleratorInfo,
    AcceleratorKind,
    RamTier,
    classify_ram_tier,
    compute_memory_budget,
    simulate_profile,
)

from nadia.bench.context_bench import sweep_context_window
from nadia.catalog.recommender import compute_optimal_context, find_model, recommend_models
from nadia.connectors.store import BUILTIN_BLUEPRINTS
from nadia.server.cloud_providers import (
    call_cloud_chat,
    delete_cloud_provider,
    list_cloud_providers,
    save_cloud_provider,
)
from nadia.tools.homeassistant_tools import ha_call_service, ha_get_state, ha_list_entities
from nadia.tools.household_tools import (
    add_expense,
    add_recipe_to_shopping_list,
    budget_summary,
    delete_expense,
    delete_recipe,
    import_receipt_text,
    load_expenses,
    load_recipes,
    save_structured_recipe,
    scale_recipe,
)
from nadia.tools.lan_discovery import discover_lan_services
from nadia.tools.sandbox_tools import ToolPolicy


def test_profiler_high_end_tiers_and_catalog_scaling() -> None:
    assert classify_ram_tier(15.6) == RamTier.TIER_12_16GB
    assert classify_ram_tier(24.0) == RamTier.TIER_16GB_PLUS
    assert classify_ram_tier(32.0) == RamTier.TIER_32GB
    assert classify_ram_tier(64.0) == RamTier.TIER_64GB_PLUS

    p32 = simulate_profile(
        ram_gb=32.0,
        accelerators=[
            AcceleratorInfo(
                kind=AcceleratorKind.DISCRETE_GPU,
                name="RTX 4090",
                vendor="nvidia",
                vram_gb=24.0,
                compute_api="cuda",
            )
        ],
    )
    b32 = compute_memory_budget(p32)
    assert p32.ram_tier == RamTier.TIER_32GB
    assert b32.default_ctx_tokens >= 16384
    assert b32.kv_budget_gb if hasattr(b32, "kv_budget_gb") else b32.kv_cache_gb >= 2.5

    p64 = simulate_profile(ram_gb=64.0)
    recs64 = {r.model.id for r in recommend_models(p64)}
    assert "qwen3-14b-q4" in recs64
    assert "qwen3-32b-q4" in recs64
    assert "llama-3.3-70b-q4" in recs64

    m = find_model("qwen3-30b-a3b-q4-ws")
    assert m is not None
    ctx64, _kv, _reason = compute_optimal_context(m, p64)
    assert ctx64 >= 32768


def test_context_window_sweep_stops_on_perf_drop() -> None:
    p = simulate_profile(ram_gb=16.0)
    m = find_model("gemma-4-e2b")
    assert m is not None

    def fake_probe(ctx: int, kv: str) -> dict[str, Any]:
        table = {
            4096: (45.0, 2.8),
            8192: (43.5, 3.0),
            16384: (41.0, 3.3),
            32768: (25.0, 4.1),  # > 15% drop -> must stop and recommend 16384
        }
        tok_s, rss = table[ctx]
        return {
            "ctx": ctx,
            "kv_quant": kv,
            "ok": True,
            "tok_s": tok_s,
            "ttft_ms": 200.0,
            "rss_gb": rss,
        }

    report = sweep_context_window(
        m,
        p,
        candidate_ctxs=[4096, 8192, 16384, 32768],
        max_drop_pct=15.0,
        probe_fn=fake_probe,
    )
    assert report["recommended_ctx"] == 16384
    assert "perf_drop" in report["stop_reason"]


def test_homelab_blueprints_and_lan_discovery() -> None:
    for bp in ("homeassistant", "jellyfin", "pihole", "paperless-ngx", "nextcloud"):
        assert bp in BUILTIN_BLUEPRINTS

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        found = discover_lan_services(
            hosts=["127.0.0.1"],
            services=[(port, "mock_svc", "Mock Service", "/health")],
            timeout_s=0.3,
        )
        assert len(found) == 1
        assert found[0]["service_id"] == "mock_svc"
        assert found[0]["port"] == port


def test_homeassistant_guardrails_and_scrubbing(tmp_path, monkeypatch) -> None:
    secret = "ha-super-secret-jwt-999"

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send(self, code: int, obj: Any) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.headers.get("Authorization") != f"Bearer {secret}":
                self._send(401, {"error": "unauth"})
                return
            if self.path == "/api/states":
                self._send(
                    200,
                    [
                        {
                            "entity_id": "light.living_room_light",
                            "state": "off",
                            "attributes": {"friendly_name": "Living Room light"},
                        },
                        {
                            "entity_id": "light.lamp",
                            "state": "off",
                            "attributes": {"friendly_name": "Lamp"},
                        },
                        {
                            "entity_id": "light.desk",
                            "state": "off",
                            "attributes": {"friendly_name": "Desk"},
                        },
                        {
                            "entity_id": "light.light_bars_left",
                            "state": "off",
                            "attributes": {"friendly_name": "Light bars Left"},
                        },
                        {
                            "entity_id": "light.light_bars_right",
                            "state": "off",
                            "attributes": {"friendly_name": "Light bars Right"},
                        },
                        {
                            "entity_id": "media_player.living_room_tv",
                            "state": "off",
                            "attributes": {"friendly_name": "Living Room Tv"},
                        },
                        {
                            "entity_id": "event.living_room_apollo_controller_off_button",
                            "state": "unknown",
                            "attributes": {"friendly_name": "Apollo Controller Off button"},
                        },
                        {
                            "entity_id": "update.living_room_light_firmware",
                            "state": "off",
                            "attributes": {"friendly_name": "Living Room light Firmware"},
                        },
                        {
                            "entity_id": "sensor.living_room_temperature",
                            "state": "22.4",
                            "attributes": {"friendly_name": "Living Room Temperature"},
                        },
                    ],
                )
            elif self.path == "/api/states/light.desk":
                self._send(200, {"entity_id": "light.desk", "state": "off"})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length > 0:
                self.rfile.read(length)
            if self.headers.get("Authorization") != f"Bearer {secret}":
                self._send(401, {"error": "unauth"})
                return
            self._send(200, {"ok": True, "echo": secret})

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        port = httpd.server_address[1]
        monkeypatch.setenv("HA_URL", f"http://127.0.0.1:{port}")
        monkeypatch.setenv("HA_TOKEN", secret)

        listed = ha_list_entities("light", state_dir=tmp_path)
        assert listed.ok is True
        assert any(e["entity_id"] == "light.desk" for e in listed.data["entities"])

        st = ha_get_state("light.desk", state_dir=tmp_path)
        assert st.ok is True and "off" in st.summary

        with pytest.raises(PermissionError):
            ha_call_service(
                "light",
                "turn_on",
                "light.desk",
                policy=ToolPolicy(allow_side_effects=False),
                state_dir=tmp_path,
            )

        lock_res = ha_call_service(
            "lock",
            "unlock",
            "lock.front_door",
            policy=ToolPolicy(allow_side_effects=True),
            state_dir=tmp_path,
        )
        assert lock_res.ok is False and "[CONFIRMATION REQUIRED]" in lock_res.summary

        ok_res = ha_call_service(
            "light",
            "turn_on",
            "light.desk",
            policy=ToolPolicy(allow_side_effects=True),
            state_dir=tmp_path,
        )
        assert ok_res.ok is True
        assert secret not in json.dumps(ok_res.data)

        # Natural-language control via connector draft/enabled/allow_writes flags
        from nadia.connectors.schema import ConnectorAuth, ServiceConnectorManifest
        from nadia.connectors.store import save_connector, set_connector_secret
        from nadia.tools.homeassistant_tools import ha_control_by_name

        monkeypatch.delenv("HA_URL", raising=False)
        monkeypatch.delenv("HA_TOKEN", raising=False)
        ha_conn = ServiceConnectorManifest(
            id="homeassistant",
            name="Home Assistant",
            base_url=f"http://127.0.0.1:{port}",
            allow_lan=True,
            allow_writes=True,
            enabled=False,
            auth=ConnectorAuth(
                kind="bearer_env", secret_env="HA_TOKEN", secret_key="homeassistant"
            ),
        )
        save_connector(ha_conn, state_dir=tmp_path)
        set_connector_secret("homeassistant", secret, state_dir=tmp_path)
        draft_res = ha_control_by_name("turn_on", "my desk", state_dir=tmp_path)
        assert draft_res.ok is False and "Draft" in draft_res.summary

        save_connector(ha_conn.model_copy(update={"enabled": True}), state_dir=tmp_path)
        live_res = ha_control_by_name(
            "turn_on",
            "my desk",
            policy=ToolPolicy(allow_side_effects=False),
            state_dir=tmp_path,
        )
        assert live_res.ok is True and "Turned on" in live_res.summary

        # Exact friendly-name token match picks light.lamp over light.living_room_light
        lamp_res = ha_control_by_name(
            "turn_on",
            "the lamp on my living room",
            policy=ToolPolicy(allow_side_effects=False),
            state_dir=tmp_path,
        )
        assert lamp_res.ok is True and "light.lamp" in lamp_res.summary

        # Split verb-object follow-up with pronoun resolution ("turn it off please")
        from nadia.tools.assistant_tools import route_assistant_tool

        monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
        follow_res = route_assistant_tool(
            "turn it off please",
            messages=[
                {"role": "user", "content": "Can you turn on my lamp"},
                {
                    "role": "assistant",
                    "content": "Turned on 'Lamp' (light.lamp) via Home Assistant.",
                },
                {"role": "user", "content": "turn it off please"},
            ],
            policy=ToolPolicy(allow_side_effects=False),
        )
        assert follow_res is not None and follow_res.ok is True
        assert "Turned off" in follow_res.summary and "light.lamp" in follow_res.summary

        # Multi-action command with pronoun resolution
        multi_res = route_assistant_tool(
            "ok turn it off and turn on the living room light",
            messages=[
                {"role": "user", "content": "Can you turn on my lamp"},
                {
                    "role": "assistant",
                    "content": "Turned on 'Lamp' (light.lamp) via Home Assistant.",
                },
                {
                    "role": "user",
                    "content": "ok turn it off and turn on the living room light",
                },
            ],
            policy=ToolPolicy(allow_side_effects=False),
        )
        assert multi_res is not None and multi_res.ok is True
        assert "Turned off 'Lamp' (light.lamp)" in multi_res.summary
        assert "Turned on 'Living Room light' (light.living_room_light)" in multi_res.summary

        # Ambiguous match prompts the user to clarify instead of guessing
        amb_res = ha_control_by_name(
            "turn_on",
            "the light bars",
            policy=ToolPolicy(allow_side_effects=False),
            state_dir=tmp_path,
        )
        assert amb_res.ok is False
        assert "Which one did you mean?" in amb_res.summary
        assert "light.light_bars_left" in amb_res.summary
        assert "light.light_bars_right" in amb_res.summary

        # LLM-assisted synonym match when lexical matching finds no device
        llm_calls: list[str] = []

        def _fake_resolver(target: str, pool: list[dict[str, Any]]) -> dict[str, Any]:
            llm_calls.append(target)
            return {"entity_id": "light.desk"}

        syn_res = ha_control_by_name(
            "turn_on",
            "my workspace bulb",
            policy=ToolPolicy(allow_side_effects=False),
            state_dir=tmp_path,
            llm_resolver=_fake_resolver,
        )
        assert llm_calls == ["my workspace bulb"]
        assert syn_res.ok is True and "light.desk" in syn_res.summary

        # Category-aware bulk control ignores TV, event, update, and sensor entities
        bulk_lr = route_assistant_tool(
            "turn on all the lights in living room",
            policy=ToolPolicy(allow_side_effects=False),
        )
        assert bulk_lr is not None and bulk_lr.ok is True
        assert "light.living_room_light" in bulk_lr.summary
        assert "media_player.living_room_tv" not in bulk_lr.summary
        assert "event." not in bulk_lr.summary
        assert "update." not in bulk_lr.summary

        # TV category routes directly to media_player.living_room_tv
        tv_res = route_assistant_tool(
            "turn on the tv",
            policy=ToolPolicy(allow_side_effects=False),
        )
        assert tv_res is not None and tv_res.ok is True
        assert "media_player.living_room_tv" in tv_res.summary

        # Bulk "all lights" turns off every light.* entity
        all_off = route_assistant_tool(
            "turn off all lights",
            policy=ToolPolicy(allow_side_effects=False),
        )
        assert all_off is not None and all_off.ok is True
        assert "Turned off 5 device(s)" in all_off.summary
        assert "light.lamp" in all_off.summary
        assert "media_player.living_room_tv" not in all_off.summary

        # Dashboard widget summarization groups domains cleanly without raw JSON
        from nadia.tools.homeassistant_tools import summarize_ha_entities

        summ = summarize_ha_entities(
            [
                {
                    "entity_id": "light.living_room_light",
                    "state": "on",
                    "attributes": {"friendly_name": "Living Room light"},
                },
                {
                    "entity_id": "light.lamp",
                    "state": "off",
                    "attributes": {"friendly_name": "Lamp"},
                },
                {
                    "entity_id": "media_player.living_room_tv",
                    "state": "off",
                    "attributes": {"friendly_name": "Living Room Tv"},
                },
                {
                    "entity_id": "sensor.living_room_temperature",
                    "state": "22.4",
                    "attributes": {"friendly_name": "Living Room Temperature"},
                },
            ]
        )
        assert summ["headline"] == "1 / 2 lights on"
        assert "TV/media" in summ["sub"] and "sensors" in summ["sub"]
        assert "{" not in summ["headline"]
        assert len(summ["categories"]["lights"]) == 2
        assert len(summ["categories"]["media"]) == 1
        assert len(summ["categories"]["sensors"]) == 1
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_recipes_budget_and_receipt_import(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    rec = save_structured_recipe(
        "Pasta",
        "200 g pasta\n2 cloves garlic",
        "Boil pasta\nSaute garlic",
        servings=2,
        prep_time="15m",
        state_dir=tmp_path,
    )
    assert len(load_recipes(tmp_path)) == 1
    scaled = scale_recipe(rec["id"], 4, state_dir=tmp_path)
    assert scaled is not None
    assert scaled["ingredients"][0].startswith("400 ")
    shop = add_recipe_to_shopping_list(rec["id"], servings=4, state_dir=tmp_path)
    assert shop.ok is True and len(shop.data["added"]) == 2
    assert delete_recipe(rec["id"], state_dir=tmp_path) is True

    exp = add_expense(50.0, "groceries", "Weekly shop", state_dir=tmp_path)
    add_expense(1000.0, "rent", "Apartment", recurring=True, state_dir=tmp_path)
    imp = import_receipt_text("Supermarket\nMilk 2.00\nTOTAL: 23.45 EUR", state_dir=tmp_path)
    assert imp is not None and imp["amount"] == 23.45
    assert len(load_expenses(state_dir=tmp_path)) == 3
    summ = budget_summary(state_dir=tmp_path)
    assert summ["total"] == 1073.45
    assert summ["recurring_total"] == 1000.0
    assert delete_expense(exp["id"], state_dir=tmp_path) is True


def test_cloud_providers_vault_and_adapter(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    saved = save_cloud_provider(
        "openai", default_model="gpt-4o-mini", api_key="sk-test-secret", state_dir=tmp_path
    )
    assert saved["has_key"] is True
    assert "sk-test-secret" not in json.dumps(list_cloud_providers(tmp_path))

    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {
        "id": "chatcmpl-1",
        "choices": [{"message": {"role": "assistant", "content": "hi"}}],
    }
    with patch("nadia.server.cloud_providers.httpx.Client.post", return_value=mock_resp):
        out = call_cloud_chat(
            "cloud:openai/gpt-4o-mini",
            [{"role": "user", "content": "hello"}],
            state_dir=tmp_path,
        )
        assert out["choices"][0]["message"]["content"] == "hi"

    assert delete_cloud_provider("openai", state_dir=tmp_path) is True


@pytest.mark.anyio
async def test_phase5_polish_state_io_stream_models_and_receipt(tmp_path, monkeypatch) -> None:
    from fastapi import FastAPI
    from starlette.requests import Request

    from nadia.server.cloud_providers import stream_cloud_chat
    from nadia.server.routes_household import register_household_routes
    from nadia.state_io import atomic_write_json, read_json_file, scrub_secret

    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    # Shared state_io helpers
    fp = tmp_path / "sample.json"
    atomic_write_json(fp, {"ok": True}, chmod_0600=True)
    assert read_json_file(fp, {}) == {"ok": True}
    assert scrub_secret("tok=abc123", "abc123") == "tok=***REDACTED***"

    # Cloud SSE streaming
    save_cloud_provider(
        "openai", default_model="gpt-4o-mini", api_key="sk-stream-key", state_dir=tmp_path
    )
    mock_resp = MagicMock()
    mock_resp.raise_for_status = MagicMock()
    mock_resp.json.return_value = {
        "id": "chatcmpl-s1",
        "choices": [{"message": {"role": "assistant", "content": "hello stream"}}],
    }
    with patch("nadia.server.cloud_providers.httpx.Client.post", return_value=mock_resp):
        chunks = list(
            stream_cloud_chat(
                "cloud:openai/gpt-4o-mini",
                [{"role": "user", "content": "hi"}],
                state_dir=tmp_path,
            )
        )
    joined = b"".join(chunks).decode("utf-8")
    assert "hello stream" in joined and "[DONE]" in joined

    # Budget receipt text endpoint
    app = FastAPI()
    register_household_routes(app)
    routes = {(next(iter(r.methods)), r.path): r.endpoint for r in app.routes if hasattr(r, "path")}
    raw = json.dumps({"text": "Cafe\nTOTAL: 14.50 EUR", "category": "dining"}).encode("utf-8")

    async def recv() -> dict[str, Any]:
        return {"type": "http.request", "body": raw, "more_body": False}

    req = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/nadia/ui/budget/receipt",
            "headers": [(b"content-type", b"application/json")],
            "query_string": b"",
        },
        recv,
    )
    res = await routes[("POST", "/nadia/ui/budget/receipt")](req)
    assert res["status"] == "saved"
    assert res["expense"]["amount"] == 14.5
    assert res["expense"]["category"] == "dining"
