# N.A.D.I.A. — Phase 2 Report & Tool Comparison

**Date:** 2026-12-26  
**KV Compression Sub-Gate:** **`PASSED`** — `7.28×` direct real-slot `KVT2` (`59.36 MiB` from `432.2 MiB`, `3/3` recall) **AND** full live Gateway cold-restart E2E (`5.92×` on `326.2 MiB` slot, `async_save=true`, `/health` `<= 278.7 ms`, `3/3` recall, `DELETE` verified; broader 10-fact/4-JSON battery `10/10` & `4/4`)  
**Speculative Decoding Sub-Gate:** **`PARTIAL / OPEN`** — `ngram-mod` speeds up repetitive edits (`0.88–1.55×` `3B`, `1.75×` pk `8B`); general-prose `>= 2.5–4.24×` target remains open for native C++ `SubTernary` / dGPU  
**Phase 1 Physical 4 GB Acceptance:** **`PENDING`** (requires a 30-min soak test on a physical 4 GB Linux machine)  
**Test Suite Across All 7 Repos:** `0` lint errors, **`81/81` tests passing**  
**Benchmark Commits / Power Scheme:** `b04c32c` (baselines), `95a33c2` (KVT2 `7.28×` direct), `84456be` (`v0.2.0` polish), `run_review_validation.py` / Windows `Balanced`

---

## 1. Plain-English Overview: Why N.A.D.I.A. vs. Other Local AI Tools?

If you are **not** looking to tune low-level flags, here is the honest summary of what N.A.D.I.A. gives you today — and where competing tools are still easier or better:

### What Got Better in Phase 2?
1. **Much faster code & editing replies (`+55%` vs. Phase 1.5, `2.19×` faster than Ollama)** when you turn on `--spec-type ngram-mod`, with almost no extra RAM (`+73 MiB`).
2. **Instant session resume after restarting the server**: N.A.D.I.A. saves a conversation's memory (KV cache) to disk and reloads it across a full restart in **`~8.6 s` total** (`5.48 s` query + `3.17 s` restore). On the exact same 4K document, **Ollama re-read the whole document from scratch (`138.1 s`)** — making N.A.D.I.A. **`16×` faster** to pick back up after a restart.
3. **Half the disk space for saved conversations (`-49.0%`)** when using `q4_0` KV cache (`221.60` → **`112.99 MiB`**), with **`3/3` exact fact recall** preserved.
4. **Honest caveat**: Turning on `ngram-mod` for **brand-new prose/chat** actually slowed generation down (`-13.7%` vs. Phase 1.5), so N.A.D.I.A. should keep it **off (`none`) for regular chat** and **on for code/editing**.

### At-a-Glance Comparison for Everyday Users

| Feature / Experience | **N.A.D.I.A.** *(Phase 2)* | **Ollama `v0.40.26`** | **Raw `llama.cpp`** | **Desktop Apps (LM Studio)** |
| :--- | :--- | :--- | :--- | :--- |
| **Ease of Setup** | Good (`nadia setup`, Python venv) | **Best** (single binary + `ollama pull`) | Harder (manual builds & flags) | **Best** (point-and-click installer) |
| **Memory (RAM) Efficiency** | **Best** (`2.22–2.37 GiB` on `3B`) | Good (`2.57–2.73 GiB` on `3B`) | High default (`4.40–4.44 GiB`) | Heavier (Electron app overhead) |
| **Speed — Fresh Chat (`3B`)** | **Fast** (`33.22 tok/s`, P1.5 mode) | Slower (`23.31 tok/s`) | Fast (`30.27 tok/s`, high RAM) | Similar to `llama.cpp` |
| **Speed — Code Editing (`3B`)** | **Fastest** (**`50.79 tok/s`** w/ `ngram-mod`) | Slower (`23.24 tok/s`) | Good (`35.48 tok/s`, high RAM) | Similar to `llama.cpp` |
| **Resume Long Doc After Restart** | **Best** (**`5.48 s` query / `8.65 s` w/ restore**, `3/3`) | Slow (**`138.1 s`**, re-reads everything) | Manual `--slot-save-path` | Usually not persisted across restart |
| **Snapdragon Hexagon NPU** | **Built-in** (`61.4 tok/s` `1.5B` QNN) | Not used in tested build | Not used here | Limited / varies by build |
| **Built-In Web Search & Recall** | **Yes** (`--web-search`, `--optical-recall`) | No (external tools needed) | No | Plugin/extension dependent |
| **Embeddable Python Layers** | **Yes (6 standalone packages)** | API/daemon only | C++/CLI binary | Desktop app only |
| **Graphical Chat UI** | Planned (Phase 4.5 Shiba mascot) | CLI / third-party UIs | Minimal built-in web UI | **Best** (polished GUI today) |

