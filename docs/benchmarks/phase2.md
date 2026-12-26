# Phase 2 Benchmark Profile — Speculative Decoding & KV-Cache Persistence

- **Host**: Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` total RAM, Windows 11 ARM64, Balanced power scheme)
- **Runtime**: `ggml-org/llama.cpp b13721` (CPU ARM64) + `nadia-compute` + `nadia-memory` + `NADIA` FastAPI gateway
- **Units**: `GiB` = binary gibibytes (`1024³` bytes), `MiB` = binary mebibytes (`1024²` bytes); RSS = process-tree peak observed during the case.
- **Reproducible Scripts & Raw JSON (Schema v1.0)**:
  - [benchmarks/run_phase2.py](../../benchmarks/run_phase2.py) → [results/snapdragon_x_plus_phase2.json](results/snapdragon_x_plus_phase2.json) (`3B`/`1B`/`8B` speculation, direct slot persistence, synthetic `kvtc`)
  - [benchmarks/run_phase2_e2e.py](../../benchmarks/run_phase2_e2e.py) → [results/snapdragon_x_plus_phase2_e2e.json](results/snapdragon_x_plus_phase2_e2e.json) (live `nadia serve` E2E, n-gram strategy sweep, `q8_0` vs `q4_0` KV slots; git `6c8b8f0`)

## 1. Live End-to-End NADIA Gateway Phase 2 Workflow (`nadia serve`)

Command: `nadia serve llama-3.2-3b-q4 --spec-type ngram-cache --repack off --host 127.0.0.1 --port 18085 --backend-port 18185`

| Step / Metric | Measured Result | Notes |
| :--- | ---: | :--- |
| Server #1 cold ready / Server #2 restart ready | `8.30 s` / `8.32 s` | Full `uvicorn` + `llama-server` startup |
| Cold `3,944`-token prefill (`POST /v1/chat/completions`) | **`45,887.1 ms`** (`45.9 s`) | `87.77 tok/s` pp, `2.415 GiB` tree RSS (`2.325 GiB` backend + `70.66 MiB` gw) |
| Save session (`POST /nadia/sessions/p2-e2e/save`) | `9,320.7 ms` | `compress_ms = 7,655.9 ms`, `raw_slot = 229.64 MiB` → `.nkv = 221.60 MiB` (`1.036×`) |
| Raw `.bin` cleanup & `GET /nadia/sessions` | **PASS** | `raw_bin_removed = true`, `session_listed = true` (`count = 1`) |
| Restore session after cold restart (`POST .../restore`) | `3,173.2 ms` | `decompress_ms = 1,493.3 ms`, SHA-256 verified |
| Warm recall query (`POST /v1/chat/completions`) | **`5,477.4 ms`** (`5.48 s`) | `2.373 GiB` tree RSS (`2.282 GiB` backend + `72.70 MiB` gw) |
| **Query speedup (warm vs. cold)** | **`8.38×`** | **`5.30×` end-to-end** including the `3.17 s` restore API call |
| **3-needle recall accuracy after cold restart** | **`3/3`** | `BUILD_CODE`, `TELEMETRY_PORT`, `LATENCY_TARGET` all exact |

## 2. Controlled 5-Run Speculative Decoding (`3B`, `1B→3B`, `8B`)

Source: [snapdragon_x_plus_phase2.json](results/snapdragon_x_plus_phase2.json) (`1` warm-up + `5` measured runs, `-t 6 -c 4096 -fa on -ctk q8_0 -ctv q8_0 -np 1 --no-repack`).

| Case | Prompt Workload | Peak RSS | Decode Median (min–max, stdev) | vs. Baseline |
| :--- | :--- | ---: | ---: | :---: |
| `3B_fresh_baseline` | Fresh technical | `2.275 GiB` | `37.94 tok/s` (`36.16–38.45`, σ=`0.92`) | `1.00×` |
| `3B_fresh_draft_1B` | Fresh technical | `3.195 GiB` (`+0.920`) | `21.16 tok/s` (`19.67–21.32`, σ=`0.70`) | **`0.56×`** *(slower)* |
| `3B_fresh_ngram` | Fresh technical | `2.284 GiB` (`+0.009`) | `30.87 tok/s` (`27.98–43.96`, σ=`7.89`) | `0.81×` *(peak `1.16×`)* |
| `3B_code_baseline` | Code editing | `2.298 GiB` | `33.15 tok/s` (`30.76–37.22`, σ=`3.01`) | `1.00×` |
| `3B_code_draft_1B` | Code editing | `3.226 GiB` (`+0.928`) | `22.45 tok/s` (`21.28–27.30`, σ=`2.84`) | **`0.68×`** *(slower)* |
| **`3B_code_ngram`** | Code editing | **`2.305 GiB`** (`+0.007`) | **`35.35 tok/s`** (`34.42–47.25`, σ=`5.44`) | **`1.07×`** *(peak `1.43×`)* |
| `8B_code_baseline` | Code editing (`64` tok) | `4.816 GiB` | `16.04 tok/s` (`15.12–18.25`, σ=`1.53`) | `1.00×` |
| **`8B_code_ngram`** | Code editing (`64` tok) | **`4.826 GiB`** (`+0.010`) | **`17.05 tok/s`** (`8.84–20.00`, σ=`4.54`) | **`1.06×`** *(peak `1.25×`)* |

## 3. Controlled 5-Run N-Gram Strategy Sweep (`Llama 3.2 3B`, Code Editing)

Source: [snapdragon_x_plus_phase2_e2e.json](results/snapdragon_x_plus_phase2_e2e.json) (`1` warm-up + `5` measured runs, `128` output tokens, `-t 6 -c 4096 -fa on -ctk q8_0 -ctv q8_0 -np 1 --no-repack`).

| Strategy | Peak RSS | TTFT Median | Draft Acceptance | Decode Median (min–max, stdev) | vs. `none` |
| :--- | ---: | ---: | :---: | ---: | :---: |
| `3B_code_none` | `2.298 GiB` | `2,019.2 ms` | n/a | `37.63 tok/s` (`31.67–37.66`, σ=`2.66`) | `1.00×` |
| `3B_code_ngram_cache` | `2.306 GiB` (`+0.008`) | `2,413.4 ms` | `111/120` (`92.5%`) | `43.18 tok/s` (`35.47–48.10`, σ=`5.40`) | **`1.15×`** *(peak `1.28×`)* |
| **`3B_code_ngram_mod`** | `2.372 GiB` (`+0.074`) | **`2,043.2 ms`** | **`115/115` (`100%`)** | **`48.42 tok/s`** (`41.78–60.48`, σ=`9.16`) | **`1.29×`** *(peak **`1.61×`**)* |
| `3B_code_ngram_simple` | `2.299 GiB` (`+0.001`) | `2,543.2 ms` | *(not emitted)* | `36.24 tok/s` (`33.28–37.26`, σ=`1.93`) | `0.96×` |

**Honest takeaway**:
- **Separate CPU draft models (`Llama 1B` → `3B`) regressed (`0.56–0.68×`)** and added `+0.92 GiB` RSS due to unified memory-bus contention.
- **Zero/low-RAM `ngram-mod` outperformed all other strategies** on code editing: **`1.29×` median (`48.42 tok/s`), `1.61×` peak (`60.48 tok/s`)**, `100%` draft acceptance (`115/115`), flat TTFT (`+24 ms`), and only **`+76 MiB` RSS**.
- Fresh, non-repetitive prose should keep `--spec-type none`. Reaching the Phase 2 roadmap gate (`>= 2.5–4.24×`) requires fused/MTP/`SubTernary` graph speculation.

## 4. KV-Cache Quantization & Lossless Slot Persistence (`Llama 3.2 3B`, `~3,944`–`3,992` Tokens)

Direct `llama-server` cold-prefill → save → `KvSessionStore` `byte_shuffle(2)+zlib(L6)` → cold-restart restore → 3-needle recall:

| KV Type | Raw Slot `.bin` | `.nkv` Size | DEFLATE Ratio | Disk Saved vs. `q8_0` | Save / Decompress | Cold → Warm (Query Speedup) | Peak RSS | Recall |
| :--- | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |
| `q8_0` *(prev run)* | `229.64 MiB` | `221.60 MiB` | `1.036×` *(s1: `1.034×`)* | baseline | `7.62 s` / `1.64 s` | `51.0 s` → `5.08 s` (**`10.04×`**) | — | **`3/3`** |
| `q8_0` *(E2E run)* | `229.64 MiB` | `221.60 MiB` | `1.036×` | baseline | `7.48 s` / `1.48 s` | `52.1 s` → `5.04 s` (**`10.34×`**) | `2.266 GiB` | **`3/3`** |
| **`q4_0` *(E2E run)*** | **`121.60 MiB`** | **`112.99 MiB`** | **`1.076×`** | **`-49.0%` `.nkv`** (`1.961×`) | **`4.37 s` / `0.78 s`** | `47.1 s` → `4.90 s` (**`9.61×`**) | **`2.157 GiB`** | **`3/3`** |

**Honest takeaway**: Combining `-ctk q4_0 -ctv q4_0` with `.nkv` cuts on-disk session size nearly in half (`221.60` → **`112.99 MiB`**, `-49.0%`), trims process RSS by `0.109 GiB`, halves compress/decompress time, and retains **`3/3` recall** with **`9.61×`** resume speedup. Plain lossless DEFLATE alone barely compresses already-quantized KV (`1.036–1.076×`) because quantized weights are high-entropy — reaching **`5–20×`** requires in-engine transform coding (`kvtc` PCA + quantization).

## 5. Synthetic `kvtc` Transform-Coded Tensor Eval (`(2048, 128)` float32, Rank `12`)

*Synthetic tensor-level validation — distinct from live `llama-server` `.bin` slot files above.*

| `rank_ratio` | Quant Bits | Compression Ratio | MSE | Cosine Similarity |
| ---: | ---: | ---: | ---: | ---: |
| `0.25` | `8`-bit | **`31.17×`** | `0.002055` | **`0.99992`** |
| `0.25` | `4`-bit | **`50.45×`** | `1.250078` | `0.95465` |
| `0.125` | `4`-bit | **`64.99×`** | `0.524815` | `0.98019` |

*Back to [Cross-Size Benchmark Index](../BENCHMARKS.md) · See [Phase 2 Report](../PHASE2_REPORT.md).*
