"""Tests for Phase 4.5 Interactive Companion UI, custom mascot packs, SSE sync & browser voice."""

from __future__ import annotations

import io
import json
import wave
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from nadia.cli import app as cli_app
from nadia.server.app import create_app
from nadia.tools.guardrails import ToolPolicy
from nadia.ui.mascots import (
    REQUIRED_MASCOT_STATES,
    discover_mascot_packs,
    evaluate_companion_ui_gate,
    scaffold_custom_mascot_pack,
    validate_mascot_pack_file,
)


def _make_silence_wav_bytes() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 16000)
    return buf.getvalue()


def test_builtin_mascot_packs_valid() -> None:
    packs = discover_mascot_packs()
    ids = [p.id for p in packs]
    assert "shiba-default" in ids
    assert "shiba-latte" in ids
    assert "pixel-cat" not in ids
    mochi = next(p for p in packs if p.id == "shiba-default")
    assert mochi.builtin is True
    assert mochi.persona_name == "Mochi"
    assert mochi.default_theme == "pumpkin-spice-mochi"
    assert mochi.sprite_mode == "pixel_grid"
    assert mochi.pixel_grid is not None
    assert mochi.pixel_grid.width == 28 and mochi.pixel_grid.height == 28
    assert set(REQUIRED_MASCOT_STATES).issubset(set(mochi.pixel_grid.frames.keys()))
    latte = next(p for p in packs if p.id == "shiba-latte")
    assert latte.persona_name == "Latte"
    assert latte.default_theme == "vanilla-latte"


def test_custom_packs_hot_load_and_asset_sandbox(tmp_path: Path) -> None:
    nadia_home = tmp_path / ".nadia"
    m_grid = scaffold_custom_mascot_pack(
        "blue-fox", "Blue Fox", mode="pixel_grid", nadia_home=nadia_home
    )
    m_sheet = scaffold_custom_mascot_pack(
        "tiny-bot", "Tiny Bot", mode="sprite_sheet", nadia_home=nadia_home
    )
    assert validate_mascot_pack_file(m_grid).id == "blue-fox"
    assert validate_mascot_pack_file(m_sheet).sprite_mode == "sprite_sheet"

    # Drop an invalid manifest to confirm discovery ignores it cleanly instead of crashing.
    bad_dir = nadia_home / "mascots" / "broken-pack"
    bad_dir.mkdir(parents=True)
    (bad_dir / "mascot.json").write_text('{"id": "BAD ID"}', encoding="utf-8")

    # Drop a secret file outside pack dir to verify asset traversal blocking.
    (nadia_home / "secret.txt").write_text("TOP SECRET", encoding="utf-8")

    app = create_app(upstream_url="http://127.0.0.1:18081")
    # Re-create with isolated nadia_home via env patch so routes_ui reads tmp_path/.nadia
    with patch.dict("os.environ", {"NADIA_HOME": str(nadia_home)}):
        app = create_app(upstream_url="http://127.0.0.1:18081")
        client = TestClient(app)

        listed = client.get("/nadia/ui/mascots").json()
        ids = {m["id"] for m in listed["mascots"]}
        assert {"shiba-default", "shiba-latte", "blue-fox", "tiny-bot"}.issubset(ids)
        assert "broken-pack" not in ids

        detail = client.get("/nadia/ui/mascots/blue-fox")
        assert detail.status_code == 200
        assert "pack_dir" not in detail.json()

        img_resp = client.get("/nadia/ui/mascots/tiny-bot/asset/sprites.png")
        assert img_resp.status_code == 200
        assert img_resp.headers["content-type"].startswith("image/png")

        # Traversal & disallowed extension must be rejected (403)
        assert client.get("/nadia/ui/mascots/tiny-bot/asset/..%2Fsecret.txt").status_code in {
            403,
            404,
        }
        assert client.get("/nadia/ui/mascots/tiny-bot/asset/mascot.json").status_code == 403


