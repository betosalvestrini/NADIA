# N.A.D.I.A. — Phase 2 Report

**Date:** 2026-12-26  
**Phase 2 Verdict:** **`PARTIAL` — `INTEGRATED` & `HARDWARE_VALIDATED` on Windows 11 ARM64 (`15.60 GiB` Snapdragon X Plus)**  
**Phase 2 Full Validation Gate:** **`OPEN`** (requires native `SubTernary` / `openset-llm` MTP heads for `>= 2.5–4.24×` speedup and in-engine `kvtc` / `quant.cpp` hooks for `5–20×` compression on real KV slot files)  
**Phase 1 Physical 4 GB Acceptance:** **`PENDING`** (separate milestone: physical 4 GB Linux 30-min soak test)  
**Test Suite Across All 7 Repos:** `0` lint errors, **`67/67` unit & integration tests passing**  
**Benchmark Commit / Power Scheme:** `6c8b8f0` / Windows `Balanced` (`381b4222-f694-41f0-9685-ff5bb260df2e`)

---

## 1. Executive Summary & Phase 2 Gate Scorecard

Phase 2 delivers **real speculative decoding wiring**, **lossless byte-shuffled KV session persistence across full cold server restarts**, **gateway `/nadia/sessions` endpoints + `nadia sessions list` CLI**, **tight-RAM speculation safety fallbacks**, and a **synthetic `kvtc` PCA + int4/int8 tensor codec** across `nadia-compute`, `nadia-memory`, and `NADIA`.

| Phase 2 Deliverable / Roadmap Gate | Status | Measured Evidence |
| :--- | :---: | :--- |
| Real `llama.cpp` speculative CLI wiring & tight-RAM fallback | **PASS** | `nadia-compute` `004ac9f`, `NADIA` `6c8b8f0` (`draft-simple`, `ngram-cache`, `ngram-mod`, `ngram-simple`, `draft-mtp`) |
| Live gateway E2E KV session save → list → cold restart → restore → recall | **PASS** | **`8.38×` query speedup** (`5.30×` incl. restore API), `3/3` recall, raw `.bin` removed |
| Controlled 5-run speculative sweep (`3B`, `1B→3B`, `8B`, `ngram-*`) | **PASS** *(measured)* | **`ngram-mod` `1.29×` med / `1.61×` peak** (`48.42` / `60.48 tok/s`); draft `1B→3B` regressed (`0.56–0.68×`) |
| KV quantization disk reduction (`q4_0` vs `q8_0` slot `.bin` → `.nkv`) | **PASS** *(measured)* | **`-49.0%` `.nkv` size** (`221.60` → `112.99 MiB`), **`-0.109 GiB` RSS**, **`3/3` recall** |
| Transform-coded `kvtc` PCA + int4/int8 codec (`nadia-memory`) | **PARTIAL** | **`31.17–64.99×`** (`cos >= 0.955`) on **synthetic** float32 tensors; not yet wired inside `llama-server` |
| Hypothesis Gate: `>= 2.5–4.24×` speculative decode speedup | **OPEN** | Current CPU ceiling is `1.29×` med / `1.61×` peak (`ngram-mod`); requires native `SubTernary` / MTP |
| Hypothesis Gate: `5–20×` compression on real saved KV slots | **OPEN** | Current live ceiling is `1.96×` (`q4_0` + `.nkv` vs `q8_0`); DEFLATE on quantized slots is `1.036–1.076×` |

**Raw Evidence & Reproducible Scripts (Schema v1.0)**:
- [benchmarks/run_phase2.py](../benchmarks/run_phase2.py) → [docs/benchmarks/results/snapdragon_x_plus_phase2.json](benchmarks/results/snapdragon_x_plus_phase2.json)
- [benchmarks/run_phase2_e2e.py](../benchmarks/run_phase2_e2e.py) → [docs/benchmarks/results/snapdragon_x_plus_phase2_e2e.json](benchmarks/results/snapdragon_x_plus_phase2_e2e.json)
- Per-phase summary: [docs/benchmarks/phase2.md](benchmarks/phase2.md)

**Units**: `GiB` = binary gibibytes (`1024³` bytes), `MiB` = binary mebibytes (`1024²` bytes). Memory values are peak process-tree RSS unless explicitly labeled system-wide RAM.

---

## 2. Live End-to-End NADIA Gateway Verification (`nadia serve` + `/nadia/sessions`)

The live orchestrator workflow exercised every Phase 2 integration seam across two completely separate `nadia serve` processes on the same ports (`18085` gateway / `18185` upstream `llama-server`):

