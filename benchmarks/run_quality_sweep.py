"""Full 1B -> 30.5B quality & optimization-regression sweep for N.A.D.I.A.

Part A: All 9 local models (smallest to largest), including Hexagon NPU (qwen2.5-1.5b-qnn).
Part B: A/B quality comparison of N.A.D.I.A. optimizations vs raw llama.cpp f16 baseline
        on Llama 3.2 3B, OLMoE-1B-7B, and Qwen3-30B-A3B.

Output:
  docs/benchmarks/results/snapdragon_x_plus_quality_sweep.json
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
    MODEL_QWEN30,
    NADIA_EXE,
    OCL_BIN,
    bytes_to_gib,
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

OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_quality_sweep.json"

MODELS_DIR = HOME / "models"
M_1B = MODELS_DIR / "llama-3.2-1b-q4" / "Llama-3.2-1B-Instruct-Q4_K_M.gguf"
M_15B = MODELS_DIR / "qwen2.5-1.5b-q4" / "qwen2.5-1.5b-instruct-q4_k_m.gguf"
M_BITNET = MODELS_DIR / "bitnet-b1.58-2b4t-tq2" / "bitnet-2b4t-tq2_0.gguf"
M_2B_MTP = MODELS_DIR / "qwen3.5-2b-mtp-q4" / "Qwen3.5-2B-Q4_K_M.gguf"
M_3B = MODELS_DIR / "llama-3.2-3b-q4" / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
M_8B = MODELS_DIR / "qwen3-8b-q4" / "Qwen3-8B-Q4_K_M.gguf"


def _run_llama_quality(
    model_id: str,
    config_label: str,
    binary: Path,
    model_path: Path,
    args: list[str],
    port: int,
    timeout_s: float = 180.0,
) -> QualitySuiteResult | None:
    url = f"http://127.0.0.1:{port}"
    cmd = [str(binary), "-m", str(model_path), "--host", "127.0.0.1", "--port", str(port), *args]
    print(f"[run] {model_id} :: {config_label} ...", flush=True)
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_http(f"{url}/health", timeout_s=timeout_s):
            print(f"[WARN] START_FAIL for {model_id} :: {config_label}", flush=True)
            return None
        res = run_quality_suite(
            base_url=url,
            model_id=model_id,
            max_tokens=256,
            config_label=config_label,
            rss_gib=bytes_to_gib(proc_rss_bytes(proc.pid)),
            timeout_s=timeout_s,
        )
        # Re-read peak RSS after generation completes
        final_rss = max(res.rss_gib or 0.0, bytes_to_gib(proc_rss_bytes(proc.pid)))
        res = res.model_copy(update={"rss_gib": final_rss})
        print(
            f"[done] {model_id} :: {config_label} -> {res.score}/{res.total} "
            f"(loops={res.degenerate_count}, tg={res.tg_tok_s_median}, rss={res.rss_gib} GiB)",
            flush=True,
        )
        return res
    except Exception as exc:
        print(f"[ERR] {model_id} :: {config_label}: {exc}", flush=True)
        return None
    finally:
        kill_proc_tree(proc.pid)


def _run_qnn_quality(port: int) -> QualitySuiteResult | None:
    url = f"http://127.0.0.1:{port}"
    cmd = [
        str(NADIA_EXE),
        "serve",
        "qwen2.5-1.5b-qnn",
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
    ]
    print("[run] qwen2.5-1.5b-qnn :: hexagon_npu ...", flush=True)
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        if not wait_http(f"{url}/health", timeout_s=120.0):
            print("[WARN] START_FAIL for qwen2.5-1.5b-qnn", flush=True)
            return None
        res = run_quality_suite(
            base_url=url,
            model_id="qwen2.5-1.5b-qnn",
            max_tokens=256,
            config_label="hexagon_npu",
            timeout_s=180.0,
        )
        print(
            f"[done] qwen2.5-1.5b-qnn :: hexagon_npu -> {res.score}/{res.total} "
            f"(loops={res.degenerate_count}, tg={res.tg_tok_s_median}, rss={res.rss_gib} GiB)",
            flush=True,
        )
        return res
    except Exception as exc:
        print(f"[ERR] qwen2.5-1.5b-qnn: {exc}", flush=True)
        return None
    finally:
        kill_proc_tree(proc.pid)


def _dump(res: QualitySuiteResult | None) -> dict[str, Any] | None:
    return res.model_dump(mode="json") if res is not None else None


def main() -> None:
    vm = psutil.virtual_memory()
    print("=== Part A: Full 1B -> 30.5B Quality Size Ladder (9 Models) ===", flush=True)
    nadia_dense = ["-t", "6", "-c", "2048", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0", "-np", "1"]

    r_1b = _run_llama_quality(
        "llama-3.2-1b-q4", "nadia_q8_norepack", CPU_BIN, M_1B, [*nadia_dense, "--no-repack"], 18901
    )
    r_15b = _run_llama_quality(
        "qwen2.5-1.5b-q4", "nadia_q8_norepack", CPU_BIN, M_15B, [*nadia_dense, "--no-repack"], 18902
    )
    r_qnn = _run_qnn_quality(18903)
    r_bitnet = _run_llama_quality(
        "bitnet-b1.58-2b4t-tq2",
        "nadia_q8_norepack",
        CPU_BIN,
        M_BITNET,
        [*nadia_dense, "--no-repack"],
        18904,
    )
    r_2b = _run_llama_quality(
        "qwen3.5-2b-mtp-q4",
        "nadia_q8_norepack",
        CPU_BIN,
        M_2B_MTP,
        [*nadia_dense, "--no-repack", "--reasoning-budget", "0"],
        18905,
    )
    r_3b_q8 = _run_llama_quality(
        "llama-3.2-3b-q4", "nadia_q8_norepack", CPU_BIN, M_3B, [*nadia_dense, "--no-repack"], 18906
    )
    r_olmoe_p3 = _run_llama_quality(
        "olmoe-1b-7b-q4",
        "nadia_p3_sata_ub256",
        CPU_BIN,
        MODEL_OLMOE,
        [*nadia_dense, "--no-repack", "-ub", "256"],
        18907,
    )
    r_8b = _run_llama_quality(
        "qwen3-8b-q4",
        "nadia_q8_norepack",
        CPU_BIN,
        M_8B,
        [*nadia_dense, "--no-repack", "--reasoning-budget", "0"],
        18908,
    )
    r_30b_p3 = _run_llama_quality(
        "qwen3-30b-a3b-q2",
        "nadia_p3_sata_ub256",
        CPU_BIN,
        MODEL_QWEN30,
        [*nadia_dense, "--no-repack", "-ub", "256", "--reasoning-budget", "0"],
        18909,
    )

    print("\n=== Part B: A/B Optimization Quality Impact vs Raw llama.cpp f16 ===", flush=True)
    raw_flags_np4 = [
        "-t", "8", "-c", "2048", "-fa", "off", "-ctk", "f16", "-ctv", "f16", "-np", "4",
    ]
    raw_flags_np1 = [
        "-t", "8", "-c", "2048", "-fa", "off", "-ctk", "f16", "-ctv", "f16", "-np", "1",
    ]

    r_3b_raw = _run_llama_quality(
        "llama-3.2-3b-q4", "raw_f16_baseline", CPU_BIN, M_3B, raw_flags_np4, 18911
    )
    r_3b_q4 = _run_llama_quality(
        "llama-3.2-3b-q4",
        "nadia_q4_norepack",
        CPU_BIN,
        M_3B,
        [
            "-t", "6", "-c", "2048", "-fa", "on", "-ctk", "q4_0", "-ctv", "q4_0",
            "-np", "1", "--no-repack",
        ],
        18912,
    )
    r_3b_ng = _run_llama_quality(
        "llama-3.2-3b-q4",
        "nadia_q8_ngram_mod",
        CPU_BIN,
        M_3B,
        [*nadia_dense, "--no-repack", "--spec-type", "ngram-mod"],
        18913,
    )

    r_olmoe_raw = _run_llama_quality(
        "olmoe-1b-7b-q4", "raw_f16_baseline", CPU_BIN, MODEL_OLMOE, raw_flags_np4, 18914
    )
    r_olmoe_ocl = _run_llama_quality(
        "olmoe-1b-7b-q4",
        "nadia_opencl_hybrid_f16",
        OCL_BIN,
        MODEL_OLMOE,
        [
            "-t", "6", "-c", "2048", "-fa", "on", "-ctk", "f16", "-ctv", "f16",
            "-np", "1", "--no-repack", "-ub", "256", "-ngl", "99", "--cpu-moe",
        ],
        18915,
    )

    r_30b_raw = _run_llama_quality(
        "qwen3-30b-a3b-q2",
        "raw_f16_baseline",
        CPU_BIN,
        MODEL_QWEN30,
        [*raw_flags_np1, "--reasoning-budget", "0"],
        18916,
    )

    comparisons: list[dict[str, Any]] = []
    pairs = [
        (r_3b_raw, r_3b_q8),
        (r_3b_raw, r_3b_q4),
        (r_3b_raw, r_3b_ng),
        (r_olmoe_raw, r_olmoe_p3),
        (r_olmoe_raw, r_olmoe_ocl),
        (r_30b_raw, r_30b_p3),
    ]
    for base, opt in pairs:
        if base is not None and opt is not None:
            cmp_res = compare_quality_runs(base, opt)
            comparisons.append(cmp_res.model_dump(mode="json"))
            print(
                f"[A/B] {cmp_res.model_id}: {cmp_res.baseline_label} ({cmp_res.baseline_score}) "
                f"-> {cmp_res.optimized_label} ({cmp_res.optimized_score}) "
                f"delta={cmp_res.score_delta:+d} speedup={cmp_res.speedup_ratio}x "
                f"rss_d={cmp_res.rss_delta_gib}GiB pass={cmp_res.no_regression_pass}",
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
        "size_ladder": [
            x
            for x in [
                _dump(r_1b),
                _dump(r_15b),
                _dump(r_qnn),
                _dump(r_bitnet),
                _dump(r_2b),
                _dump(r_3b_q8),
                _dump(r_olmoe_p3),
                _dump(r_8b),
                _dump(r_30b_p3),
            ]
            if x is not None
        ],
        "ab_baselines_and_variants": [
            x
            for x in [
                _dump(r_3b_raw),
                _dump(r_3b_q4),
                _dump(r_3b_ng),
                _dump(r_olmoe_raw),
                _dump(r_olmoe_ocl),
                _dump(r_30b_raw),
            ]
            if x is not None
        ],
        "ab_comparisons": comparisons,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"\nSAVED: {OUT_JSON}", flush=True)


if __name__ == "__main__":
    main()
