"""Tests for lightweight male/female multi-voice API endpoints and Companion UI controls."""

from __future__ import annotations

from pathlib import Path

import anyio
import httpx
from nadia_profiler import StorageClass, simulate_profile

from nadia.server.app import create_app


def test_multivoice_endpoints_and_ui_controls(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))

    async def _run() -> None:
        profile = simulate_profile(16.0, storage=StorageClass.NVME)
        app = create_app(profile=profile, kv_store_dir=tmp_path / "kv")
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            r_voices = await client.get("/nadia/voice/voices")
            assert r_voices.status_code == 200
            data = r_voices.json()
            assert data["ram_tier"] == "16gb"
            assert data["current"]["voice_gender"] == "female"
            genders = {v["gender"] for v in data["voices"]}
            assert genders == {"female", "male"}
            assert all(v["extra_ram_mb"] == 0 for v in data["voices"])

            # Invalid / non-TTS sidecar must be rejected cleanly.
            r_bad = await client.post("/nadia/voice/install", json={"sidecar": "moonshine-tiny"})
            assert r_bad.status_code == 400
            r_unknown = await client.post("/nadia/voice/install", json={"sidecar": "nope-tts"})
            assert r_unknown.status_code == 400

            # Persist male voice preference and verify round-trip.
            r_save = await client.post(
                "/nadia/ui/prefs",
                json={
                    "voice_id": "am_michael",
                    "voice_gender": "male",
                    "voice_speed": 1.1,
                },
            )
            assert r_save.status_code == 200
            r_get = await client.get("/nadia/voice/voices")
            assert r_get.status_code == 200
            cur = r_get.json()["current"]
            assert cur["voice_id"] == "am_michael"
            assert cur["voice_gender"] == "male"
            assert cur["voice_speed"] == 1.1

            # Verify Customize UI markup includes lightweight multi-voice controls.
            r_ui = await client.get("/ui")
            assert r_ui.status_code == 200
            html = r_ui.text
            for marker in (
                'id="btnVoiceFemale"',
                'id="btnVoiceMale"',
                'id="selVoice"',
                'id="rngVoiceSpeed"',
                'id="btnTestVoice"',
                'id="btnInstallVoice"',
            ):
                assert marker in html

    anyio.run(_run)