```text
nadia serve llama-3.2-3b-q4 --spec-type ngram-cache --repack off --host 127.0.0.1 --port 18085 --backend-port 18185
```

| Workflow Step | Measured Result | Details |
| :--- | ---: | :--- |
| Server #1 cold ready (`GET /health`) | `8.30 s` | Includes FastAPI + `llama-server` startup |
| Cold `3,944`-token 3-needle prefill (`POST /v1/chat/completions`) | **`45,887.1 ms`** | `87.77 tok/s` pp; tree RSS `2.415 GiB` (`2.325 GiB` backend + `70.66 MiB` gw) |
| Save session (`POST /nadia/sessions/p2-e2e/save`) | `9,320.7 ms` | `compress_ms = 7,655.86 ms`; `229.64 MiB` `.bin` → `221.60 MiB` `.nkv` (`1.036×`) |
| Raw `.bin` cleanup & `GET /nadia/sessions` | **PASS** | `raw_bin_removed = true`; `session_listed = true` (`count = 1`) |
| Server #2 cold restart ready (same ports) | `8.32 s` | Full process-tree kill & relaunch |
| Restore session (`POST /nadia/sessions/p2-e2e/restore`) | `3,173.2 ms` | `decompress_ms = 1,493.26 ms`; SHA-256 verified before upload |
| Warm recall query (`POST /v1/chat/completions`) | **`5,477.4 ms`** | Tree RSS `2.373 GiB` (`2.282 GiB` backend + `72.70 MiB` gw); `warm_tg_tok_s = 12.07` |
| **Speedup (warm query vs. cold prefill)** | **`8.38×`** | **`5.30×` end-to-end** when counting the `3.17 s` restore API call |
| **3-needle recall accuracy after restart** | **`3/3`** | `ZEBRA-7491-DELTA`, `49283`, `142.7 ms` exact match |

*Note on telemetry*: `GET /nadia/telemetry` reported `gateway_rss_mb = 70.66–72.70`, `swap_pressure_warning = false`, and `system_available_ram_gb = 6.57–6.66`. `telemetry_cold.last_tok_s` (`0.18`) and `telemetry_warm.last_tok_s` (`8.11`) reflect end-to-end request wall-time division (prefill-dominated on the 8-token cold request); actual decode throughput is measured directly via `llama-server` streaming `timings` in Section 3.

---

## 3. Speculative Decoding Benchmarks (`1` Warm-Up + `5` Measured Runs)

All runs executed on `ggml-org/llama.cpp b13721` (CPU ARM64, `-t 6 -c 4096 -fa on -ctk q8_0 -ctv q8_0 -np 1 --no-repack`, SHA-256 verified GGUFs).

### 3.1 Cross-Model & Draft-Model Comparison (`snapdragon_x_plus_phase2.json`)

| Case | Prompt | Peak RSS | Decode Median (min–max, σ) | vs. Baseline |
| :--- | :--- | ---: | ---: | :---: |
| `3B_fresh_baseline` | Fresh prose | `2.275 GiB` | `37.94 tok/s` (`36.16–38.45`, σ=`0.92`) | `1.00×` |
| `3B_fresh_draft_1B` | Fresh prose | `3.195 GiB` (`+0.920`) | `21.16 tok/s` (`19.67–21.32`, σ=`0.70`) | **`0.56×`** |
| `3B_fresh_ngram` | Fresh prose | `2.284 GiB` (`+0.009`) | `30.87 tok/s` (`27.98–43.96`, σ=`7.89`) | `0.81×` *(peak `1.16×`)* |
| `3B_code_baseline` | Code editing | `2.298 GiB` | `33.15 tok/s` (`30.76–37.22`, σ=`3.01`) | `1.00×` |
| `3B_code_draft_1B` | Code editing | `3.226 GiB` (`+0.928`) | `22.45 tok/s` (`21.28–27.30`, σ=`2.84`) | **`0.68×`** |
| `3B_code_ngram` | Code editing | `2.305 GiB` (`+0.007`) | `35.35 tok/s` (`34.42–47.25`, σ=`5.44`) | **`1.07×`** *(peak `1.43×`)* |
| `8B_code_baseline` | Code (`64` tok) | `4.816 GiB` | `16.04 tok/s` (`15.12–18.25`, σ=`1.53`) | `1.00×` |
| `8B_code_ngram` | Code (`64` tok) | `4.826 GiB` (`+0.010`) | `17.05 tok/s` (`8.84–20.00`, σ=`4.54`) | **`1.06×`** *(peak `1.25×`)* |