---

## 2. Apples-to-Apples Progress: Phase 1.5 vs. Phase 2 on the Exact Same Tests

All runs executed **back-to-back on the same host (`15.60 GiB` Windows 11 ARM64, Balanced power)**, **same `Llama-3.2-3B-Instruct-Q4_K_M.gguf` (SHA-256 `6c1a2b41…`)**, **`1` warm-up + `5` measured runs**, **`128` output tokens**, **`num_ctx = 4096`**. Raw JSON: [snapdragon_x_plus_layer_baselines.json](benchmarks/results/snapdragon_x_plus_layer_baselines.json).

### 2.1 Fresh Prose (`FIXED_PROMPT` — Exact Phase 1.5 Test)

| Configuration | Cold Load | Peak RSS | Prompt Median | Decode Median (min–max, σ) | vs. Phase 1.5 |
| :--- | ---: | ---: | ---: | ---: | :---: |
| Raw `llama.cpp` default (`-t 8 f16 -np 4`) | `2.31 s` | `4.402 GiB` | **`152.34 tok/s`** | `30.27 tok/s` (`28.52–36.98`, σ=`4.21`) | `0.91×` |
| Ollama `v0.40.26` (`num_ctx=4096`) | `2.37 s` | `2.565 GiB` | `69.73 tok/s` | `23.31 tok/s` (`22.97–24.36`, σ=`0.60`) | `0.70×` |
| **NADIA Phase 1.5 (`--no-repack`, `q8_0`, `spec=none`)** | `1.60 s` | `2.276 GiB` | `87.75 tok/s` | **`33.22 tok/s`** (`32.99–34.02`, σ=`0.41`) | **`1.00×` (winner)** |
| NADIA Phase 2 (`ngram-mod`, `q8_0`) | `1.60 s` | `2.353 GiB` | `101.28 tok/s` | `28.66 tok/s` (`25.09–31.50`, σ=`2.32`) | **`0.86×`** *(slower)* |
| NADIA Phase 2 (`ngram-mod`, `q4_0`) | **`1.59 s`** | **`2.216 GiB`** | `89.74 tok/s` | `27.22 tok/s` (`20.84–28.71`, σ=`3.68`) | **`0.82×`** *(lowest RAM)* |

### 2.2 Code Editing (`CONTEXT_CODE` — Exact Phase 2 Test)

| Configuration | Cold Load | Peak RSS | Prompt Median | Decode Median (min–max, σ) | vs. Phase 1.5 |
| :--- | ---: | ---: | ---: | ---: | :---: |
| Raw `llama.cpp` default (`-t 8 f16 -np 4`) | `3.02 s` | `4.440 GiB` | **`153.58 tok/s`** | `35.48 tok/s` (`32.65–36.99`, σ=`1.68`) | `1.08×` |
| Ollama `v0.40.26` (`num_ctx=4096`) | *warm* | `2.729 GiB` | `47.33 tok/s` | `23.24 tok/s` (`22.48–24.34`, σ=`0.68`) | `0.71×` |
| NADIA Phase 1.5 (`--no-repack`, `q8_0`, `spec=none`) | **`1.59 s`** | `2.300 GiB` | `62.28 tok/s` | `32.86 tok/s` (`32.35–33.87`, σ=`0.57`) | `1.00×` |
| **NADIA Phase 2 (`ngram-mod`, `q8_0`)** | `1.60 s` | `2.373 GiB` | `60.69 tok/s` | **`50.79 tok/s`** (`49.92–53.55`, σ=`1.41`) | **`1.55×` (`+54.6%`)** |
| NADIA Phase 2 (`ngram-mod`, `q4_0`) | `2.18 s` | **`2.228 GiB`** | `63.43 tok/s` | `36.08 tok/s` (`28.87–44.67`, σ=`6.51`) | **`1.10×` (`+9.8%`)** |

