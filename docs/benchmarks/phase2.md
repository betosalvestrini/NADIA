# Phase 2 Benchmark Profile — Speculative Decoding & KV-Cache Persistence

- **Host**: Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` total RAM, Windows 11 ARM64, Balanced power scheme)
- **Runtime**: `ggml-org/llama.cpp b13721` (CPU ARM64) + `nadia-compute` + `nadia-memory` + `NADIA` FastAPI gateway
- **Units**: `GiB` = binary gibibytes (`1024³` bytes), `MiB` = binary mebibytes (`1024²` bytes); RSS = process-tree peak observed during the case.
- **Reproducible Scripts & Raw JSON (Schema v1.0)**:
  - [benchmarks/run_phase2.py](../../benchmarks/run_phase2.py) → [results/snapdragon_x_plus_phase2.json](results/snapdragon_x_plus_phase2.json) (`3B`/`1B`/`8B` speculation, direct slot persistence, synthetic `kvtc`)
  - [benchmarks/run_phase2_e2e.py](../../benchmarks/run_phase2_e2e.py) → [results/snapdragon_x_plus_phase2_e2e.json](results/snapdragon_x_plus_phase2_e2e.json) (**post-fix** live `nadia serve` E2E `q8_0` & `q4_0`, `DELETE` cleanup, fixed `last_tok_s` telemetry, n-gram sweep, `q8_0` vs `q4_0` KV slots; git `a8e25c4`)
  - Full raw data catalog: [results/README.md](results/README.md)

## 1. Live End-to-End NADIA Gateway Phase 2 Workflows (`nadia serve`, Post-Fix)

| Metric | `q8_0 + ngram-cache` (`p2-e2e`) | `q4_0 + ngram-mod` (`p2-e2e-q4`) |
| :--- | ---: | ---: |
| Server #1 / #2 ready (`GET /health`) | `6.66 s` / `6.59 s` | `6.68 s` / `8.60 s` |
| Cold `3,944`-token prefill | `55,015.4 ms` (`73.09 pp`) | `54,852.2 ms` (`74.79 pp`) |
| Save session (`POST .../save`, `zlib L1`) | `9,203.4 ms` (`compress = 7,496.6 ms`) | **`5,272.3 ms` (`-42.7%`, `compress = 4,228.7 ms`)** |
| Raw `.bin` → `.nkv` size (DEFLATE ratio) | `229.64` → `221.97 MiB` (`1.035×`) | **`121.60` → `113.41 MiB` (`-48.9%`, `1.072×`)** |
| Raw `.bin` removed / listed / `DELETE` verified | **PASS / PASS / PASS** | **PASS / PASS / PASS** |
| Restore after cold restart (`POST .../restore`) | `3,570.4 ms` (`decompress = 1,719.8 ms`) | **`2,422.3 ms` (`-32.2%`, `decompress = 1,156.5 ms`)** |
| Warm recall query | **`5,854.1 ms`** (`9.40×` query / `5.84×` w/ restore) | `7,844.9 ms` (`6.99×` query / `5.34×` w/ restore) |
| **Fixed `telemetry` `last_tok_s`** (cold / warm) | **`11.08` / `11.52 tok/s`** *(matches `timings`!)* | **`4.26` / `8.60 tok/s`** |
| Backend RSS (cold / warm) | `2.325` / `2.282 GiB` | **`2.231` / `2.180 GiB`** (`-0.102 GiB`) |
| **3-needle recall accuracy after restart** | **`3/3`** | **`3/3`** |

**Post-fix finding on save latency**: Switching `zlib` from `L6` to `L1` trimmed only `~130–160 ms` because **Python's `byte_shuffle(stride=2)` slice-transpose accounts for most of the `4.2–7.5 s` CPU time** while adding only `+0.002×` ratio over `stride=1`. Skipping `byte_shuffle` or using `zstd` is a clear future optimization for `< 1 s` saves.

## 2. Controlled 5-Run N-Gram Strategy Sweep (`Llama 3.2 3B`, Code Editing — Post-Fix Run)

| Strategy | Peak RSS | TTFT Median | Decode Median (min–max, stdev) | vs. `none` |
| :--- | ---: | ---: | ---: | :---: |
| `3B_code_none` | `2.298 GiB` | `2,318.4 ms` | `33.14 tok/s` (`31.02–33.38`, σ=`0.99`) | `1.00×` |
| `3B_code_ngram_cache` | `2.306 GiB` (`+0.008`) | `2,333.4 ms` | `39.84 tok/s` (`39.73–42.84`) | **`1.20×`** |
| **`3B_code_ngram_mod`** | `2.370 GiB` (`+0.072`) | **`2,304.8 ms`** | **`50.71 tok/s`** (`50.58–51.05`) | **`1.53×`** |
| `3B_code_ngram_simple` | `2.299 GiB` (`+0.001`) | `2,380.3 ms` | `33.58 tok/s` (`30.30–33.73`) | `1.01×` |

## 3. Direct KV Slot Quantization Comparison (`q8_0` vs `q4_0`, `zlib L1`)

| KV Type | Raw Slot `.bin` | `.nkv` Size | DEFLATE Ratio | Disk Saved vs. `q8_0` | Compress / Decompress | Cold → Warm (Query Speedup) | Peak RSS | Recall |
| :--- | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |
| `q8_0` | `229.64 MiB` | `221.97 MiB` | `1.035×` | baseline | `7.39 s` / `1.50 s` | `53.5 s` → `5.33 s` (**`10.04×`**) | `2.266 GiB` | **`3/3`** |
| **`q4_0`** | **`121.60 MiB`** | **`113.41 MiB`** | **`1.072×`** | **`-48.9%` `.nkv`** (`1.957×`) | **`4.24 s` / `0.80 s`** | `54.2 s` → `5.32 s` (**`10.19×`**) | **`2.157 GiB`** | **`3/3`** |

## 4. Draft-Model (`1B→3B`) & `8B` Comparison (`snapdragon_x_plus_phase2.json`)

- **Draft `1B→3B` regressed** (`0.56×` fresh / `0.68×` code, `+0.92 GiB` RSS) due to unified memory-bus contention.
- **`8B` code editing (`64` tok)**: baseline `16.04 tok/s` → `ngram-cache` **`17.05 tok/s` med (`20.00` peak)** for `+0.010 GiB` RSS.

## 5. Synthetic `kvtc` Transform-Coded Tensor Eval (`(2048, 128)` float32, Rank `12`)

*Synthetic tensor validation — distinct from live `llama-server` `.bin` slot files above.*

| `rank_ratio` | Quant Bits | Compression Ratio | MSE | Cosine Similarity |
| ---: | ---: | ---: | ---: | ---: |
| `0.25` | `8`-bit | **`31.17×`** | `0.002055` | **`0.99992`** |
| `0.25` | `4`-bit | **`50.45×`** | `1.250078` | `0.95465` |
| `0.125` | `4`-bit | **`64.99×`** | `0.524815` | `0.98019` |

*Back to [Cross-Size Benchmark Index](../BENCHMARKS.md) · See [Phase 2 Report](../PHASE2_REPORT.md) · [Layer 4 Profile](layers/layer4_memory.md).*