### 3.2 N-Gram Strategy Sweep (`Llama 3.2 3B`, Code Editing — `snapdragon_x_plus_phase2_e2e.json`)

| Strategy | Peak RSS | TTFT Median | Draft Accepted | Decode Median (min–max, σ) | vs. `none` |
| :--- | ---: | ---: | :---: | ---: | :---: |
| `3B_code_none` | `2.298 GiB` | `2,019.2 ms` | n/a | `37.63 tok/s` (`31.67–37.66`, σ=`2.66`) | `1.00×` |
| `3B_code_ngram_cache` | `2.306 GiB` (`+0.008`) | `2,413.4 ms` | `111/120` (`92.5%`) | `43.18 tok/s` (`35.47–48.10`, σ=`5.40`) | **`1.15×`** *(peak `1.28×`)* |
| **`3B_code_ngram_mod`** | `2.372 GiB` (`+0.074`) | **`2,043.2 ms`** | **`115/115` (`100%`)** | **`48.42 tok/s`** (`41.78–60.48`, σ=`9.16`) | **`1.29×`** *(peak **`1.61×`**)* |
| `3B_code_ngram_simple` | `2.299 GiB` (`+0.001`) | `2,543.2 ms` | *(not emitted)* | `36.24 tok/s` (`33.28–37.26`, σ=`1.93`) | `0.96×` |

**Key architectural findings**:
1. **Why CPU draft-model speculation (`Llama 1B` → `3B`) regressed (`0.56–0.68×`)**: Even with `73–93%` draft acceptance, a separate `0.75 GiB` draft model on the same memory-bandwidth-bound CPU fights the target model for RAM bus bandwidth and adds **`+0.92 GiB` RSS**.
2. **Why `ngram-mod` is the clear winner on code editing**: Zero draft-model RAM contention, `100%` acceptance (`115/115`) on structured edits, virtually flat TTFT (`+24 ms`), only `+0.074 GiB` RSS, and **`48.42 tok/s` median (`60.48 tok/s` peak)**.
3. **Workload policy**: Default to `--spec-type none` for fresh prose (`ngram-cache` dropped fresh median `37.94` → `30.87 tok/s`), and enable `--spec-type ngram-mod` (or `ngram-cache`) for code-editing, RAG-copying, and repetitive extraction workflows.

---

## 4. KV-Cache Persistence, `q4_0` vs `q8_0` Disk Reduction & Synthetic `kvtc`

### 4.1 Live `llama-server` Slot Files (`.bin` → Lossless `.nkv`, `~3,944`–`3,992` Tokens)

| KV Cache Config | Raw Slot `.bin` | `.nkv` Size | DEFLATE Ratio | Disk Saved vs. `q8_0` | Save / Decompress | Cold → Warm (Query Speedup) | Peak RSS | Recall |
| :--- | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |
| `q8_0` (`phase2.json`) | `229.64 MiB` | `221.60 MiB` | `1.036×` | baseline | `7.62 s` / `1.64 s` | `51.0 s` → `5.08 s` (**`10.04×`**) | — | **`3/3`** |
| `q8_0` (`phase2_e2e.json`) | `229.64 MiB` | `221.60 MiB` | `1.036×` | baseline | `7.48 s` / `1.48 s` | `52.1 s` → `5.04 s` (**`10.34×`**) | `2.266 GiB` | **`3/3`** |
| **`q4_0` (`phase2_e2e.json`)** | **`121.60 MiB`** | **`112.99 MiB`** | **`1.076×`** | **`-49.0%` `.nkv`** (`1.961×`) | **`4.37 s` / `0.78 s`** | `47.1 s` → `4.90 s` (**`9.61×`**) | **`2.157 GiB`** | **`3/3`** |

**Honest takeaway**: Lossless `byte_shuffle(2) + zlib` achieves only `1.036–1.076×` on already-quantized slots because quantized weights carry high entropy. Pairing **`-ctk q4_0 -ctv q4_0`** with `.nkv` produces a real **`49.0%` on-disk reduction (`221.60` → `112.99 MiB`)**, cuts RSS by `0.109 GiB`, halves save/restore CPU time, and keeps **`3/3` recall** intact.

### 4.2 Synthetic `kvtc` Transform-Coded Tensor Eval (NOT Live Slot Files)

Evaluated separately on a synthetic low-rank `(2048, 128)` `float32` tensor (rank `12`, `1 MiB` raw):

