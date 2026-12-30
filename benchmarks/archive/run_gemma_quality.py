"""Quality & A/B benchmark suite for OLMoE f16-KV fix and all 3 Gemma 4 models.

Downloads (if not already present under ~/.nadia/models/):
  - gemma-4-e2b        (unsloth/gemma-4-E2B-it-GGUF, 2.89 GiB)
  - gemma-4-e4b        (unsloth/gemma-4-E4B-it-GGUF, 4.64 GiB)
  - gemma-4-26b-a4b-q2 (unsloth/gemma-4-26B-A4B-it-GGUF, 9.82 GiB)

Output:
  docs/benchmarks/results/snapdragon_x_plus_gemma_quality.json
"""

from __future__ import annotations

import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psutil

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks.run_phase3 import (  # noqa: E402
    CPU_BIN,
    HOME,
    MODEL_OLMOE,
    bytes_to_gib,
    ensure_download,
    get_git_commit,
    get_power_scheme,
    kill_proc_tree,
    proc_rss_bytes,
    wait_http,
)

from nadia.bench.quality import (  # noqa: E402
    QualitySuiteResult,
    compare_quality_runs,
    run_quality_suite,
)

OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_gemma_quality.json"
MODELS_DIR = HOME / "models"

GEMMA_E2B_REPO = "unsloth/gemma-4-E2B-it-GGUF"
GEMMA_E2B_FILE = "gemma-4-E2B-it-Q4_K_M.gguf"
GEMMA_E2B_DIR = MODELS_DIR / "gemma-4-e2b"

GEMMA_E4B_REPO = "unsloth/gemma-4-E4B-it-GGUF"
GEMMA_E4B_FILE = "gemma-4-E4B-it-Q4_K_M.gguf"
GEMMA_E4B_DIR = MODELS_DIR / "gemma-4-e4b"

GEMMA_26B_REPO = "unsloth/gemma-4-26B-A4B-it-GGUF"
GEMMA_26B_FILE = "gemma-4-26B-A4B-it-UD-Q2_K_XL.gguf"
GEMMA_26B_DIR = MODELS_DIR / "gemma-4-26b-a4b-q2"


def _run_llama_quality(
    model_id: str,
    config_label: str,
    model_path: Path,
    args: list[str],
    port: int,
    timeout_s: float = 180.0,
) -> tuple[QualitySuiteResult | None, str]:
    url = f"http://127.0.0.1:{port}"
    cmd = [str(CPU_BIN), "-m", str(model_path), "--host", "127.0.0.1", "--port", str(port), *args]
    print(f"[run] {model_id} :: {config_label} ...", flush=True)
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        if not wait_http(f"{url}/health", timeout_s=timeout_s):
            err_tail = ""
            if proc.stderr:
                try:
                    err_tail = proc.stderr.read().decode("utf-8", errors="replace")[-600:]
                except Exception:
                    pass
            print(f"[WARN] START_FAIL for {model_id} :: {config_label}: {err_tail}", flush=True)
            return None, err_tail
        res = run_quality_suite(
            base_url=url,
            model_id=model_id,
            max_tokens=256,
            config_label=config_label,
            rss_gib=bytes_to_gib(proc_rss_bytes(proc.pid)),
            timeout_s=timeout_s,
        )
        final_rss = max(res.rss_gib or 0.0, bytes_to_gib(proc_rss_bytes(proc.pid)))
        res = res.model_copy(update={"rss_gib": final_rss})
        print(
            f"[done] {model_id} :: {config_label} -> {res.score}/{res.total} "
            f"(loops={res.degenerate_count}, tg={res.tg_tok_s_median}, rss={res.rss_gib} GiB)",
            flush=True,
        )
        return res, ""
    except Exception as exc:
        print(f"[ERR] {model_id} :: {config_label}: {exc}", flush=True)
        return None, str(exc)
    finally:
        kill_proc_tree(proc.pid)


def _dump(res: QualitySuiteResult | None) -> dict[str, Any] | None:
    return res.model_dump(mode="json") if res is not None else None


