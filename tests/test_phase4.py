"""Unit tests for Phase 4 gateway routes (archive/render, ocr, recall OCR, voice endpoints)."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from nadia_profiler import StorageClass, simulate_profile
from starlette.requests import Request

from nadia.cli import app as cli_app
from nadia.server.app import create_app


def _make_json_request(payload: dict, path: str = "/") -> Request:
    body = json.dumps(payload).encode("utf-8")

    async def _receive() -> dict:
        return {"type": "http.request", "body": body, "more_body": False}

    scope = {
        "type": "http",
        "method": "POST",
        "path": path,
        "headers": [(b"content-type", b"application/json")],
    }
    return Request(scope, _receive)


def _get_endpoint(fastapi_app, path: str, method: str = "GET"):
    for route in fastapi_app.routes:
        if getattr(route, "path", None) == path and method in getattr(route, "methods", set()):
            return route.endpoint
    raise AssertionError(f"Route {method} {path} not found")


def test_phase4_archive_render_ocr_and_cli_routes(tmp_path: Path) -> None:
    profile = simulate_profile(16.0, StorageClass.NVME, channels=2)
    fastapi_app = create_app(profile=profile, optical_archive_dir=tmp_path / "opt")

    render_ep = _get_endpoint(fastapi_app, "/nadia/archive/render", "POST")
    ocr_ep = _get_endpoint(fastapi_app, "/nadia/ocr", "POST")
    recall_ep = _get_endpoint(fastapi_app, "/nadia/recall", "GET")

    # Ensure CLI registered vision and voice subcommands
    group_names = {g.name for g in cli_app.registered_groups}
    assert "vision" in group_names
    assert "voice" in group_names

    async def _run() -> None:
        req = _make_json_request(
            {
                "session_id": "p4-test",
                "page_id": "p4-page-1",
                "turn_range": "1-2",
                "turns": [
                    {"role": "user", "content": "The gateway auth token is AMBER-9182."},
                    {"role": "assistant", "content": "Recorded."},
                ],
                "tags": ["auth"],
                "summary": "",
            },
            path="/nadia/archive/render",
        )
        rendered = await render_ep(req)
        assert rendered["status"] == "archived"
        assert rendered["count"] == 1
        img_path = Path(rendered["pages"][0]["image_path"])
        assert img_path.is_file()

        if sys.platform == "win32":
            ocr_req = _make_json_request({"page_id": "p4-page-1"}, path="/nadia/ocr")
            ocr_res = await ocr_ep(ocr_req)
            assert ocr_res["status"] == "ok"
            assert "AMBER" in ocr_res["result"]["extracted_text"] or (
                "9182" in ocr_res["result"]["extracted_text"]
            )
            assert ocr_res["gate"]["overall_pass"] is True

            rec = await recall_ep("auth", limit=1, session_id="p4-test", run_ocr=True)
            assert rec["run_ocr"] is True
            assert rec["count"] == 1
            assert rec["pages"][0]["ocr"] is not None

    asyncio.run(_run())