| `rank_ratio` | Quant Bits | Compression Ratio | MSE | Cosine Similarity |
| ---: | ---: | ---: | ---: | ---: |
| `0.25` | `8`-bit | **`31.17×`** | `0.002055` | **`0.99992`** |
| `0.25` | `4`-bit | **`50.45×`** | `1.250078` | `0.95465` |
| `0.125` | `4`-bit | **`64.99×`** | `0.524815` | `0.98019` |

---

## 5. Strictly Scoped Comparison vs. Phase 1.5 & Ollama `v0.40.26` (`Llama 3.2 3B`)

All rows use the **identical GGUF SHA-256 (`6c1a2b41…`)** on the same Snapdragon X Plus host (`1` warm-up + `5` measured runs). Prompt workloads differ between fresh prose and code editing, so each is labeled explicitly:

| Configuration | Workload | Peak RSS | Decode Median | 4K Restart Resume |
| :--- | :--- | ---: | ---: | :---: |
| Ollama `v0.40.26` (`num_ctx=4096`, Phase 1.5) | Fresh prose | `2.588 GiB` | `22.01 tok/s` (`21.64–23.30`) | *(not persisted)* |
| NADIA Phase 1.5 (`A4_add_norepack`, `-t 6`, `q8_0`) | Fresh prose | **`2.275 GiB`** | `34.96 tok/s` (`34.91–35.09`) | *(cold prefill ~`51 s`)* |
| NADIA Phase 2 (`ngram-cache`, `q8_0`, gateway) | 4K doc resume | `2.373 GiB` *(incl. gw)* | — | **`5.48 s` (`8.38×` query / `5.30×` w/ restore, `3/3`)** |
| NADIA Phase 2 (`ngram-mod`, `q8_0`) | Code editing | `2.372 GiB` | **`48.42 tok/s`** (`41.78–60.48`) | — |
| NADIA Phase 2 (`q4_0` KV + `.nkv`) | 4K doc resume | **`2.157 GiB`** | — | **`4.90 s` (`9.61×`, `112.99 MiB`, `3/3`)** |

*Note*: On `ngram-mod` code editing vs. Ollama fresh prose, workload differs (structured edit vs. fresh generation); the fair apples-to-apples fresh-prose baseline remains **`34.96` vs `22.01 tok/s`** (`1.59×`), while `ngram-mod` adds **`1.29×` median (`1.61×` peak)** specifically over its own matched code-editing baseline (`37.63 tok/s`).

---

## 6. Transparent Limitations & Next Steps

### Honest Limitations
- **Phase 2 full gate remains `OPEN`**:
  - `>= 2.5–4.24×` speculative speedup is **not** achieved with separate CPU draft models or n-gram lookup alone; it requires native fused **`SubTernary`** execution or native **`openset-llm` MTP** heads.
  - `5–20×` compression on **real saved slot files** is **not** achieved by lossless DEFLATE (`1.036–1.076×`) or `q4_0` KV (`1.96×`); it requires in-engine **`kvtc` / `quant.cpp`** transform coding over raw `f16` KV tensors before quantization.
- **No physical 4 GB Linux soak yet**: Phase 1 `ACCEPTANCE_PASSED` remains a separate pending hardware milestone.
- **No live image OCR or voice STT/TTS yet**: Both are Phase 4 scope (`nadia-vision` = text-index retrieval; `nadia-voice` = contracts + Gate 6 evaluator).
- **Gateway save latency**: Compressing `229.64 MiB` synchronously in Python `zlib` takes `~7.66 s` (`4.37 s` for `q4_0`); `zstd` or a lower `zlib` level (`L1–L3`) can shrink save overhead materially.

### Recommended Next Options
1. **Quick Phase 2 polish**: Expose `--spec-type ngram-mod` as the recommended code-editing preset in `AGENTS.md`/skills and allow configurable `-ctk/-ctv q4_0` opt-in in `nadia serve` (verified `49%` disk cut + `3/3` recall).
2. **Proceed to Phase 3 (Generic MoE Streaming & Chipset Offload)**: Implement live `ClassLRU` hot-expert hit-rate telemetry, OpenCL/NPU prefill offload policies, and SATA/HDD throttling to run `Qwen3 30B-A3B` or `Gemma 4 26B A4B` on this `15.60 GiB` laptop.
3. **Close Phase 2 full gate (when native repos are built)**: Integrate native `SubTernary` / `openset-llm` MTP and in-engine `kvtc` hooks directly against `benchmarks/run_phase2_e2e.py`.