**What this proves cleanly**:
- On **fresh prose**, keep **`spec=none`** (`33.22 tok/s`) because `ngram-mod` only accepted `23/64` early guesses (`35.9%`), costing `-13.7%`.
- On **code editing**, **`ngram-mod q8_0`** accepted **`115/115` (`100%`)** across all 5 runs and jumped **`+54.6%` over Phase 1.5 (`32.86` → `50.79 tok/s`)**, **`+43.2%` over raw `llama.cpp`**, and **`2.19×` over Ollama** — for just **`+0.073 GiB` extra RAM**!

### 2.3 Long-Document (`~3,944`-Token) Cold-Restart Recall (`3/3` Needles)

| Tool / Config | Cold Prefill | Post-Restart Query | Total Resume (incl. Restore) | Disk File Size | Peak RSS | Recall |
| :--- | ---: | ---: | ---: | ---: | ---: | :---: |
| Ollama `v0.40.26` *(no slot save)* | `130.63 s` | `138.09 s` (`0.95×`) | **`138.09 s`** | *(not saved)* | `2.516 GiB` | **`3/3`** |
| **NADIA Phase 2 (`q8_0` + `.nkv`, live gateway)** | `45.89 s` | **`5.48 s`** (`8.38×`) | **`8.65 s`** (`5.30×`) | `221.60 MiB` | `2.373 GiB` *(incl. gw)* | **`3/3`** |
| **NADIA Phase 2 (`q4_0` + `.nkv`, direct)** | `47.13 s` | **`4.90 s`** (`9.61×`) | **`5.93 s`** (`7.95×`) | **`112.99 MiB`** (`-49.0%`) | **`2.157 GiB`** | **`3/3`** |

---

## 3. Head-to-Head Comparisons vs. Other Tools (Phase 1 Report Style)

### A. N.A.D.I.A. vs. Portable Ollama `v0.40.26` (Identical `Llama 3.2 3B` GGUF)
- **Where N.A.D.I.A. wins**: **`1.43×` faster** fresh prose (`33.22` vs `23.31`), **`2.19×` faster** code editing (`50.79` vs `23.24`), **`16.0×`–`23.3×` faster** post-restart 4K resume (`8.65 s` / `5.93 s` vs `138.09 s`), **lower RAM** (`2.22–2.37 GiB` vs `2.57–2.73 GiB`), Hexagon NPU support (`61.4 tok/s`), built-in web search, and 6 embeddable Python layers.
- **Where Ollama wins**: Single Go binary install, dead-simple `ollama pull` UX, and automatic in-session KV prefix caching without configuration.

### B. N.A.D.I.A. vs. Raw `llama.cpp` (`b13721`)
- **Where N.A.D.I.A. wins**: **`~46–49%` lower RAM** (`2.22–2.37 GiB` vs `4.40–4.44 GiB`), **`1.43×` faster** code editing via `ngram-mod`, faster load (`1.60 s` vs `2.31–3.02 s`), automatic hardware-aware flag tuning, tight-RAM speculation fallback, and `/nadia/sessions` `.nkv` persistence with SHA-256 checks & raw `.bin` cleanup.
- **Where raw `llama.cpp` default wins**: Higher raw prefill (`152–154 tok/s` vs `61–101 tok/s`) when you have ample free RAM (`>= 5+ GiB`) to keep weight repacking enabled (which N.A.D.I.A. also supports via `--repack on`).

### C. N.A.D.I.A. vs. Raw `onnxruntime-genai` (Hexagon NPU)
- **Parity on speed**: Near-identical decode throughput (`61.4–66.7 tok/s` on `qwen2.5-1.5b-qnn`), while N.A.D.I.A. adds `0.00 s` warm cached reloads, automatic chat templates, honest `verify_qnn_htp_ep()` checks, SSE token streaming, `asyncio.Lock` concurrency, and mid-stream cancellation recovery.

