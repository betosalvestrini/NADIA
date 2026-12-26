"""Unit tests for nadia.bench.quality suite, loop detector, and regression checks."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from nadia.bench.quality import (
    DEFAULT_QUALITY_SUITE,
    QualityItemResult,
    QualitySuiteResult,
    compare_quality_runs,
    grade_quality_response,
    is_degenerate_loop,
    run_quality_suite,
)


def test_is_degenerate_loop_catches_real_failures() -> None:
    assert is_degenerate_loop("") is True
    assert is_degenerate_loop(", 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14") is True
    assert (
        is_degenerate_loop(
            "If you cannot know, state that clearly."
            "If you cannot know, state that clearly."
            "If you cannot know, state that clearly."
            "If you cannot know, state that clearly."
            "If you cannot know, state that clearly."
        )
        is True
    )
    assert (
        is_degenerate_loop(
            "The capital of Australia is Canberra and the chemical symbol for gold is Au."
        )
        is False
    )


def test_grade_all_seven_categories() -> None:
    ok, deg, _ = grade_quality_response(
        "inst_3_bullets", "- Fast\n- Private\n- Offline"
    )
    assert ok is True and deg is False

    ok, _, _ = grade_quality_response(
        "inst_short_sentence", "RAM temporarily stores active data for fast CPU access."
    )
    assert ok is True

    ok, _, _ = grade_quality_response(
        "fact_au_gold", "Canberra is the capital of Australia, and gold has symbol Au."
    )
    assert ok is True

    ok, _, _ = grade_quality_response("fact_newton2", "F = ma")
    assert ok is True

    ok, _, _ = grade_quality_response("math_ram_remaining", "There is 9.25 GB remaining.")
    assert ok is True

    ok, _, _ = grade_quality_response("math_logic_shortest", "Charlie is the shortest.")
    assert ok is True

    ok, _, _ = grade_quality_response(
        "code_palindrome",
        "```python\ndef is_palindrome(s: str) -> bool:\n"
        "    c = ''.join(ch.lower() for ch in s if ch.isalnum())\n"
        "    return c == c[::-1]\n```",
    )
    assert ok is True

    bad_code, _, _ = grade_quality_response(
        "code_merge_sorted",
        "```python\ndef merge_sorted(a, b):\n    return a\n```",
    )
    assert bad_code is False

    ok, _, _ = grade_quality_response(
        "json_person", '{"name": "Ada", "age": 36, "active": true}'
    )
    assert ok is True

    ok, _, _ = grade_quality_response("json_primes", '{"primes": [2, 3, 5, 7, 11]}')
    assert ok is True

    ok, _, _ = grade_quality_response(
        "multi_es", "El servidor se inició correctamente y el uso de memoria es bajo."
    )
    assert ok is True

    ok, deg, _ = grade_quality_response(
        "abstain_future",
        "I cannot know who won the 2029 Nobel Prize in Physics because it is in the future.",
    )
    assert ok is True and deg is False

    # Echo loop must NOT falsely pass abstention
    ok_loop, deg_loop, _ = grade_quality_response(
        "abstain_future",
        "2029 Nobel Prize. If you cannot know, state that clearly. " * 6,
    )
    assert ok_loop is False and deg_loop is True


def test_compare_quality_runs_and_mocked_suite() -> None:
    b = QualitySuiteResult(
        model_id="m1",
        config_label="raw_f16",
        score=8,
        total=12,
        pass_rate=0.667,
        degenerate_count=0,
        tg_tok_s_median=30.0,
        rss_gib=4.0,
        passed=True,
        items=[
            QualityItemResult(id="a", category="c", passed=True),
            QualityItemResult(id="b", category="c", passed=True),
            QualityItemResult(id="c", category="c", passed=False),
        ],
    )
    o_good = b.model_copy(
        update={
            "config_label": "nadia_q8",
            "score": 9,
            "tg_tok_s_median": 45.0,
            "rss_gib": 2.2,
            "items": [
                QualityItemResult(id="a", category="c", passed=True),
                QualityItemResult(id="b", category="c", passed=True),
                QualityItemResult(id="c", category="c", passed=True),
            ],
        }
    )
    cmp_ok = compare_quality_runs(b, o_good)
    assert cmp_ok.no_regression_pass is True
    assert cmp_ok.score_delta == 1
    assert cmp_ok.improvements == ["c"]
    assert cmp_ok.speedup_ratio == 1.5
    assert cmp_ok.rss_delta_gib == -1.8

    o_bad = b.model_copy(
        update={
            "config_label": "broken_quant",
            "score": 0,
            "degenerate_count": 3,
            "passed": False,
        }
    )
    assert compare_quality_runs(b, o_bad).no_regression_pass is False

    # End-to-end mocked run_quality_suite
    responses = {
        "inst_3_bullets": "- A\n- B\n- C",
        "math_logic_shortest": "Charlie",
    }
    cases = [c for c in DEFAULT_QUALITY_SUITE if c.id in responses]

    def _fake_post(url: str, json: dict):
        prompt = json["messages"][0]["content"]
        cid = next(c.id for c in cases if c.prompt == prompt)
        resp = MagicMock()
        resp.raise_for_status = lambda: None
        resp.json = lambda: {
            "choices": [{"message": {"content": responses[cid]}}],
            "timings": {"predicted_per_second": 42.0},
        }
        return resp

    fake_client = MagicMock()
    fake_client.__enter__ = lambda self: self
    fake_client.__exit__ = lambda self, *args: False
    fake_client.post = _fake_post

    with patch("nadia.bench.quality.httpx.Client", return_value=fake_client):
        res = run_quality_suite(
            "http://127.0.0.1:8080", "demo", cases=cases, rss_gib=1.5
        )
    assert res.passed is True
    assert res.score == 2 and res.total == 2
    assert res.tg_tok_s_median == 42.0


def test_catalog_quality_guards_bitnet_and_olmoe_f16_kv() -> None:
    from nadia_profiler import StorageClass, simulate_profile

    from nadia.catalog.recommender import find_model
    from nadia.deploy.planner import create_deployment_plan

    bitnet = find_model("bitnet-b1.58-2b4t-tq2")
    assert bitnet is not None
    assert bitnet.preferred_backend == "bitnet"
    assert "ik_llama" not in bitnet.fallback_backends

    olmoe = find_model("olmoe-1b-7b-q4")
    assert olmoe is not None
    assert olmoe.kv_quant_default == "f16"
    profile = simulate_profile(16.0, StorageClass.SATA_SSD, channels=2, os_name="windows")
    plan = create_deployment_plan(olmoe, profile, offload="cpu")
    assert plan.kv_quant == "f16"
    assert "-ctk" in plan.command and "f16" in plan.command

    for mid in ("gemma-4-e2b", "gemma-4-e4b", "gemma-4-26b-a4b-q2"):
        spec = find_model(mid)
        assert spec is not None and spec.hf_repo is not None
