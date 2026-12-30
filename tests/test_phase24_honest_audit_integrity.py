"""Integrity checks for Phase 24 (`v1.8.0`) Independent Honest Evaluation & Audit artifacts."""

from __future__ import annotations

import json
import math
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIT_JSON = (
    REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_v180_honest_audit.json"
)
REPORT_MD = REPO_ROOT / "docs" / "HONEST_EVALUATION_REPORT.md"


def _walk_finite(obj: object, path: str = "$") -> None:
    if isinstance(obj, float):
        assert math.isfinite(obj), f"Non-finite float at {path}: {obj}"
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _walk_finite(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _walk_finite(v, f"{path}[{i}]")


def test_honest_audit_json_complete_and_finite() -> None:
    assert AUDIT_JSON.is_file(), f"Missing audit JSON: {AUDIT_JSON}"
    data = json.loads(AUDIT_JSON.read_text(encoding="utf-8"))
    _walk_finite(data)

    for key in (
        "a1_flag_ablation",
        "a2_prefix_cache",
        "a3_tool_gating",
        "a4_context_guard_adversarial",
        "a5_idle_overhead",
        "a6_kv_and_optical",
        "a7_capability_boundaries",
    ):
        assert key in data, f"Missing audit section: {key}"

    # Verify honest real FastAPI RSS (> 30 MB, not the 5.32 MB launcher stub!)
    so_rss = data["a5_idle_overhead"]["modes"]["serve_only"]["gw_rss_mb_before_catalog"]
    ui_rss = data["a5_idle_overhead"]["modes"]["full_ui_dormant"]["gw_rss_mb_before_catalog"]
    assert so_rss > 30.0 and ui_rss > 30.0

    # Verify adversarial non-constraint recall recorded honestly
    adv = data["a4_context_guard_adversarial"]["recalls"]
    assert adv["peanuts"] is True
    assert adv["port_54321"] is True
    assert adv["src_secret_py"] is True
    assert "adversarial_cobalt_blue_bicycle" in adv

    # Verify false-positive regression on llama-3.2-1b-q4 bat_and_ball ($0.25) stays caught
    ll1b = data["a7_capability_boundaries"]["live_stress_prompts"]["llama-3.2-1b-q4"]
    bat = next(c for c in ll1b["cases"] if c["id"] == "bat_and_ball")
    assert bat["ok"] is False


def test_honest_evaluation_report_sections_and_links() -> None:
    assert REPORT_MD.is_file(), f"Missing report: {REPORT_MD}"
    text = REPORT_MD.read_text(encoding="utf-8")
    for needle in (
        "PROVEN (Reproduced)",
        "PROVEN WITH TRADE-OFF",
        "PROVEN WITH CLEAR BOUNDARIES",
        "PARTIAL / HARDWARE-SCOPED",
        "PENDING PHYSICAL HW",
        "53.6×",
        "cobalt blue",
        "Honest Overall Project Assessment",
        "v1.9.0",
        "snapdragon_x_plus_v180_honest_audit.json",
        "snapdragon_x_plus_v190_experiment_proof.json",
        "v170_all_models.md",
    ):
        assert needle in text, f"Report missing expected honest disclosure: {needle}"


def test_open_source_launch_files_and_v190_proof() -> None:
    for rel in (
        "CONTRIBUTING.md",
        "SECURITY.md",
        "CODE_OF_CONDUCT.md",
        "docs/README.md",
        ".github/ISSUE_TEMPLATE/bug_report.md",
        ".github/ISSUE_TEMPLATE/feature_request.md",
        ".github/PULL_REQUEST_TEMPLATE.md",
    ):
        assert (REPO_ROOT / rel).is_file(), f"Missing community/docs file: {rel}"

    wf_dir = REPO_ROOT / ".github" / "workflows"
    assert not wf_dir.exists() or not list(wf_dir.glob("*.yml")), "No GitHub Actions workflows!"

    proof_path = (
        REPO_ROOT
        / "docs"
        / "benchmarks"
        / "results"
        / "snapdragon_x_plus_v190_experiment_proof.json"
    )
    assert proof_path.is_file()
    proof = json.loads(proof_path.read_text(encoding="utf-8"))
    _walk_finite(proof)
    assert proof["exp1_bm25_evicted_recall"]["recalls"]["adversarial_cobalt_blue_bicycle"] is True
    assert proof["exp1_bm25_evicted_recall"]["score"] == "4/4"
