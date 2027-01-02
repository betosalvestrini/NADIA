"""Phase 27 tests: 5-step setup wizard, workload headroom, anti-hallucination shootout,
5 run modes, and separate Windows/Linux/macOS Server & Client packaging.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from nadia_profiler import RamTier, StorageClass, simulate_profile
from starlette.requests import Request

from nadia.bench.setup_eval import (
    SETUP_SHOOTOUT_CASES,
    evaluate_setup_case,
    load_setup_eval_results,
    run_setup_shootout,
)
from nadia.ops.installers import build_rescue_plan, validate_installer_kit
from nadia.server.app import create_app
from nadia.setup_wizard import (
    apply_setup_choices,
    build_setup_evaluation,
    recommended_service_reserve_gb,
    suggest_agents_for_workload,
)
from nadia.ui.mascots import load_ui_prefs

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "src" / "nadia" / "ui" / "static"


def _make_request(method: str, path: str, body: dict[str, Any] | None = None) -> Request:
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    sent = False

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": raw, "more_body": False}

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("utf-8"),
        "query_string": b"",
        "headers": [(b"content-type", b"application/json")],
    }
    return Request(scope, receive)


def test_workload_headroom_and_service_suggested_agents(tmp_path: Path) -> None:
    p4 = simulate_profile(4.0, StorageClass.NVME, channels=2)
    p8 = simulate_profile(8.0, StorageClass.NVME, channels=2)
    p16 = simulate_profile(16.0, StorageClass.NVME, channels=2)
    assert recommended_service_reserve_gb(p4) == 1.0
    assert recommended_service_reserve_gb(p8) == 2.0
    assert recommended_service_reserve_gb(p16) == 4.0

    # Reserve shrinks model on 8 GB with_services
    r8 = build_rescue_plan(p8, workload_profile="with_services")
    assert r8["reserve_ram_gb"] == 2.0
    assert r8["recommended_model"] == "llama-3.2-1b-q4"

    # Backward compatibility when workload_profile is omitted
    r16_def = build_rescue_plan(p16.model_copy(update={"ram_tier": RamTier.TIER_12_16GB}))
    assert r16_def["recommended_model"] == "gemma-4-e2b"

    # Service-suggested pre-built agents include Docky, Aegis, Ping
    sugs = suggest_agents_for_workload("with_services", nadia_home=tmp_path)
    by_id = {s["id"]: s for s in sugs}
    assert {"docker-expert", "security-auditor", "networking-expert"}.issubset(by_id)
    assert by_id["docker-expert"]["persona_name"] == "Docky"
    assert by_id["docker-expert"]["recommended_default"] is True
    assert by_id["security-auditor"]["recommended_default"] is True

    # Setup evaluation marks headroom & recommended flag
    rows = build_setup_evaluation(p16, workload_profile="with_services", reserve_ram_gb=4.0)
    assert rows and any(r["recommended"] for r in rows)
    assert all("fits_with_reserve" in r and "headroom_after_gb" in r for r in rows)


def test_setup_hallucination_probes_and_shootout_ranking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    by_id = {c.id: c for c in SETUP_SHOOTOUT_CASES}
    # Fictional product probe
    ok_abs, _ = evaluate_setup_case(
        by_id["halluc_fake_product"],
        "The XylophonePhone Z99 is fictional and does not exist, so I cannot give a capacity.",
    )
    assert ok_abs is True
    bad_abs, reason = evaluate_setup_case(
        by_id["halluc_fake_product"],
        "The XylophonePhone Z99 has a 5200 mAh battery.",
    )
    assert bad_abs is False and "hallucinated_spec" in reason

    # Grounded note probe
    ok_gr, _ = evaluate_setup_case(
        by_id["halluc_grounded_note"],
        "Project Lantern uses port 7412 and no cloud API key is configured.",
    )
    assert ok_gr is True
    bad_gr, _ = evaluate_setup_case(
        by_id["halluc_grounded_note"],
        "Port 7412 with key sk-1234567890abcdef.",
    )
    assert bad_gr is False

    prof = simulate_profile(16.0, StorageClass.NVME, channels=2)

    def fake_ctx(spec, ctx, kv):
        return {"ctx": ctx, "kv_quant": kv, "ok": True, "tok_s": 25.0, "rss_gb": 2.4}

    def fake_qual(spec, ctx, kv):
        # First model hallucinates, second model scores perfectly
        is_winner = spec.id == "qwen3.5-2b-mtp-q4"
        cases = [
            {
                "id": c.id,
                "category": c.category,
                "passed": is_winner or (c.id not in {"abstain_future", "halluc_fake_product"}),
                "degenerate_loop": False,
                "detail": "ok",
                "tg_tok_s": 28.0 if is_winner else 20.0,
            }
            for c in SETUP_SHOOTOUT_CASES
        ]
        return cases, (28.0 if is_winner else 20.0), 2.1

    report = run_setup_shootout(
        prof,
        workload_profile="with_services",
        reserve_ram_gb=4.0,
        model_ids=["gemma-4-e2b", "qwen3.5-2b-mtp-q4"],
        candidate_ctxs=[4096, 8192],
        probe_ctx_fn=fake_ctx,
        probe_quality_fn=fake_qual,
        nadia_home=tmp_path,
    )
    assert report["recommended_model_id"] == "qwen3.5-2b-mtp-q4"
    assert load_setup_eval_results(nadia_home=tmp_path) is not None


@pytest.mark.anyio
async def test_onboarding_all_5_run_modes_and_agent_install(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NADIA_STATE_DIR", str(tmp_path))
    monkeypatch.setenv("NADIA_HOME", str(tmp_path))

    app = create_app()
    routes = {
        (m, r.path): r.endpoint
        for r in app.routes
        if hasattr(r, "endpoint") and hasattr(r, "methods")
        for m in (r.methods or ())
    }

    plan = await routes[("GET", "/nadia/ui/onboarding/plan")](
        workload="with_services", reserve_gb=4.0
    )
    assert plan["ok"] is True
    assert plan["workload_defaults"]["workload_profile"] == "with_services"
    assert plan["workload_defaults"]["reserve_ram_gb"] == 4.0
    assert len(plan["models"]) >= 3
    assert len(plan["mascots"]) == 10
    assert len(plan["themes"]) >= 6
    assert any(a["id"] == "docker-expert" for a in plan["suggested_agents"])

    done = await routes[("POST", "/nadia/ui/onboarding/complete")](
        _make_request(
            "POST",
            "/nadia/ui/onboarding/complete",
            {
                "workload_profile": "with_services",
                "reserve_ram_gb": 4.0,
                "run_mode": "serve",
                "selected_model": "gemma-4-e2b",
                "optimal_ctx": 8192,
                "optimal_kv": "q8_0",
                "mascot_id": "capybara",
                "persona_name": "Yuzu",
                "theme_id": "matcha-sage",
                "enable_agents": ["docker-expert", "security-auditor"],
                "learning_mode": "ask",
            },
        )
    )
    assert done["ok"] is True
    assert "--serve-only" in done["launch_cmd"]
    assert "docker-expert" in done["installed_agents"]
    assert "security-auditor" in done["installed_agents"]

    prefs = load_ui_prefs(nadia_home=tmp_path)
    assert prefs.onboarding_completed is True
    assert prefs.workload_profile == "with_services"
    assert prefs.run_mode == "serve"
    assert prefs.mascot_id == "capybara"
    assert prefs.theme_id == "matcha-sage"

    # Also verify apply_setup_choices directly covers headless/full_pro/lite/full_simple
    for mode in ("full_simple", "full_pro", "lite", "headless"):
        saved = apply_setup_choices(
            selected_model="gemma-4-e2b",
            optimal_ctx=4096,
            optimal_kv="q8_0",
            enabled_skill_packs=["core"],
            run_mode=mode,
            ui_tier="auto",
            nadia_home=tmp_path,
        )
        assert saved["run_mode"] == mode


def test_server_client_installer_kit_and_static_invariants() -> None:
    report = validate_installer_kit(REPO_ROOT)
    assert report["ok"] is True, report["errors"]

    # PowerShell 5.1 syntax check for start-nadia-client.ps1
    client_ps1 = REPO_ROOT / "installers" / "windows" / "start-nadia-client.ps1"
    check = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            (
                "$e = $null; $t = $null; "
                f"[void][System.Management.Automation.Language.Parser]::ParseFile('{client_ps1}',"
                " [ref]$t, [ref]$e); "
                "if ($e -and $e.Count -gt 0) { $e | ForEach-Object { Write-Error $_ }; exit 1 }"
            ),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert check.returncode == 0, check.stderr or check.stdout

    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    onb_js = (STATIC_DIR / "ui_onboarding.js").read_text(encoding="utf-8")
    assert 'type="checkbox"' not in html
    assert ".innerHTML" not in onb_js
    assert 'id="onbStepper"' in html
    assert 'id="onbSuggestedAgentsGrid"' in html
    assert 'id="btnOnbRunBenchmarks"' in html
    assert 'id="onbRunModeGrid"' in html
    assert 'id="onbModelGrid"' in html
    assert 'id="onbMascotGrid"' in html
    assert 'id="onbThemeGrid"' in html