def test_ui_static_themes_and_prefs_persistence(tmp_path: Path) -> None:
    nadia_home = tmp_path / ".nadia"
    with patch.dict("os.environ", {"NADIA_HOME": str(nadia_home)}):
        app = create_app(upstream_url="http://127.0.0.1:18081")
        client = TestClient(app)

        assert client.get("/", follow_redirects=False).status_code in {302, 307}
        ui_html = client.get("/ui")
        assert ui_html.status_code == 200
        assert "mascotCanvas" in ui_html.text

        for fname in ("style.css", "mascot.js", "voice.js", "app.js"):
            r = client.get(f"/ui/static/{fname}")
            assert r.status_code == 200, f"missing {fname}"

        assert client.get("/ui/static/..%2F__init__.py").status_code in {403, 404}
        themes = client.get("/nadia/ui/themes").json()
        theme_ids = {t["id"] for t in themes["themes"]}
        acc_ids = {a["id"] for a in themes["accessories"]}
        assert {"pumpkin-spice-mochi", "vanilla-latte"}.issubset(theme_ids)
        assert "visor" in acc_ids
        assert len(themes["themes"]) >= 6
        assert len(themes["accessories"]) >= 7

        saved = client.post(
            "/nadia/ui/prefs",
            json={
                "mascot_id": "shiba-latte",
                "theme_id": "vanilla-latte",
                "accessory": "visor",
                "persona_name": "Latte",
                "auto_speak": True,
                "sleep_after_s": 120,
            },
        )
        assert saved.status_code == 200
        loaded = client.get("/nadia/ui/prefs").json()
        assert loaded["mascot_id"] == "shiba-latte"
        assert loaded["theme_id"] == "vanilla-latte"
        assert loaded["accessory"] == "visor"
        assert loaded["persona_name"] == "Latte"
        assert loaded["auto_speak"] is True


def test_ui_events_sse_opt_in_and_default_clean(tmp_path: Path) -> None:
    audit = tmp_path / "audit.jsonl"
    pol = ToolPolicy(allowed_roots=[tmp_path], audit_log_path=audit)
    app = create_app(
        upstream_url="http://127.0.0.1:18081",
        assistant_tools_enabled=True,
        default_system_prompt=True,
        tool_policy=pol,
    )
    client = TestClient(app)

    def _sse(chunks: list[dict]) -> list[str]:
        out: list[str] = []
        for ch in chunks:
            out.append(f"data: {json.dumps(ch)}")
            out.append("")
        out.append("data: [DONE]")
        out.append("")
        return out

    class _FakeResp:
        def __init__(self, lines: list[str]) -> None:
            self._lines = lines

        async def __aenter__(self) -> _FakeResp:
            return self

        async def __aexit__(self, *args) -> None:
            return None

        async def aiter_lines(self):
            for ln in self._lines:
                yield ln

    def _make_client(lines: list[str]) -> MagicMock:
        mc = MagicMock()
        mc.stream = lambda *a, **kw: _FakeResp(lines)
        mc.__aenter__ = AsyncMock(return_value=mc)
        mc.__aexit__ = AsyncMock(return_value=None)
        return mc

    sse_lines = _sse([{"choices": [{"delta": {"content": "42 is the answer."}}]}])

    # Default OpenAI streaming client receives zero nadia_state lines.
    with patch("nadia.server.chat_proxy.httpx.AsyncClient", return_value=_make_client(sse_lines)):
        r_plain = client.post(
            "/v1/chat/completions",
            json={
                "model": "local",
                "messages": [{"role": "user", "content": "Say 42."}],
                "stream": True,
            },
        )
    assert r_plain.status_code == 200
    assert "nadia_state" not in r_plain.text
    assert "42 is the answer." in r_plain.text

    # Opt-in nadia_ui_events=True emits searching (tool) + nadia_meta + speaking state events.
    with patch("nadia.server.chat_proxy.httpx.AsyncClient", return_value=_make_client(sse_lines)):
        r_ui = client.post(
            "/v1/chat/completions",
            json={
                "model": "local",
                "messages": [{"role": "user", "content": "calculate 6 * 7"}],
                "stream": True,
                "nadia_ui_events": True,
            },
        )
    assert r_ui.status_code == 200
    assert '"nadia_state": "searching"' in r_ui.text
    assert '"nadia_meta"' in r_ui.text
    assert '"nadia_state": "speaking"' in r_ui.text
    assert "42 is the answer." in r_ui.text


