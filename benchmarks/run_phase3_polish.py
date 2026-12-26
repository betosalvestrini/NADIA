"""Phase 3 polish benchmark: fixed OpenCL Adreno MoE hybrid + zstd vs zlib KV slot persistence.

Output saved to:
  docs/benchmarks/results/snapdragon_x_plus_phase3_polish.json
"""

from __future__ import annotations

import hashlib
import json
import platform
import statistics
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import psutil
from nadia_memory import KvSessionStore

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks.run_phase3 import (  # noqa: E402
    CPU_BIN,
    HOME,
    MODEL_OLMOE,
    MODEL_QWEN30,
    OCL_BIN,
    bench_moe_case,
    bytes_to_gib,
    get_git_commit,
    get_power_scheme,
    kill_proc_tree,
    sha256_file,
    wait_http,
)

MODEL_3B = HOME / "models" / "llama-3.2-3b-q4" / "Llama-3.2-3B-Instruct-Q4_K_M.gguf"
OUT_JSON = REPO_ROOT / "docs" / "benchmarks" / "results" / "snapdragon_x_plus_phase3_polish.json"


def _build_4k_context_prompt() -> str:
    para = (
        "Memory bandwidth determines autoregressive LLM token generation speed on "
        "consumer CPUs and unified-RAM laptops. Flash Attention reduces KV buffer traffic, "
        "quantized caches halve residency footprints, and MoE streaming leaves cold experts "
        "memory-mapped on storage rather than pinning them into RAM. "
    )
    return (para * 55) + "\nSummarize the three techniques mentioned above in one sentence."


