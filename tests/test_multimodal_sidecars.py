"""Tests for multimodal sidecars (Layer 5 OCR, Layer 6 Voice), OpticalMemoryIndex, and Gates 5-6."""

from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from nadia.bench.runner import evaluate_optical_recall_gate, evaluate_voice_loop_gate
from nadia.catalog.schema import CompatibilityStatus
from nadia.catalog.sidecars import (
    SidecarKind,
    load_sidecars,
    recommend_full_stack,
    recommend_sidecars,
)
from nadia.cli import app
from nadia.extensions.optical_recall import OPTICAL_RECALL_TOOL_SCHEMA, OpticalMemoryIndex
from nadia.hardware.models import StorageClass
from nadia.hardware.probe import simulate_profile
from nadia.server.app import create_app

runner = CliRunner()


def _run_coro(coro):
    try:
        coro.send(None)
    except StopIteration as stop:
        return stop.value
    raise AssertionError("Unexpected pending await inside in-process route test")


def test_load_all_17_curated_sidecars() -> None:
    items = load_sidecars()
    assert len(items) == 17
    kinds = {sc.kind for sc in items}
    assert {
        SidecarKind.OCR,
        SidecarKind.VAD,
        SidecarKind.STT,
        SidecarKind.TTS,
        SidecarKind.VOICE_SUITE,
    }.issubset(kinds)


def test_4gb_sidecar_tiers_and_zero_residency() -> None:
    p4 = simulate_profile(ram_gb=4, storage=StorageClass.SATA_SSD, channels=1)
    recs = recommend_sidecars(p4)
    ids = {r.sidecar.id for r in recs}

    for expected in (
        "indra-ocr",
        "myna-ocr",
        "silero-vad",
        "tstt",
        "whisper-cpp-tiny",
        "chotu-tts",
        "piper-tts",
    ):
        assert expected in ids

    assert "vibevoice-asr" not in ids
    assert "pocket-tts" not in ids

    by_id = {r.sidecar.id: r for r in recs}
    assert by_id["indra-ocr"].execution_policy == "spawn_and_release"
    assert by_id["tstt"].execution_policy == "unload_between_turns"
    assert by_id["silero-vad"].execution_policy == "always_on"


def test_8gb_and_16gb_sidecar_unlocks() -> None:
    p8 = simulate_profile(ram_gb=8, storage=StorageClass.NVME, channels=2)
    ids8 = {r.sidecar.id for r in recommend_sidecars(p8)}
    for expected in ("franken-ocr", "moonshine", "faster-whisper", "paradee"):
        assert expected in ids8
    assert "vibevoice-asr" not in ids8

    p16 = simulate_profile(ram_gb=16, storage=StorageClass.NVME, channels=2)
    recs16 = recommend_sidecars(p16)
    ids16 = {r.sidecar.id for r in recs16}
    for expected in ("rapidocr", "speech-cpp", "pocket-tts", "vibevoice-asr"):
        assert expected in ids16

    # PaddleOCR exceeds the 200 MB OCR transient gate target and should emit a warning.
    paddle = next(r for r in recs16 if r.sidecar.id == "paddleocr")
    assert paddle.status == CompatibilityStatus.COMPATIBLE
    assert any("200 MB" in w for w in paddle.warnings)


def test_recommend_full_stack_across_tiers() -> None:
    for ram in (4, 8, 16):
        profile = simulate_profile(ram_gb=ram, storage=StorageClass.NVME, channels=2)
        stack = recommend_full_stack(profile)
        assert stack.llm is not None
        assert stack.ocr is not None
        assert stack.vad is not None
        assert stack.stt is not None
        assert stack.tts is not None
        assert stack.fits_steady_state_budget is True
        assert stack.steady_state_ram_gb <= stack.budget_gb


def test_optical_memory_index_and_tool_schema(tmp_path: Path) -> None:
    assert OPTICAL_RECALL_TOOL_SCHEMA["function"]["name"] == "recall_archived_context"

    index = OpticalMemoryIndex(archive_dir=tmp_path / "archive")
    index.archive_page(
        page_id="sess1-p1",
        session_id="sess1",
        turn_range="1-20",
        image_path=tmp_path / "sess1-p1.png",
        tags=["docker", "swappiness"],
        summary="Tuned Linux vm.swappiness=10 for 4 GB laptop.",
    )
    index.archive_page(
        page_id="sess2-p1",
        session_id="sess2",
        turn_range="1-12",
        image_path=tmp_path / "sess2-p1.png",
        tags=["voice", "chotu"],
        summary="Configured Chotu-TTS streaming output.",
    )

    assert len(index.list_pages()) == 2
    hits = index.search("swappiness")
    assert [h.page_id for h in hits] == ["sess1-p1"]
    assert index.search("chotu", session_id="sess1") == []


def test_gates_5_and_6_scoring() -> None:
    ocr_ok = evaluate_optical_recall_gate("indra-ocr", transient_ram_mb=120.0, leaked_ram_mb=0.5)
    assert ocr_ok.overall_pass is True
    ocr_fail = evaluate_optical_recall_gate("heavy-ocr", transient_ram_mb=320.0, leaked_ram_mb=40.0)
    assert ocr_fail.overall_pass is False
    assert ocr_fail.passed_transient_cap is False
    assert ocr_fail.passed_reclamation is False

    voice_ok = evaluate_voice_loop_gate(
        stt_id="tstt",
        tts_id="chotu-tts",
        first_audio_ms=420.0,
        stt_rtf=0.35,
        tts_rtf=0.02,
        peak_total_ram_gb=1.8,
        budget_gb=2.5,
    )
    assert voice_ok.overall_pass is True

    voice_fail = evaluate_voice_loop_gate(
        stt_id="slow-stt",
        tts_id="slow-tts",
        first_audio_ms=1650.0,
        stt_rtf=1.2,
        tts_rtf=0.4,
        peak_total_ram_gb=3.2,
        budget_gb=2.5,
    )
    assert voice_fail.overall_pass is False
    assert voice_fail.passed_latency is False
    assert voice_fail.passed_realtime is False
    assert voice_fail.passed_memory_budget is False


def test_cli_sidecars_and_gateway_routes() -> None:
    r_list = runner.invoke(
        app,
        ["sidecars", "list", "--simulate-ram", "4", "--kind", "ocr", "--json"],
    )
    assert r_list.exit_code == 0, r_list.output
    data = json.loads(r_list.output)
    assert {item["sidecar"]["id"] for item in data["sidecars"]} == {"indra-ocr", "myna-ocr"}

    r_stack4 = runner.invoke(app, ["sidecars", "stack", "--simulate-ram", "4"])
    assert r_stack4.exit_code == 0, r_stack4.output
    assert "indra-ocr" in r_stack4.output
    assert "silero-vad" in r_stack4.output

    r_stack16 = runner.invoke(app, ["sidecars", "stack", "--simulate-ram", "16"])
    assert r_stack16.exit_code == 0, r_stack16.output

    profile = simulate_profile(ram_gb=8, storage=StorageClass.NVME, channels=2)
    gw_app = create_app(profile=profile)
    routes = {r.path: r.endpoint for r in gw_app.routes if hasattr(r, "endpoint")}
    sidecar_resp = _run_coro(routes["/nadia/sidecars"](kind="tts"))
    assert sidecar_resp["count"] >= 2
    stack_resp = _run_coro(routes["/nadia/stack"]())
    assert stack_resp["ocr"] is not None
    assert stack_resp["tts"] is not None