def test_browser_voice_endpoints(tmp_path: Path) -> None:
    app = create_app(upstream_url="http://127.0.0.1:18081")
    client = TestClient(app)

    wav_bytes = _make_silence_wav_bytes()
    fake_mgr = MagicMock()
    fake_mgr.resolve_stt_dir.return_value = tmp_path / "moonshine-tiny"
    fake_mgr.resolve_tts_dir.return_value = tmp_path / "piper-lessac"
    fake_mgr.resolve_vad_path.return_value = tmp_path / "silero_vad.onnx"

    fake_vad = MagicMock()
    fake_vad.detect_speech_wav.return_value = {"has_speech": False, "speech_prob": 0.01}

    with (
        patch("nadia.server.routes_ui_voice.VoiceSidecarManager", return_value=fake_mgr),
        patch("nadia.server.routes_ui_voice.SileroVadGatekeeper", return_value=fake_vad),
        patch("nadia.server.routes_ui_voice.infer_stt_engine", return_value="moonshine"),
    ):
        r_sil = client.post(
            "/nadia/voice/transcribe-bytes",
            content=wav_bytes,
            headers={"Content-Type": "audio/wav"},
        )
    assert r_sil.status_code == 200
    assert r_sil.json()["speech_detected"] is False

    # Now test /nadia/voice/speak returning audio/wav bytes.
    fake_tts = MagicMock()
    fake_tts.engine = "kokoro-onnx"

    def _fake_synth(text: str, out_wav: Path, **_kwargs):
        out_wav.write_bytes(wav_bytes)
        return out_wav, 42.5, 1.0, 0.043

    fake_tts.synthesize_with_metrics.side_effect = _fake_synth
    with (
        patch("nadia.server.routes_ui_voice.VoiceSidecarManager", return_value=fake_mgr),
        patch("nadia.server.routes_ui_voice.SherpaOnnxTts", return_value=fake_tts),
    ):
        r_sp = client.post("/nadia/voice/speak", json={"text": "Woof! Hello from Shiba."})
    assert r_sp.status_code == 200
    assert r_sp.headers["content-type"] == "audio/wav"
    assert r_sp.headers["x-nadia-tts-engine"] == "kokoro-onnx"
    assert r_sp.content.startswith(b"RIFF")


def test_companion_ui_gate_evaluator() -> None:
    ok = evaluate_companion_ui_gate(
        ui_overhead_mb=18.4,
        states_verified=list(REQUIRED_MASCOT_STATES),
        custom_pack_loaded=True,
    )
    assert ok.overall_pass is True

    too_big = evaluate_companion_ui_gate(
        ui_overhead_mb=95.0,
        states_verified=list(REQUIRED_MASCOT_STATES),
        custom_pack_loaded=True,
    )
    assert too_big.overall_pass is False
    assert too_big.passed_memory_cap is False


def test_cli_ui_mascot_commands(tmp_path: Path) -> None:
    runner = CliRunner()
    with patch.dict("os.environ", {"NADIA_HOME": str(tmp_path / ".nadia")}):
        r_list = runner.invoke(cli_app, ["ui", "mascot", "list"])
        assert r_list.exit_code == 0
        assert "shiba-default" in r_list.output

        r_init = runner.invoke(
            cli_app, ["ui", "mascot", "init", "coffee-corgi", "--name", "Coffee Corgi"]
        )
        assert r_init.exit_code == 0
        manifest = tmp_path / ".nadia" / "mascots" / "coffee-corgi" / "mascot.json"
        assert manifest.is_file()

        r_val = runner.invoke(cli_app, ["ui", "mascot", "validate", str(manifest)])
        assert r_val.exit_code == 0
        assert "VALID" in r_val.output