def _sha256_file_bytes(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bench_kv_slot_codecs(kv_quant: str, port: int, repeats: int = 3) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix=f"nadia_zstd_{kv_quant}_") as tmp:
        tmp_dir = Path(tmp)
        slot_dir = tmp_dir / "slots"
        store_dir = tmp_dir / "store"
        slot_dir.mkdir()
        cmd = [
            str(CPU_BIN),
            "-m",
            str(MODEL_3B),
            "-t",
            "6",
            "-c",
            "4096",
            "-fa",
            "on",
            "-ctk",
            kv_quant,
            "-ctv",
            kv_quant,
            "-np",
            "1",
            "--no-repack",
            "--slot-save-path",
            str(slot_dir),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            if not wait_http(f"http://127.0.0.1:{port}/health", timeout_s=120.0):
                return {"kv_quant": kv_quant, "status": "START_FAIL"}

            r = httpx.post(
                f"http://127.0.0.1:{port}/v1/chat/completions",
                json={
                    "model": "local",
                    "messages": [{"role": "user", "content": _build_4k_context_prompt()}],
                    "max_tokens": 16,
                    "temperature": 0.0,
                    "cache_prompt": True,
                },
                timeout=180.0,
            )
            r.raise_for_status()
            slot_name = f"bench_{kv_quant}.bin"
            rs = httpx.post(
                f"http://127.0.0.1:{port}/slots/0?action=save",
                json={"filename": slot_name},
                timeout=120.0,
            )
            rs.raise_for_status()
        finally:
            kill_proc_tree(proc.pid)

        raw_slot = slot_dir / slot_name
        raw_bytes = raw_slot.stat().st_size
        raw_sha = _sha256_file_bytes(raw_slot)
        store = KvSessionStore(store_dir)

        configs = [
            ("zlib_L1_s1", "zlib", 1, 1),
            ("zstd_L1_s1", "zstd", 1, 1),
            ("zstd_L1_s2", "zstd", 1, 2),
            ("zstd_L3_s1", "zstd", 3, 1),
        ]
        results: list[dict[str, Any]] = []
        for label, comp, lvl, stride in configs:
            save_ms: list[float] = []
            restore_ms: list[float] = []
            comp_bytes = 0
            ratio = 0.0
            method = ""
            ok_sha = True
            for i in range(repeats):
                sid = f"{label}_{i}"
                stats = store.save_slot_file(
                    sid,
                    raw_slot,
                    shuffle_stride=stride,
                    level=lvl,
                    remove_raw=False,
                    compression=comp,
                )
                save_ms.append(stats.compress_ms)
                comp_bytes = stats.compressed_bytes
                ratio = stats.compression_ratio
                method = stats.method
                out_file = tmp_dir / f"restore_{sid}.bin"
                _, dec_ms = store.restore_slot_file(sid, out_file)
                restore_ms.append(dec_ms)
                if _sha256_file_bytes(out_file) != raw_sha:
                    ok_sha = False
                out_file.unlink(missing_ok=True)
                store.delete_session(sid)

            row = {
                "config": label,
                "method": method,
                "raw_mib": round(raw_bytes / (1024**2), 2),
                "compressed_mib": round(comp_bytes / (1024**2), 2),
                "compression_ratio": ratio,
                "save_ms_median": round(statistics.median(save_ms), 1),
                "save_ms_runs": save_ms,
                "restore_ms_median": round(statistics.median(restore_ms), 1),
                "restore_ms_runs": restore_ms,
                "sha256_match": ok_sha,
            }
            results.append(row)
            print(
                f"[kv-{kv_quant}] {label}: {row['raw_mib']}->{row['compressed_mib']} MiB "
                f"({ratio}x) save={row['save_ms_median']}ms restore={row['restore_ms_median']}ms "
                f"sha_ok={ok_sha}"
            )

        return {
            "kv_quant": kv_quant,
            "status": "PASS" if all(x["sha256_match"] for x in results) else "FAIL",
            "raw_bytes": raw_bytes,
            "raw_mib": round(raw_bytes / (1024**2), 2),
            "configs": results,
        }


def main() -> None:
    vm = psutil.virtual_memory()
    print("=== Step 1: Fixed OpenCL Adreno MoE Hybrid 5-Run Benchmarks (no --moe-cache-mib) ===")
    olmoe_f16 = bench_moe_case(
        "olmoe_opencl_hybrid_f16",
        OCL_BIN,
        MODEL_OLMOE,
        [
            "-t",
            "6",
            "-c",
            "4096",
            "-fa",
            "on",
            "-ctk",
            "f16",
            "-ctv",
            "f16",
            "-np",
            "1",
            "--no-repack",
            "-ub",
            "256",
            "-ngl",
            "99",
            "--cpu-moe",
        ],
        18821,
        max_tokens=128,
        measured_runs=5,
    )
    olmoe_q8 = bench_moe_case(
        "olmoe_opencl_hybrid_q8",
        OCL_BIN,
        MODEL_OLMOE,
        [
            "-t",
            "6",
            "-c",
            "4096",
            "-fa",
            "on",
            "-ctk",
            "q8_0",
            "-ctv",
            "q8_0",
            "-np",
            "1",
            "--no-repack",
            "-ub",
            "256",
            "-ngl",
            "99",
            "--cpu-moe",
        ],
        18822,
        max_tokens=128,
        measured_runs=5,
    )
    qwen30_ngl8 = bench_moe_case(
        "qwen30b_opencl_hybrid_ngl8",
        OCL_BIN,
        MODEL_QWEN30,
        [
            "-t",
            "6",
            "-c",
            "2048",
            "-fa",
            "on",
            "-ctk",
            "q8_0",
            "-ctv",
            "q8_0",
            "-np",
            "1",
            "--no-repack",
            "--reasoning-budget",
            "0",
            "-ub",
            "256",
            "-ngl",
            "8",
            "--cpu-moe",
        ],
        18823,
        max_tokens=64,
        measured_runs=5,
    )

    print("=== Step 2: Real 4K KV Slot Lossless Codec Benchmark (zlib vs zstd NKV3) ===")
    kv_q8 = _bench_kv_slot_codecs("q8_0", 18831, repeats=3)
    kv_q4 = _bench_kv_slot_codecs("q4_0", 18832, repeats=3)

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
            "temperature_c": None,
        },
        "models": {
            "olmoe_1b_7b_q4": sha256_file(MODEL_OLMOE),
            "qwen3_30b_a3b_q2": sha256_file(MODEL_QWEN30),
            "llama_3_2_3b_q4": sha256_file(MODEL_3B),
        },
        "opencl_moe_fixed": [olmoe_f16, olmoe_q8, qwen30_ngl8],
        "kv_slot_lossless_codecs": [kv_q8, kv_q4],
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(f"SAVED: {OUT_JSON}")


if __name__ == "__main__":
    main()
