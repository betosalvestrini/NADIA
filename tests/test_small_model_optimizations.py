"""Tests for small-model optimizations: compact prompt, catalog cache, tight-RAM planner."""

from __future__ import annotations

import time

from nadia_profiler import StorageClass, simulate_profile

from nadia.catalog.recommender import clear_catalog_cache, find_model, load_catalog
from nadia.deploy.planner import create_deployment_plan
from nadia.tools.assistant_prompt import build_nadia_system_prompt


def test_compact_prompt_reduces_size_while_keeping_grounding() -> None:
    full = build_nadia_system_prompt(voice_mode=False, user_query="What can you do?")
    compact = build_nadia_system_prompt(
        voice_mode=False, user_query="What is the weather in Madrid?"
    )
    assert len(compact) < len(full) * 0.65
    assert "[TOOL RESULT]" in compact
    assert "[WEB SEARCH FACTS]" in compact
    assert "deleting items" in compact.lower()
    assert "save_recipe" not in compact

    recipe_p = build_nadia_system_prompt(voice_mode=False, user_query="Save a pancake recipe")
    assert "save_recipe" in recipe_p

    voice_p = build_nadia_system_prompt(voice_mode=True, user_query="Weather in Madrid")
    assert "homophones" in voice_p.lower()


def test_catalog_cache_speed_and_planner_small_model_flags() -> None:
    clear_catalog_cache()
    t0 = time.perf_counter()
    c1 = load_catalog()
    cold_ms = (time.perf_counter() - t0) * 1000.0
    t1 = time.perf_counter()
    c2 = load_catalog()
    warm_ms = (time.perf_counter() - t1) * 1000.0
    assert len(c1) == len(c2) >= 40
    assert warm_ms < max(cold_ms, 5.0)

    spec = find_model("llama-3.2-1b-q4")
    assert spec is not None
    plan_4 = create_deployment_plan(
        model=spec, profile=simulate_profile(4.0, StorageClass.NVME), mode="serve"
    )
    assert "--cache-reuse" in plan_4.command
    assert "--no-warmup" in plan_4.command
    assert "-b" in plan_4.command
    assert plan_4.command[plan_4.command.index("-b") + 1] == "512"


def test_adaptive_no_repack_threshold_2x() -> None:
    # gemma-4-e2b is ~2.89 GB disk: 2.0x = ~5.78 GB free RAM threshold
    spec = find_model("gemma-4-e2b")
    assert spec is not None
    tight_prof = simulate_profile(8.0, StorageClass.NVME).model_copy(
        update={"available_ram_gb": spec.disk_gb * 1.6}
    )
    roomy_prof = simulate_profile(16.0, StorageClass.NVME).model_copy(
        update={"available_ram_gb": spec.disk_gb * 2.2}
    )
    plan_tight = create_deployment_plan(model=spec, profile=tight_prof, mode="serve", repack="auto")
    plan_roomy = create_deployment_plan(model=spec, profile=roomy_prof, mode="serve", repack="auto")
    assert "--no-repack" in plan_tight.command
    assert "--no-repack" not in plan_roomy.command