def test_ui_modern_controls_conversations_widgets_and_calendars(tmp_path: Path) -> None:
    nadia_home = tmp_path / ".nadia"
    state_dir = tmp_path / "state"
    with patch.dict(
        "os.environ", {"NADIA_HOME": str(nadia_home), "NADIA_STATE_DIR": str(state_dir)}
    ):
        app = create_app(upstream_url="http://127.0.0.1:18081")
        client = TestClient(app)

        # Zero legacy checkboxes in index.html — all modern highlighted pill toggles.
        html = client.get("/ui").text
        assert 'type="checkbox"' not in html
        assert "pill-toggle" in html
        assert "widgetDock" in html
        assert "chatsDrawer" in html

        # Persist custom widgets & city
        p_resp = client.post(
            "/nadia/ui/prefs",
            json={
                "widgets": ["model_speed", "cpu", "calendar_next", "tasks", "tools_status"],
                "widget_location": "Madrid",
            },
        )
        assert p_resp.status_code == 200
        loaded_p = client.get("/nadia/ui/prefs").json()
        assert "cpu" in loaded_p["widgets"]
        assert loaded_p["widget_location"] == "Madrid"

        # Widgets payload
        w = client.get("/nadia/ui/widgets").json()
        assert "cpu" in w and "cores" in w["cpu"]
        assert "calendar_next" in w
        assert "tasks" in w
        assert "tools_status" in w and w["tools_status"]["hot"] == 4

        # Conversations CRUD + auto-title
        created = client.post("/nadia/ui/conversations", json={}).json()
        cid = created["id"]
        saved = client.put(
            f"/nadia/ui/conversations/{cid}",
            json={
                "messages": [
                    {"role": "user", "content": "Help me plan a weekend trip to Toledo"},
                    {"role": "assistant", "content": "Sure! Let's plan it."},
                ]
            },
        ).json()
        assert "Toledo" in saved["title"]
        assert len(client.get("/nadia/ui/conversations").json()["conversations"]) == 1
        assert client.get(f"/nadia/ui/conversations/{cid}").json()["messages"][0]["role"] == "user"
        assert client.delete(f"/nadia/ui/conversations/{cid}").status_code == 200
        assert client.get("/nadia/ui/conversations").json()["count"] == 0

        # Calendar connector UI endpoints
        c_add = client.post(
            "/nadia/ui/calendars",
            json={"name": "family-ics", "provider": "ics", "url": "https://example.com/fam.ics"},
        )
        assert c_add.status_code == 200
        srcs = client.get("/nadia/ui/calendars").json()["sources"]
        assert any(s["name"] == "family-ics" for s in srcs)
        assert client.delete("/nadia/ui/calendars/family-ics").status_code == 200
        assert client.delete("/nadia/ui/calendars/local").status_code == 404