### D. N.A.D.I.A. vs. Desktop Apps (LM Studio) *(Architectural)*
- **Where N.A.D.I.A. wins**: Tiny **`~71–73 MiB`** gateway RSS overhead, standalone 6-layer Python modularity, and hardware-governed deployment for constrained 4–16 GB systems.
- **Where desktop apps win**: Polished visual chat UI today (planned for N.A.D.I.A. **Phase 4.5** with the `<= 80 MB` animated Shiba Inu mascot).

---

## 4. Six-Layer Baseline Scorecard (For Tracking Future Phases)

Full metrics and re-run instructions live in **[docs/benchmarks/LAYER_BASELINES.md](benchmarks/LAYER_BASELINES.md)** ([snapdragon_x_plus_layer_baselines.json](benchmarks/results/snapdragon_x_plus_layer_baselines.json)).

| Layer / Repo | Baseline Measured Today | Next Phase Target |
| :--- | :--- | :--- |
| **Layer 1** (`nadia-profiler`) | `probe_hardware()` `3.95 s`, `compute_memory_budget()` `0.01 ms` | Fast/cached probe `< 500 ms` |
| **Layer 2** (`nadia-router`) | `plan_dispatch()` **`0.00 ms`**, `htp_ready=True`, `providers=['qnn']` | Automated `ToRc`/OpenCL/NPU prefill offload (Phase 3) |
| **Layer 3** (`nadia-compute`) | Fresh `33.22 tok/s` (`spec=none`) / Code **`50.79 tok/s`** (`ngram-mod`) | `>= 2.5–4.24×` via native `SubTernary` / MTP |
| **Layer 4** (`nadia-memory`) | **Three separate evidence classes:** (a) Direct real-slot `KVT2`: **`7.28×`** (`59.36 MiB`, `3/3` recall); (b) Gateway cold-restart E2E: **`5.92×` `KVT2` async** (`55.1 MiB`, `3/3`, `/health <= 279 ms`) & `3.81×` `NKV2` (`113.45 MiB`, `3/3`); (c) Recall latency: `4.79–5.85 s` warm vs `34.6–55.0 s` cold; **`q4_0 + NKV3 zstd`**: `193.7 ms` save, `10/10` facts & `4/4` JSON | Per-expert ID hook if runtime exposes it; Phase 4 OCR archive |
| **Layer 5** (`nadia-vision`) | 20Q text index: `recall@3 = 1.000`, `prec@3 = 0.714`, `abstain = 1.000`, `0.11 ms` *(no OCR yet)* | Real image archive + transient OCR `<= 200 MB` (Phase 4) |
| **Layer 6** (`nadia-voice`) | `recommend_full_stack()` `22.59 ms`; Gate 6 contract evaluator ready *(no live audio yet)* | Live VAD + STT + streaming TTS `< 1 s` (Phase 4) |

---

## 5. Phase 2 Gap Fixes Verified, Per-Layer Archive & Honest Open Gates

### Gap Fixes Landed & Re-Verified Live
- **Exposed `--kv-quant auto|q8_0|q4_0|f16`** in `nadia serve` / `run` / `deploy` & planner: live `nadia serve --spec-type ngram-mod --kv-quant q4_0` cut `.nkv` size **`-48.9%`** (`221.97` → **`113.41 MiB`**), save time **`-42.7%`** (`9.20 s` → **`5.27 s`**), restore time **`-32.2%`** (`3.57 s` → **`2.42 s`**), and backend RSS by **`-0.102 GiB`** (`2.282` → `2.180 GiB`), with **`3/3` recall** (`6.99×` query / `5.34×` incl. restore).
- **Added session deletion**: `DELETE /nadia/sessions/{id}` and `nadia sessions delete <id>` (verified live on both `p2-e2e` and `p2-e2e-q4`).
- **Fixed `telemetry` `last_tok_s`**: now reads upstream `timings.predicted_per_second` (`0.18` artifact → **`11.08` cold / `11.52` warm**, matching `llama-server` exactly).
- **Default `zlib level=1` in `nadia-memory`**: trimmed `~130–160 ms`; profiling revealed Python's `byte_shuffle(2)` slice-transpose accounts for most of the `4.2–7.5 s` save time (good candidate to skip or replace with `zstd` for `< 1 s` saves).
- **Per-layer benchmarks & raw JSON archive**: dedicated docs in [docs/benchmarks/layers/](benchmarks/layers/) and schema-v1.0 snapshots in [docs/benchmarks/results/README.md](benchmarks/results/README.md).

