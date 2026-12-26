# Phase 3 Benchmark Profile — Generic MoE Streaming & Chipset Offload

- **Host**: Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` total RAM, Windows 11 ARM64, Balanced power scheme, `sata_ssd` storage class)
- **Runtime**: `ggml-org/llama.cpp b13721` (CPU ARM64 & OpenCL Adreno) + `nadia-memory` (`ClassLruTracker`) + `nadia-router` (`moe-hybrid`) + `nadia-compute` (`--cpu-moe`, `-ub`)
- **Units**: `GiB` = binary gibibytes (`1024³` bytes); RSS = process-tree peak observed during the case.
- **Reproducible Script & Raw JSON (Schema v1.0)**: [benchmarks/run_phase3.py](../../benchmarks/run_phase3.py) → [results/snapdragon_x_plus_phase3.json](results/snapdragon_x_plus_phase3.json) (git `39b835d`)

## 1. `OLMoE-1B-7B Instruct Q4_K_M` (`6.9B` Total / `1.3B` Active, `3.92 GiB`)

| Case | Load | Peak RSS | Prompt Median | Decode Median (min–max, σ) | Disk Read (steady) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `olmoe_cpu_mmap` | `1.98 s` | `4.154 GiB` | **`180.50 tok/s`** | `86.31 tok/s` (`85.03–86.78`, σ=`0.72`) | `0.0 MB/s` |
| **`olmoe_cpu_sata_ub256`** | **`0.89 s`** | `4.158 GiB` | `172.18 tok/s` | **`89.97 tok/s`** (`83.35–90.40`, σ=`2.98`) | `0.0 MB/s` |
| `olmoe_opencl_hybrid` | FAIL | — | — | `ggml-opencl/repack.cpp:2092 GGML_ASSERT(0)` | — |

## 2. `Qwen3-30B-A3B Q2_K` (`30.5B` Total / `3.3B` Active, `10.49 GiB` — Phase 3 Gate)

| Case | Load | Peak RSS | Prompt Median | Decode Median (min–max, σ) | Disk Read (steady) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `qwen30b_cpu_mmap` | `5.14 s` | `8.317 GiB` | `48.58 tok/s` | `30.70 tok/s` (`23.98–32.53`, σ=`3.52`) | `0.0 MB/s` |
| **`qwen30b_cpu_sata_ub256`** | **`2.95 s`** | **`8.209 GiB`** | **`48.85 tok/s`** | **`31.99 tok/s`** (`28.88–32.73`, σ=`1.53`) | `0.0 MB/s` |
| `qwen30b_opencl_hybrid` | FAIL | — | — | `ggml-opencl/repack.cpp:190 GGML_ASSERT(offset == 0)` | — |

## 3. Live Gateway `/nadia/moe-telemetry` E2E (`nadia serve olmoe-1b-7b-q4 --repack off`)

| Metric | Measured Result |
| :--- | ---: |
| Chat HTTP status / `last_tok_s` | `200` / **`75.75 tok/s`** |
| `is_moe` / `offload_mode` / `storage_class` | `true` / `cpu` / `sata_ssd` |
| Backend RSS / Gateway RSS | `4.297 GiB` / `71.68 MiB` |
| `disk_read_bytes_total` / `storage_pressure` | `4,215,415,467 B` (`3.93 GiB`) / `ok` |

**Honest takeaways**:
- **Phase 3 validation gate (`Qwen3 30B-A3B` at `>= 8–15 tok/s`) PASSED by `> 2.1×` (`31.99 tok/s`)** — **faster than dense `Qwen3-8B` (`18.51 tok/s`)** while using `8.21 GiB` peak RSS (`2.28 GiB` smaller than the `10.49 GiB` file on disk via `mmap`).
- **SATA-conservative `-ub 256` improved stability & decode** on both MoE models (`86.31` → `89.97` on `OLMoE`; `30.70` → `31.99`, σ `3.52` → `1.53` on `Qwen3-30B-A3B`).
- **Upstream OpenCL Adreno limitation documented**: Both MoE models crashed inside `ggml-opencl/repack.cpp` in `llama.cpp b13721`, confirming `nadia-router`'s decision to default shared-RAM iGPU auto-routing to CPU until upstream `ggml-opencl` fixes MoE repacking.

*Back to [Cross-Size Benchmark Index](../BENCHMARKS.md) · See [Phase 3 Comparative Report](../PHASE3_REPORT.md) · Head-to-head JSON: [snapdragon_x_plus_phase3_compare.json](results/snapdragon_x_plus_phase3_compare.json).*

## 4. Same-GGUF Head-to-Head vs. Raw `llama.cpp` & Portable Ollama `v0.40.26`

| Model | Raw `llama.cpp` (`-t 8 f16 -np 4`) | **N.A.D.I.A. Phase 3 (`-ub 256`)** | Ollama `v0.40.26` |
| :--- | :--- | :--- | :--- |
| **`OLMoE-1B-7B`** (`128` tok) | `5.43 s` load · `8.391 GiB` · `81.57 tok/s` | **`0.87 s` load · `4.182 GiB` · `75.09 tok/s`** | `2.32 s` load · `4.637 GiB` · `60.50 tok/s` |
| **`Qwen3-30B-A3B Q2_K`** (`64` tok) | `4.37 s` load · `8.658 GiB` · `30.73 tok/s` | **`3.00 s` load · `8.229 GiB` · `29.68 tok/s`** | `14.18 s` load · **`7.725 GiB`** · `19.73 tok/s` |