def test_ui_weather_pixel_models_tools_toggle_and_custom_tools(tmp_path: Path) -> None:
    from nadia.tools.guardrails import DEFAULT_TOOL_MANAGER, execute_guarded_tool
    from nadia.tools.personal_tools import ToolExecutionResult

    nadia_home = tmp_path / ".nadia"
    state_dir = tmp_path / "state"
    with patch.dict(
        "os.environ", {"NADIA_HOME": str(nadia_home), "NADIA_STATE_DIR": str(state_dir)}
    ):
        app = create_app(upstream_url="http://127.0.0.1:18081")
        client = TestClient(app)

        # Weather widget must map temperature_c, rain_prob_today & icon_state accurately
        client.post(
            "/nadia/ui/prefs",
            json={"widgets": ["weather", "tools_status"], "widget_location": "Madrid"},
        )
        fake_wx = ToolExecutionResult(
            tool="get_weather",
            summary="Overcast, 12.4°C",
            data={
                "location": "Madrid, Spain",
                "condition": "Overcast",
                "temperature_c": 12.4,
                "temperature_f": 54.3,
                "low_c": 6.0,
                "high_c": 15.0,
                "rain_prob_today": 25,
            },
        )
        with patch("nadia.tools.web_tools.get_weather", return_value=fake_wx):
            w = client.get("/nadia/ui/widgets?refresh_weather=true").json()
        assert w["weather"]["temp_c"] == 12.4
        assert w["weather"]["rain_prob"] == 25
        assert w["weather"]["icon_state"] == "overcast"

        # Models selector endpoint
        m_resp = client.get("/nadia/ui/models").json()
        assert m_resp["count"] > 0
        sel = client.post("/nadia/ui/models/select", json={"model_id": "gemma-4-e2b"}).json()
        assert sel["status"] in {"switched", "restart_required"}

        # Tool toggle disable -> execute_guarded_tool refuses with [DISABLED]
        # and disabled tool stays visible in /nadia/ui/tools so users can re-enable it.
        t_off = client.post("/nadia/ui/tools/split_bill/toggle", json={"enabled": False})
        assert t_off.status_code == 200
        ui_tools_after_off = client.get("/nadia/ui/tools").json()
        split_row = next(t for t in ui_tools_after_off["tools"] if t["name"] == "split_bill")
        assert split_row["enabled"] is False
        assert ui_tools_after_off["disabled_count"] >= 1
        blocked = execute_guarded_tool("split_bill", {"total": 100, "people": 2})
        assert blocked.ok is False and "[DISABLED]" in blocked.summary
        client.post("/nadia/ui/tools/split_bill/toggle", json={"enabled": True})
        assert DEFAULT_TOOL_MANAGER.is_enabled("split_bill") is True

        # Search bars, Settings -> Widgets tab, zero checkboxes, and fixed preset grid widgets
        html = client.get("/ui").text
        assert 'type="checkbox"' not in html
        assert "inpToolsModalSearch" in html
        assert "inpSettingsToolsSearch" in html
        assert "inpWidgetsSearch" in html
        assert "tabWidgets" in html
        assert "settingsWidgetsList" in html
        assert "modal-resize-handle" in html
        css = client.get("/ui/static/style.css").text
        js = client.get("/ui/static/app.js").text
        assert "widget-resize-handle" not in css
        assert "attachResizeHandle" not in js
        assert ".widget-card.size-1x1" in css
        assert ".widget-card.size-2x1" in css
        assert ".widget-card.size-2x2" in css

        # widget_sizes persists via /nadia/ui/prefs and appears in /nadia/ui/widgets
        sz_save = client.post(
            "/nadia/ui/prefs",
            json={"widget_sizes": {"cpu": {"span": 2, "height": 110}}},
        )
        assert sz_save.status_code == 200
        w_sz = client.get("/nadia/ui/widgets").json()
        assert w_sz["widget_sizes"]["cpu"] == {"span": 2, "height": 110}

        # Custom formula tool add -> execute safely -> delete
        add_ct = client.post(
            "/nadia/ui/tools/custom",
            json={
                "name": "bmi_calc",
                "description": "Compute BMI",
                "kind": "formula",
                "params": ["weight_kg", "height_m"],
                "expression": "weight_kg / (height_m ** 2)",
                "template": "BMI is {result}",
            },
        )
        assert add_ct.status_code == 200
        run_ct = execute_guarded_tool("bmi_calc", {"weight_kg": 70, "height_m": 1.75})
        assert run_ct.ok is True and "22.8571" in run_ct.summary
        assert client.delete("/nadia/ui/tools/custom/bmi_calc").status_code == 200