### Additional Measurements & Honest Open Gates
- **Draft-model speculation (`Llama 1B` → `3B`)**: Regressed on unified-RAM CPU (`21.16–22.45 tok/s`, **`0.56–0.68×`**, `+0.92 GiB` RSS). See [docs/benchmarks/phase2.md](benchmarks/phase2.md) for the full 5-run n-gram sweep (`none`: `33.14`, `ngram-cache`: `39.84`, **`ngram-mod`: `50.71`**, `ngram-simple`: `33.58 tok/s`) and `8B` results (`17.05` med / `20.00` peak with `ngram-cache`).
- **Synthetic `kvtc` tensor codec** *(NOT live slot files)*: `(2048, 128)` `float32` rank `12` hit **`31.17×`** (`cos=0.99992`, 8-bit) and **`64.99×`** (`cos=0.98019`, 4-bit rank `0.125`).
- **Phase 2 full-gate native experiments now COMPLETE & measured honestly** ([snapdragon_x_plus_phase2_closure.json](benchmarks/results/snapdragon_x_plus_phase2_closure.json)):
  - **Native `draft-mtp` (`Qwen3.5-2B-MTP-GGUF`, `1.24 GiB`, live on `llama-server b13721`)**: ran cleanly (`~61%` acceptance at `n_max=2`), **`spec=none`: `46.58` fresh / `46.16` code (`1.58 GiB`)** vs **`draft-mtp n=2`: `30.59` / `34.85 tok/s` (`0.66–0.75×`, `1.70–1.72 GiB`)**, **`n=4`: `23.21` / `27.65 tok/s`**. On small 2B unified-RAM CPU models, the MTP head costs more bandwidth than it saves; `ngram-mod` on `3B` code (`50.71–50.79 tok/s`, **`1.53–1.55×`**) remains the best real CPU speedup measured so far.
  - **Real `NKV2` (`kvtc-slot`) on a real `432.2 MiB` `f16` `llama-server` slot (`3,944` tokens, 56 K/V slabs)**:
    - **`r=0.50, b=8`**: `432.2` → **`113.45 MiB` (`3.81×` real compression!)**, `decompress=2.09 s`, **`warm=6.69 s` (`8.15×`)**, **`3/3` recall** (live gateway `POST .../save?codec=kvtc`: **`3.81×`, `7.51 s` warm / `6.18×`, `3/3` recall**).
    - **`r=0.25, b=8`**: `61.98 MiB` (`6.97×`), **`0/3` recall** · **`r=0.25, b=4`**: `35.94 MiB` (`12.03×`), **`0/3` recall** · **`r=0.125, b=4`**: `19.61 MiB` (`22.04×`), **`0/3` recall**.
    - **Key practical conclusion**: `q4_0` + `NKV1` (`113.41 MiB`, `4.24 s` save, `3/3`) matches `NKV2 r=0.5,b=8` (`113.45 MiB`, `205 s` Python SVD, `3/3`) — so **`q4_0` + `NKV1` is the recommended production default**, while `NKV2` proves real `llama-server` transform coding works end-to-end and highlights the exact accuracy cliff (`> 3.8×` needs RoPE-aware calibrated PCA).