def main() -> None:
    vm = psutil.virtual_memory()
    print("=== Step 1: Verify OLMoE f16-KV Fix ===", flush=True)
    olmoe_f16, olmoe_err = _run_llama_quality(
        "olmoe-1b-7b-q4",
        "nadia_p3_f16_kv_ub256",
        MODEL_OLMOE,
        [
            "-t", "6", "-c", "2048", "-fa", "on", "-ctk", "f16", "-ctv", "f16",
            "-np", "1", "--no-repack", "-ub", "256",
        ],
        18921,
    )

    print("\n=== Step 2: Download & Test gemma-4-e2b (2.89 GiB) ===", flush=True)
    m_e2b = ensure_download(GEMMA_E2B_REPO, GEMMA_E2B_FILE, GEMMA_E2B_DIR, 2_500_000_000)
    e2b_nadia, e2b_err = _run_llama_quality(
        "gemma-4-e2b",
        "nadia_q8_norepack",
        m_e2b,
        [
            "-t", "6", "-c", "2048", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
            "-np", "1", "--no-repack", "--reasoning-budget", "0",
        ],
        18922,
    )
    e2b_raw: QualitySuiteResult | None = None
    if e2b_nadia is not None:
        e2b_raw, _ = _run_llama_quality(
            "gemma-4-e2b",
            "raw_f16_baseline",
            m_e2b,
            [
                "-t", "8", "-c", "2048", "-fa", "off", "-ctk", "f16", "-ctv", "f16",
                "-np", "4", "--reasoning-budget", "0",
            ],
            18923,
        )

    e4b_nadia: QualitySuiteResult | None = None
    e4b_raw: QualitySuiteResult | None = None
    g26_nadia: QualitySuiteResult | None = None
    g26_raw: QualitySuiteResult | None = None
    e4b_err = ""
    g26_err = ""

    if e2b_nadia is not None:
        print("\n=== Step 3: Download & Test gemma-4-e4b (4.64 GiB) ===", flush=True)
        m_e4b = ensure_download(GEMMA_E4B_REPO, GEMMA_E4B_FILE, GEMMA_E4B_DIR, 4_000_000_000)
        e4b_nadia, e4b_err = _run_llama_quality(
            "gemma-4-e4b",
            "nadia_q8_norepack",
            m_e4b,
            [
                "-t", "6", "-c", "2048", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
                "-np", "1", "--no-repack", "--reasoning-budget", "0",
            ],
            18924,
        )
        e4b_raw, _ = _run_llama_quality(
            "gemma-4-e4b",
            "raw_f16_baseline",
            m_e4b,
            [
                "-t", "8", "-c", "2048", "-fa", "off", "-ctk", "f16", "-ctv", "f16",
                "-np", "1", "--reasoning-budget", "0",
            ],
            18925,
        )

        print("\n=== Step 4: Download & Test gemma-4-26b-a4b-q2 (9.82 GiB) ===", flush=True)
        m_26b = ensure_download(GEMMA_26B_REPO, GEMMA_26B_FILE, GEMMA_26B_DIR, 8_500_000_000)
        g26_nadia, g26_err = _run_llama_quality(
            "gemma-4-26b-a4b-q2",
            "nadia_p3_sata_ub256",
            m_26b,
            [
                "-t", "6", "-c", "2048", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0",
                "-np", "1", "--no-repack", "-ub", "256", "--reasoning-budget", "0",
            ],
            18926,
            timeout_s=240.0,
        )
        g26_raw, _ = _run_llama_quality(
            "gemma-4-26b-a4b-q2",
            "raw_f16_baseline",
            m_26b,
            [
                "-t", "8", "-c", "2048", "-fa", "off", "-ctk", "f16", "-ctv", "f16",
                "-np", "1", "--reasoning-budget", "0",
            ],
            18927,
            timeout_s=240.0,
        )

    comparisons: list[dict[str, Any]] = []
    for base, opt in [(e2b_raw, e2b_nadia), (e4b_raw, e4b_nadia), (g26_raw, g26_nadia)]:
        if base is not None and opt is not None:
            c = compare_quality_runs(base, opt)
            comparisons.append(c.model_dump(mode="json"))
            print(
                f"[A/B] {c.model_id}: {c.baseline_label} ({c.baseline_score}) -> "
                f"{c.optimized_label} ({c.optimized_score}) delta={c.score_delta:+d} "
                f"speedup={c.speedup_ratio}x rss_d={c.rss_delta_gib}GiB "
                f"pass={c.no_regression_pass}",
                flush=True,
            )

    record = {
        "schema_version": "1.0",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(),
        "power_scheme": get_power_scheme(),
        "device": {
            "os": platform.platform(),
            "machine": platform.machine(),
            "ram_total_gib": bytes_to_gib(vm.total),
            "ram_available_start_gib": bytes_to_gib(vm.available),
        },
        "olmoe_f16_fix": _dump(olmoe_f16),
        "gemma_models": [
            x for x in [_dump(e2b_nadia), _dump(e4b_nadia), _dump(g26_nadia)] if x is not None
        ],
        "gemma_baselines": [
            x for x in [_dump(e2b_raw), _dump(e4b_raw), _dump(g26_raw)] if x is not None
        ],
        "ab_comparisons": comparisons,
        "errors": {
            "olmoe_f16": olmoe_err,
            "gemma_e2b": e2b_err,
            "gemma_e4b": e4b_err,
            "gemma_26b": g26_err,
        },
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"\nSAVED: {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