def test_odysseus_inspired_workspace_views_and_theme(tmp_path: Path) -> None:
    import datetime as dt

    nadia_home = tmp_path / ".nadia"
    state_dir = tmp_path / "state"
    arch_dir = tmp_path / "archive"
    with patch.dict(
        "os.environ", {"NADIA_HOME": str(nadia_home), "NADIA_STATE_DIR": str(state_dir)}
    ):
        app = create_app(upstream_url="http://127.0.0.1:18081", optical_archive_dir=arch_dir)
        client = TestClient(app)

        # New Voyage Slate theme present
        themes = client.get("/nadia/ui/themes").json()["themes"]
        assert any(t["id"] == "voyage-slate" for t in themes)

        # New Odysseus-inspired workspace markers, Google Calendar UI & zero checkboxes
        html = client.get("/ui").text
        assert 'type="checkbox"' not in html
        assert "btnMergeCalEvents" not in html
        assert "btnToggleRightDock" not in html
        assert 'id="btnClear"' not in html
        for marker in (
            "leftRail",
            "companionDock",
            "chatHero",
            "viewCalendar",
            "viewTasks",
            "viewTools",
            "viewModels",
            "viewMemory",
            "btnQuickModel",
            "heroMascotCanvas",
            "miniMascotCanvas",
            "floatingMascot",
            "floatMascotCanvas",
            "widgetExpandDrawer",
            "itemEditModal",
            "itemEditHeader",
            "itemModalResizeHandle",
            "btnAllowCalWrites",
            "btnGcalAuthUrl",
            "inpEditItemText",
            "btnSaveItemEdit",
            "btnCtxPill",
            "ctxPopover",
            "inpVoiceSilence",
            "data-tip=",
            "segUiTier",
            "calViewModeBar",
            "btnCalToggleCreate",
            "calCreatePanel",
            "floatingChatPop",
            "floatChatLog",
            "floatChatInput",
            "btnFloatMic",
            "btnFloatSend",
            'width="200" height="200"',
        ):
            assert marker in html, f"missing marker {marker}"

        # Voice silence timeout & context optimizer API
        client.post("/nadia/ui/prefs", json={"voice_silence_s": 7, "auto_compact_pct": 80})
        pf = client.get("/nadia/ui/prefs").json()
        assert pf["voice_silence_s"] == 7 and pf["auto_compact_pct"] == 80
        w_ctx = client.get("/nadia/ui/widgets").json()["context"]
        assert "current_ctx" in w_ctx and "optimal_ctx" in w_ctx
        opt_r = client.post("/nadia/ui/context/optimize", json={}).json()
        assert opt_r["status"] in {"optimized", "recommended"}

        # Calendar write permission toggle & OAuth URL helper
        p_on = client.post("/nadia/ui/calendars/permission", json={"allow_writes": True})
        assert p_on.status_code == 200 and p_on.json()["allow_calendar_writes"] is True
        assert client.get("/nadia/ui/prefs").json()["allow_calendar_writes"] is True
        ou = client.post(
            "/nadia/ui/calendars/google/oauth-url", json={"client_id": "test-cid"}
        ).json()
        assert "accounts.google.com" in ou["auth_url"]
        client.post("/nadia/ui/calendars/permission", json={"allow_writes": False})

        css_src = client.get("/ui/static/style.css").text
        assert "::-webkit-scrollbar" in css_src
        voice_src = client.get("/ui/static/voice.js").text
        assert "silenceTimeoutMs" in voice_src
        js_src = client.get("/ui/static/app.js").text
        assert "makeDraggableWindow" in js_src

        # Tiered UI metadata exposed via /nadia/ui/prefs
        pr_info = client.get("/nadia/ui/prefs").json()
        assert pr_info["effective_ui_tier"] in {"lite", "full"}
        assert "host_ram_tier" in pr_info
        client.post("/nadia/ui/prefs", json={"ui_tier": "lite"})
        assert client.get("/nadia/ui/prefs").json()["effective_ui_tier"] == "lite"
        client.post("/nadia/ui/prefs", json={"ui_tier": "auto"})

        js_src = client.get("/ui/static/app.js").text
        assert r"\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)" in js_src
        assert "nadia_float_mascot_pos" in js_src
        assert "openItemDetailDrawer" in js_src

        # Layout prefs + always_show_mascot persist
        lp = client.post(
            "/nadia/ui/prefs",
            json={
                "right_dock_open": False,
                "left_rail_collapsed": True,
                "always_show_mascot": False,
            },
        )
        assert lp.status_code == 200
        got_p = client.get("/nadia/ui/prefs").json()
        assert got_p["right_dock_open"] is False
        assert got_p["left_rail_collapsed"] is True
        assert got_p["always_show_mascot"] is False

        # Tools carry UI grouping categories
        tools_rows = client.get("/nadia/ui/tools").json()["tools"]
        cats = {t.get("category") for t in tools_rows}
        assert {"Core & Web", "Calendar & Schedule", "Productivity & Tasks"}.issubset(cats)

        # Weather widget returns 5-day forecast with pixel-art icon_state
        from nadia.tools.personal_tools import ToolExecutionResult

        client.post(
            "/nadia/ui/prefs",
            json={"widgets": ["weather"], "widget_location": "Madrid"},
        )
        fake_wx = ToolExecutionResult(
            tool="get_weather",
            summary="Partly cloudy, 14°C",
            data={
                "location": "Madrid, Spain",
                "condition": "Partly cloudy",
                "temperature_c": 14.0,
                "feels_like_c": 13.0,
                "wind_kmh": 8.0,
                "low_c": 6.0,
                "high_c": 16.0,
                "rain_prob_today": 10,
                "umbrella_advice": "No, you do not need an umbrella today.",
                "daily_forecast": [
                    {
                        "date": "2026-12-27",
                        "day": "Sun",
                        "condition": "Partly cloudy",
                        "low_c": 6.0,
                        "high_c": 16.0,
                        "rain_prob": 10,
                    },
                    {
                        "date": "2026-12-28",
                        "day": "Mon",
                        "condition": "Slight rain",
                        "low_c": 5.0,
                        "high_c": 12.0,
                        "rain_prob": 70,
                    },
                ],
            },
        )
        with patch("nadia.tools.web_tools.get_weather", return_value=fake_wx):
            w_fc = client.get("/nadia/ui/widgets?refresh_weather=true").json()["weather"]
        assert len(w_fc["forecast"]) == 2
        assert w_fc["forecast"][1]["icon_state"] == "rain"

        # Interactive Tasks & Notes endpoints
        r_t = client.post("/nadia/ui/tasks", json={"kind": "todo", "text": "Buy dog food"})
        r_r = client.post("/nadia/ui/tasks", json={"kind": "reminder", "text": "Call sister"})
        r_n = client.post("/nadia/ui/tasks", json={"kind": "note", "text": "Gate code 1234"})
        assert r_t.status_code == 200 and r_r.status_code == 200 and r_n.status_code == 200
        tasks_data = client.get("/nadia/ui/tasks").json()
        assert len(tasks_data["todos"]) == 1
        assert len(tasks_data["reminders"]) == 1
        assert len(tasks_data["notes"]) == 1
        tid = tasks_data["todos"][0]["id"]
        toggled = client.post("/nadia/ui/tasks/toggle", json={"kind": "todo", "id": tid}).json()
        assert toggled["done"] is True
        nid = tasks_data["notes"][0]["id"]
        edited = client.put(
            f"/nadia/ui/tasks/note/{nid}",
            json={"text": "Gate code 5678 (updated)"},
        )
        assert edited.status_code == 200
        assert edited.json()["item"]["text"] == "Gate code 5678 (updated)"
        assert client.delete(f"/nadia/ui/tasks/todo/{tid}").status_code == 200
        assert client.delete(f"/nadia/ui/tasks/note/{nid}").status_code == 200

        # Interactive Calendar CRUD + Merge endpoint
        tmr = (dt.date.today() + dt.timedelta(days=1)).isoformat()
        ev1 = client.post(
            "/nadia/ui/calendar/events",
            json={"title": "Meet sister", "start": f"{tmr} 12:00", "duration_minutes": 60},
        ).json()
        ev2 = client.post(
            "/nadia/ui/calendar/events",
            json={
                "title": "Lunch with sister at her house",
                "start": f"{tmr} 12:00",
                "duration_minutes": 60,
            },
        ).json()
        assert ev1["ok"] and ev2["ok"]
        listed = client.get("/nadia/ui/calendar/events?range_desc=tomorrow").json()
        assert len(listed["events"]) == 2
        merged = client.post("/nadia/ui/calendar/merge").json()
        assert merged["ok"] is True
        after_merge = client.get("/nadia/ui/calendar/events?range_desc=tomorrow").json()
        assert len(after_merge["events"]) == 1
        eid = after_merge["events"][0]["id"]
        assert client.delete(f"/nadia/ui/calendar/events/{eid}").status_code == 200

        # Memory endpoint
        mem = client.get("/nadia/ui/memory").json()
        assert "count" in mem and "pages" in mem