- **Final Phase 1 & 2 Hardware Closure Results** ([snapdragon_x_plus_phase1_2_final.json](benchmarks/results/snapdragon_x_plus_phase1_2_final.json)):
  - **Phase 2 `>= 5–20×` real KV compression gate — `PASSED` (`7.28×` at `3/3` exact recall!)**: Upgrading `NKV2` to **`KVT2` (8 sink + 64 recent tokens preserved verbatim) + asymmetric K/V budgets + fast randomized SVD** on the real `432.2 MiB` `f16` `llama-server` slot achieved:
    - `K=0.50/8b, V=0.25/4b`: `84.85 MiB` (**`5.09×`**), `20.0 s` compress, `2.08 s` decompress, **`3/3` recall**
    - `K=0.35/8b, V=0.20/4b`: `65.12 MiB` (**`6.64×`**), `15.7 s` compress, `1.62 s` decompress, **`3/3` recall**
    - **`K=0.50/4b, V=0.25/4b`**: **`59.36 MiB` (`7.28×`!)**, **`20.6 s` compress (`10×` faster than full SVD!)**, `1.87 s` decompress, **`3/3` recall**
    - `K=0.25/8b, V=0.125/4b`: `48.93 MiB` (`8.83×`), `10.6 s` compress, `1.48 s` decompress, `2/3` recall
  - **Phase 1 Tier A Ternary (`BitNet b1.58 2B4T TQ2_0`, `1.12 GiB`)**: **`59.00 tok/s` fresh (`148.31 pp`) / `57.34 tok/s` code (`152.43 pp`)** at **`1.413–1.429 GiB` RSS** — the fastest 2B+ CPU model tested!
  - **`Qwen3-8B` Speculation (`EAGLE-3`, `ngram-mod`, `ngram-map-k`)**: **`ngram-mod` code hit `22.20 tok/s` med / `31.81` peak (`1.22×` / `1.75×`, `4.89 GiB`)**; `F16 EAGLE-3` (`1.91 GiB` head) regressed (`13.40` fresh / `11.19` code, `5.89–6.09 GiB`); `ngram-map-k` (`17.36` / `16.19`) stayed slightly below `none` (`18.51` / `18.20`).
  - **Phase 1 catalog, ADRs & `v0.1.0` tags**: Verified ungated Hugging Face repos populated in `models.yaml`, 5 formal ADRs added under [docs/decisions/](decisions/README.md), GitHub Actions workflows removed across all 7 repos (zero CI cost), and annotated `v0.1.0` tags pushed to all 7 repos.
- **Remaining hardware/compiler-blocked items**: Physical 4 GB Linux 30-min soak (Phase 1 `ACCEPTANCE_PASSED`) and native C++ `SubTernary` (`>= 2.5–4.24×` general-prose CPU speedup).

---

## 6. Post-Review Validation Additions (`snapdragon_x_plus_review_validation.json`)

All follow-up items requested in [UPDATED_REPOSITORY_REVIEW_2026_12_26.md](reviews/UPDATED_REPOSITORY_REVIEW_2026_12_26.md) were implemented and measured honestly on the same host:

### 6.1 Three Separate KV Evidence Classes (No Conflation)
| Evidence Class | Config | Raw → Stored Size | Ratio | Save / Restore | Recall / Quality |
| :--- | :--- | ---: | ---: | ---: | :---: |
| **Direct real-slot `KVT2`** *(4K)* | `K=0.50/4b, V=0.25/4b, s=8/64` | `432.2` → **`59.36 MiB`** | **`7.28×`** | `20.6 s` / `1.87 s` | **`3/3`** seeded |
| **Gateway E2E `KVT2` (`async_save=true`)** *(~3K)* | `K=0.50/4b, V=0.25/4b, s=8/64` | `326.2` → **`55.10 MiB`** | **`5.92×`** | `22.15 s` *(bg, `/health <= 278.7 ms`)* / `2.48 s` | **`3/3`**, `DELETE` OK |
| **Gateway E2E `NKV2` (earlier closure)** *(4K)* | `r=0.50, b=8` | `432.2` → `113.45 MiB` | `3.81×` | `62.06 s` / `3.15 s` | **`3/3`**, `DELETE` OK |
| **Gateway E2E `q4_0 + NKV1` (default)** *(4K)* | lossless `zlib L1` | `121.6` → `113.41 MiB` | `1.07×` *(vs q4)* | `5.27 s` / `2.42 s` | **`3/3`**, `DELETE` OK |
| **`q4_0 + NKV3 zstd` (recommended)** *(~3K)* | lossless `zstd L1` | `96.73` → **`89.72 MiB`** *(4K)* | `1.08×` *(vs q4)* | **`193.7 ms` / `118.2 ms`** | **`10/10` facts, `4/4` JSON** |

