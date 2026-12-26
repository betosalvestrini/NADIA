# ADR 0006: MoE Streaming, SATA Micro-Batch Throttling, OpenCL Adreno Guard & `NKV3` `zstd`

- **Status:** Accepted
- **Date:** 2026-12-26
- **Applies To:** `nadia-memory`, `nadia-router`, `nadia-compute`, `NADIA`

## Context

Phase 3 introduced sparse Mixture-of-Experts (MoE) streaming for models larger than typical laptop RAM ceilings (e.g., `OLMoE-1B-7B` `3.92 GiB`, `Qwen3-30B-A3B-Q2_K` `10.49 GiB` on a `15.60 GiB` Snapdragon X Plus host) alongside two real-world engineering issues surfaced during Phase 2–3 benchmarking:

1. **Cold-expert paging & micro-batch pressure**: On SATA SSD or HDD storage, default large micro-batches can stall decode when cold experts page in through OS `mmap`, and users lacked live visibility into MoE RSS/disk-read pressure.
2. **OpenCL Adreno MoE crash in `llama.cpp b13721`**: Launching `ik_llama_opencl_adreno\llama-server.exe` with `-ngl 99 --cpu-moe --moe-cache-mib <N> --moe-cache-cpu-share 0.75` aborted during load with:
   - `OLMoE-1B-7B`: `ggml-opencl/repack.cpp:2092: GGML_ASSERT(0) failed` (`err -38`)
   - `Qwen3-30B-A3B-Q2_K`: `ggml-opencl/repack.cpp:190: GGML_ASSERT(offset == 0 && size == ggml_nbytes(tensor)) failed`
3. **Lossless `.nkv` save latency**: `zlib L1` (`NKV1`) lossless saves took `3.27–5.58 s` (and `4.2–7.5 s` with earlier `stride=2`) on real `96.7–182.7 MiB` KV slots.

## Decision

1. **CPU `mmap` MoE Streaming as Default (`--cpu-moe` / `--no-repack`, `mlock` disabled)**:
   - Never lock (`--mlock`) MoE models. Stream cold experts via OS `mmap` so peak RSS stays below disk size on large MoEs (`8.21 GiB` for the `10.49 GiB` `Qwen3-30B-A3B-Q2_K`).
2. **Storage-Aware Micro-Batch Throttling & Live Telemetry**:
   - `nadia-memory` `plan_residency()` sets `storage_throttle_policy="sata_conservative"` with `-ub 256` on `SATA_SSD` and `"hdd_strict"` with `-ub 128` on `HDD`.
   - `ClassLruTracker` samples process RSS and disk-read throughput and exposes them via `GET /nadia/moe-telemetry` (and nested under `GET /nadia/telemetry`).
3. **OpenCL Adreno `--moe-cache-mib` Guard & Hybrid Defaults**:
   - Diagnostic isolation proved `--moe-cache-mib` / `--moe-cache-cpu-share` caused the `ggml-opencl/repack.cpp:190/2092` assertions in `b13721`.
   - `IkLlamaAdapter` omits `--moe-cache-mib` and `--moe-cache-cpu-share` when the selected binary path contains `opencl`, while keeping `--cpu-moe` / `--n-cpu-moe` and `-ngl` active (Vulkan/other GPU binaries retain `--moe-cache-mib`).
   - `NADIA` `planner.py` additionally defaults OpenCL MoE models `> 6 GiB` to `-ngl 8` (avoiding `-ngl 99` UMA thrash: `2.39` → `13.71–18.69 tok/s`) and `<= 6 GiB` OpenCL MoEs to `-ctk f16 -ctv f16` (`17.99` → `39.86 tok/s`, `2.22×` faster), while emitting an explicit warning that CPU `mmap` remains faster on shared-RAM Snapdragon X Plus.
   - `offload="auto"` continues to default unified-RAM iGPUs to CPU.
4. **Optional Fast Lossless `zstandard` (`NKV3`) Container**:
   - `nadia-memory[zstd]` adds `zstandard>=0.23.0` as an optional extra (prebuilt `win_arm64` wheel available; no compiler required).
   - `KvSessionStore.save_slot_file(..., compression="auto")` emits `NKV3` (`byte_shuffle(1)+zstd(L1)`) when `zstandard` is importable and falls back automatically to `NKV1` (`zlib`) otherwise. `restore_slot_file()` remains backward-compatible with `NKV1`, `NKV2` (`KVT2`), and `NKV3`.

## Measured Evidence (`Snapdragon X Plus`, `15.60 GiB` Windows 11 ARM64)

- **CPU `mmap` MoE (`-ub 256`, `snapdragon_x_plus_phase3.json` & `_compare.json`)**:
  - `OLMoE-1B-7B` (`3.92 GiB`): **`89.97 tok/s`** in sweep (`75.09` head-to-head vs `60.50` Ollama / `81.57` raw at `8.39 GiB` RSS), **`0.87–0.89 s` load**, **`4.16–4.18 GiB` RSS**.
  - `Qwen3-30B-A3B-Q2_K` (`10.49 GiB`): **`31.99 tok/s`** (σ=`1.53` vs `3.52` without `-ub 256`), **`8.21 GiB` RSS**, **`2.95–3.00 s` load** (`> 2.1×` Phase 3 `8–15 tok/s` gate; `1.50×` faster decode & `4.7×` faster load than Ollama `v0.40.26`).
- **Fixed OpenCL Adreno MoE Hybrid (`snapdragon_x_plus_phase3_polish.json`, 0 crashes / 15 runs)**:
  - `OLMoE` (`-ngl 99 --cpu-moe -ctk f16 -ctv f16 -ub 256`): **`39.86 tok/s` tg** (`38.40–40.25`, σ=`0.78`), **`178.11 tok/s` pp**, `4.785 GiB` RSS (`2.22×` faster than `q8_0` at `17.99 tok/s`).
  - `Qwen3-30B-A3B` (`-ngl 8 --cpu-moe -ctk q8_0 -ctv q8_0 -ub 256`): **`13.71 tok/s` tg** (`13.08–14.20`, σ=`0.51`), `38.31 tok/s` pp, **`7.680 GiB` RSS** (lower than Ollama's `7.725 GiB`).
- **Fast `zstd` `NKV3` vs `zlib` `NKV1` (`snapdragon_x_plus_phase3_polish.json`, 3 runs, SHA-256 verified)**:
  - `q8_0` (`182.67 MiB`): `zlib L1` `5,580.1 ms` save / `963.4 ms` restore (`177.13 MiB`) → **`zstd L1` `312.7 ms` save (`17.8×` faster) / `209.3 ms` restore (`4.6×` faster, `173.57 MiB`)**.
  - `q4_0` (`96.73 MiB`): `zlib L1` `3,269.4 ms` save / `555.2 ms` restore (`90.52 MiB`) → **`zstd L1` `193.7 ms` save (`16.9×` faster) / `118.2 ms` restore (`4.7×` faster, `89.72 MiB`)**.

## Consequences

- Opt-in `--offload moe-hybrid` on Windows ARM64 Adreno now boots and runs reliably without crashing.
- `auto` routing remains honest and conservative (CPU `mmap` beats OpenCL hybrid `2.2×–2.3×` on Snapdragon X Plus unified RAM).
- Lossless KV session saves drop from multi-second pauses (`3.3–5.6 s`) to **sub-350 ms** (`0.19–0.31 s`) with zero core dependency bloat (`[zstd]` is optional).
- `stride=1` remains the default for `zstd` (`NKV3`) because `stride=2` saved only `0.22–0.46 MiB` while nearly doubling save/restore latency.