def test_smart_dense_widget_grid_and_skills(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    app = create_app(upstream_url="http://127.0.0.1:18081")
    client = TestClient(app)
    prefs = client.get("/nadia/ui/prefs").json()
    assert prefs["auto_sort_widgets"] is True
    saved = client.post("/nadia/ui/prefs", json={"auto_sort_widgets": False}).json()
    assert saved["auto_sort_widgets"] is False
    assert client.get("/nadia/ui/prefs").json()["auto_sort_widgets"] is False

    html = client.get("/ui").text
    assert 'id="btnAutoSortWidgets"' in html

    css = client.get("/ui/static/style.css").text
    assert "grid-auto-flow: dense;" in css
    assert ".widget-card.size-1x1" in css
    assert ".widget-card.size-2x1" in css
    assert ".widget-card.size-2x2" in css
    assert ".widget-card.resizable" not in css
    assert ".widget-card.drag-over" in css

    js = client.get("/ui/static/app.js").text
    for wide_id in ("weather", "calendar_next", "tasks", "tools_status"):
        assert f'id: "{wide_id}"' in js
        line = next(ln for ln in js.splitlines() if f'id: "{wide_id}"' in ln)
        assert "minSpan: 2" in line
    for fixed_id in (
        "ram",
        "cpu",
        "model_speed",
        "location",
        "tools_status",
        "weather",
        "calendar_next",
        "tasks",
    ):
        line = next(ln for ln in js.splitlines() if f'id: "{fixed_id}"' in ln)
        assert "resizable: false" in line

    skill_path = (
        Path(__file__).resolve().parents[1]
        / ".agents"
        / "skills"
        / "nadia-custom-tools-and-widgets"
        / "SKILL.md"
    )
    assert skill_path.is_file() and skill_path.stat().st_size > 200


def test_ui_models_filters_by_host_hardware_not_low_live_ram(tmp_path: Path, monkeypatch) -> None:
    from nadia_profiler import (
        AcceleratorInfo,
        AcceleratorKind,
        RamTier,
        StorageClass,
        probe_hardware,
    )

    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))

    base = probe_hardware()
    qnn_16gb = base.model_copy(
        update={
            "total_ram_gb": 15.6,
            "available_ram_gb": 2.5,  # temporarily low while a model + browser are open
            "ram_tier": RamTier.TIER_12_16GB,
            "free_disk_gb": 25.0,
            "storage_class": StorageClass.NVME,
            "accelerators": [
                AcceleratorInfo(
                    name="Qualcomm Hexagon NPU",
                    vendor="Qualcomm",
                    kind=AcceleratorKind.SNAPDRAGON_NPU,
                )
            ],
        }
    )
    from fastapi import FastAPI

    from nadia.server.routes_ui import register_ui_routes

    app_16 = FastAPI()
    register_ui_routes(app_16, host_profile=qnn_16gb, nadia_home=tmp_path)
    data_16 = TestClient(app_16).get("/nadia/ui/models").json()
    ids_16 = {m["id"] for m in data_16["models"]}
    assert data_16["host_ram_tier"] == "16gb"
    assert "gemma-4-e4b" in ids_16
    assert "olmoe-1b-7b-q4" in ids_16
    assert "qwen3-8b-q4" in ids_16
    assert "qwen3-30b-a3b-q2" in ids_16
    assert "qwen2.5-1.5b-qnn" in ids_16
    sample_m = next(m for m in data_16["models"] if m["id"] == "qwen3-8b-q4")
    for field in ("total_params_b", "active_params_b", "max_context", "tasks", "best_for"):
        assert field in sample_m
    assert "Best for:" in sample_m["best_for"]

    ui_html = TestClient(app_16).get("/ui").text
    for el_id in ("inpModelsSearch", "modelsSortBar", "modelsTaskBar", "inpViewModelsSearch"):
        assert el_id in ui_html

    cpu_4gb = base.model_copy(
        update={
            "total_ram_gb": 4.0,
            "available_ram_gb": 2.2,
            "ram_tier": RamTier.TIER_4GB,
            "free_disk_gb": 25.0,
            "storage_class": StorageClass.NVME,
            "accelerators": [],
        }
    )
    app_4 = FastAPI()
    register_ui_routes(app_4, host_profile=cpu_4gb, nadia_home=tmp_path)
    data_4 = TestClient(app_4).get("/nadia/ui/models").json()
    ids_4 = {m["id"] for m in data_4["models"]}
    assert data_4["host_ram_tier"] == "4gb"
    assert "gemma-4-e4b" not in ids_4
    assert "qwen3-8b-q4" not in ids_4
    assert "qwen3-30b-a3b-q2" not in ids_4
    assert "qwen2.5-1.5b-qnn" not in ids_4
