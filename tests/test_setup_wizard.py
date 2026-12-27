"""Tests for the 10 built-in animated pixel-art mascots and interactive setup wizard."""

from __future__ import annotations

import json
from pathlib import Path

from nadia_profiler import HardwareProfile, RamTier, SimdCapabilities, StorageClass
from typer.testing import CliRunner

from nadia.cli import app as cli_app
from nadia.setup_wizard import SKILL_PACKS, apply_setup_choices, build_setup_evaluation
from nadia.ui.mascots import REQUIRED_MASCOT_STATES, discover_mascot_packs, load_ui_prefs


def _sim_profile(total_gb: float = 15.6, avail_gb: float = 8.0) -> HardwareProfile:
    return HardwareProfile(
        os_name="windows",
        arch="arm64",
        cpu_model="Snapdragon X Plus",
        physical_cores=8,
        logical_cores=8,
        total_ram_gb=total_gb,
        available_ram_gb=avail_gb,
        ram_tier=RamTier.TIER_12_16GB,
        memory_channels=2,
        est_bandwidth_gbps=52.7,
        storage_class=StorageClass.NVME,
        free_disk_gb=120.0,
        simd=SimdCapabilities(neon=True, dotprod=True),
    )


def test_all_ten_builtin_mascots_valid() -> None:
    packs = discover_mascot_packs()
    by_id = {p.id: p for p in packs}
    expected_names = {
        "shiba-default": "Mochi",
        "shiba-latte": "Latte",
        "cat-tuxedo": "Kuro",
        "capybara": "Yuzu",
        "spider": "Kumo",
        "bat": "Koumori",
        "hamster": "Kinako",
        "bunny": "Usagi",
        "rat": "Remy",
        "skull": "Hone",
    }
    expected_accs = {"visor", "scarf", "glasses", "headphones", "crown", "bandana"}
    assert set(expected_names).issubset(by_id)
    for pid, pname in expected_names.items():
        p = by_id[pid]
        assert p.persona_name == pname
        assert p.sprite_mode == "pixel_grid"
        grid = p.pixel_grid
        assert grid is not None
        assert grid.width == 28 and grid.height == 28
        for st in REQUIRED_MASCOT_STATES:
            assert st in grid.frames and len(grid.frames[st]) >= 2
            assert st in grid.frame_offsets
            assert len(grid.frame_offsets[st]) == len(grid.frames[st])
            for frame in grid.frames[st]:
                assert len(frame) == 28
                for row in frame:
                    assert len(row) == 28
                    for ch in row:
                        if ch != ".":
                            assert ch in grid.palette, f"{p.id} missing palette key {ch!r}"
        if pid not in {"shiba-default", "shiba-latte"}:
            assert expected_accs.issubset(grid.accessory_overlays)
            for acc_id, overlay in grid.accessory_overlays.items():
                assert len(overlay) == 28
                for row in overlay:
                    assert len(row) == 28
                    for ch in row:
                        if ch != ".":
                            assert ch in grid.accessory_palette, (
                                f"{pid} overlay {acc_id} missing palette key {ch!r}"
                            )
    mascot_js = (
        Path(__file__).resolve().parents[1] / "src" / "nadia" / "ui" / "static" / "mascot.js"
    ).read_text(encoding="utf-8")
    assert "frame_offsets" in mascot_js
    assert "accessory_overlays" in mascot_js


def test_setup_wizard_evaluation_and_apply(tmp_path: Path) -> None:
    profile = _sim_profile()
    rows = build_setup_evaluation(profile)
    assert len(rows) >= 5
    for r in rows:
        assert r["optimal_ctx"] >= 2048
        assert r["optimal_ctx"] <= r["max_context"]
        assert r["optimal_kv"] in {"q4_0", "q8_0", "kv6", "kv8", "f16"}

    saved = apply_setup_choices(
        selected_model=rows[0]["id"],
        optimal_ctx=rows[0]["optimal_ctx"],
        optimal_kv=rows[0]["optimal_kv"],
        enabled_skill_packs=["core", "calendar"],
        ui_tier="full",
        mascot_id="capybara",
        theme_id="matcha-sage",
        persona_name="Yuzu",
        widget_location="Madrid",
        nadia_home=tmp_path,
    )
    assert saved["mascot_id"] == "capybara"
    assert saved["theme_id"] == "matcha-sage"
    assert saved["ui_tier"] == "full"
    assert saved["enabled_skill_packs"] == ["calendar", "core"]

    prefs = load_ui_prefs(nadia_home=tmp_path)
    assert prefs.mascot_id == "capybara"
    assert prefs.theme_id == "matcha-sage"
    assert prefs.widget_location == "Madrid"
    # Disabled tools from unselected packs should be persisted
    for t in SKILL_PACKS["productivity"]["tools"]:
        if t in prefs.disabled_tools:
            break
    else:
        raise AssertionError("Expected at least one productivity tool in disabled_tools")

    setup_json = json.loads((tmp_path / "setup_profile.json").read_text(encoding="utf-8"))
    assert setup_json["selected_model"] == rows[0]["id"]


def test_nadia_setup_dry_run_shows_optimal_context() -> None:
    runner = CliRunner()
    res = runner.invoke(cli_app, ["setup", "--dry-run"])
    assert res.exit_code == 0, res.output
    assert "Optimal Context:" in res.output