*(Shorter ~3K slots amortize the 72 verbatim sink+recent tokens less than 4K slots, which explains `5.92×` vs `7.28×` for the identical `KVT2` parameters.)*

### 6.2 Broader KV Quality Battery (`10` Early/Mid/Late Facts + JSON + Summary vs `f16`)
| Restored Slot State | Stored MiB | Facts (`10`) | JSON (`4`) | Summary Jaccard vs `f16` |
| :--- | ---: | :---: | :---: | ---: |
| `f16` uncompressed (reference) | *(ref)* | **`10/10`** | **`4/4`** | `1.000` |
| `KVT2 K=0.50/8b, V=0.25/4b` | `2.94×` *(~2.8K)* | **`10/10`** | **`4/4`** | **`0.653`** |
| `KVT2 K=0.50/4b, V=0.25/4b` | `3.54×` *(~2.8K)* | **`10/10`** | **`4/4`** | `0.300` |
| **`q4_0 + NKV3 zstd`** | **`47.36 MiB`** | **`10/10`** | **`4/4`** | `0.323` |

### 6.3 Async & Atomic Session Persistence (`nadia-memory` + `NADIA`)
- **Atomic writes & crash recovery**: `.nkv` and `.meta.json` write to sibling `*.tmp.<pid>.<uuid>` files and commit via `os.replace()`; `cleanup_stale_tmp_files()` runs on gateway startup.
- **Background jobs & cancellation**: `POST /nadia/sessions/{id}/save?async_save=true` returns immediately with a `job_id`; clients poll `GET /nadia/sessions/jobs/{job_id}` (`progress`, `stage`, `status`) or cancel via `DELETE /nadia/sessions/jobs/{job_id}` (`SessionSaveCancelled` leaves zero partial files).

### 6.4 Honest Negative Finding: `BitNet b1.58 2B4T TQ2_0` Task Quality vs. `Llama 3.2 3B`
| Model | Median `tg` | Peak RSS | Automated Score | **Manual Audit Verdict** |
| :--- | ---: | ---: | :---: | :--- |
| **`bitnet-b1.58-2b4t-tq2`** *(via generic `llama.cpp b13721`)* | **`57.50 tok/s`** | **`1.387 GiB`** | `1/10` *(regex false positive)* | **`0/10` usable** — degenerate repetition loops across all 10 prompts |
| **`llama-3.2-3b-q4`** | `37.56 tok/s` | `2.182 GiB` | **`8/10`** | **Passed** bullets, 14-word sentence, factual recall, **both runnable Python unit tests**, Spanish, & 2029 abstention (failed strict JSON formatting) |

> **Key lesson**: Do **not** recommend `bitnet-b1.58-2b4t-tq2` based on `57–59 tok/s` throughput alone until verified on `microsoft/BitNet`'s native `i2_s` runtime or a re-quantized/re-templated checkpoint.

### 6.5 Multi-Prompt `ngram-mod` Sweep (`Llama 3.2 3B q8_0`, 6 Prompts, 1 Warm-Up + 3 Measured)
| Prompt | Kind | `spec=none` | `ngram-mod` | Speedup | Accept % |
| :--- | :--- | ---: | ---: | ---: | ---: |
| `code_python_refactor` | edit | `37.94` | `33.38` | `0.88×` | `100.0%` |
| `json_config_patch` | edit | `30.63` | `33.43` | `1.09×` | `100.0%` |
| `sql_query_edit` | edit | `28.52` | **`38.57`** | **`1.35×`** | `100.0%` |
| `markdown_table_update` | edit | `31.26` | `31.42` | `1.01×` | `55.2%` |
| `prose_bandwidth` *(repeated across iters)* | prose | `31.59` | **`42.40`** | **`1.34×`** | `100.0%` |
| `prose_history_short` *(repeated across iters)* | prose | `31.61` | **`38.38`** | **`1.21×`** | `93.2%` |

*(Across a broader prompt set, `ngram-mod` varies from `0.88×` to `1.35×` — and `1.55×` on `CONTEXT_CODE` — depending on prompt repetition and cache history; keep `spec=none` as the safe general default.)*
