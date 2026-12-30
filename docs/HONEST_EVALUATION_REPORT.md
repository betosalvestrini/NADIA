# N.A.D.I.A. Independent Honest Evaluation & Optimization Evidence Audit (`v1.8.0`)

An evidence-first, reproducible audit of N.A.D.I.A.'s architecture, runtime optimizations, memory footprint, context-drift defenses, and small-model limitations. Every claim below is tied to measured raw data from **Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45, Hexagon NPU, `15.60 GiB` RAM, Windows 11 ARM64)** — including trade-offs, surprised findings, measurement corrections, and real failure modes.

- **Primary Audit JSON (A1–A7):** [`docs/benchmarks/results/snapdragon_x_plus_v180_honest_audit.json`](benchmarks/results/snapdragon_x_plus_v180_honest_audit.json)
- **Reproducible Audit Script:** [`benchmarks/run_honest_ablation_audit.py`](../benchmarks/run_honest_ablation_audit.py)
- **Latest 14-Model Sweep (`v1.7.0`):** [`docs/benchmarks/v170_all_models.md`](benchmarks/v170_all_models.md)
- **Live `--ctx 4096` Overflow Proof (`v1.6.0`):** [`docs/benchmarks/results/snapdragon_x_plus_v160_context_overflow.json`](benchmarks/results/snapdragon_x_plus_v160_context_overflow.json)

---

## 1. Executive Summary & Claim-by-Claim Verdict

| Headline Claim | Grade | Measured Evidence & Honest Caveat |
| :--- | :---: | :--- |
| **`2.1×–4.2×` faster decode vs. raw `llama.cpp` defaults** | **PROVEN (Reproduced)** | `13/13` GGUFs **`+114.1%` to `+324.2%`** faster in `v1.7.0` (`snapdragon_x_plus_v170_all_models.json`). *(Baseline reference is `v1.3.0` raw `llama-server` defaults with `-c 4096 -np 4` repack on.)* |
| **`-np 1` single-slot improves decode & boot** | **PROVEN (Reproduced)** | A1: `llama-3.2-3b-q4` `26.32 → 30.63 tok/s` (`+16.4%`, boot `3.11 → 2.28 s`); `qwen3-30b-a3b-q2` `24.69 → 28.30 tok/s` (`+14.6%`, boot `4.79 → 3.01 s`). |
| **`-t 6` thread cap is universally faster** | **PARTIAL / HARDWARE-SCOPED** | A1: Helped `3B` decode (`30.63 → 33.15 tok/s`), **but regressed `30B MoE` (`28.30 → 25.84 tok/s`, prefill `62.73 → 48.75 pp tok/s`) and `gemma-4-e2b` prefill (`647.86 → 541.97 pp tok/s`)**. |
| **`--no-repack` cuts RAM cleanly** | **PROVEN WITH TRADE-OFF** | A1: Slashes peak RSS (`3B`: `4.136 → 2.264 GiB`, **`-45.3%`**; `gemma-4-e2b`: `2.861 → 1.606 GiB`, **`-43.9%`**) and boot (`2.29 → 1.56 s`) with flat decode, **at the cost of `-31.0%` to `-33.1%` slower prefill (`pp tok/s`)**. |
| **KV prefix cache + invariant system prompt speeds multi-turn TTFT** | **PROVEN (Reproduced)** | A2 (`gemma-4-e2b`): Cached Turn-2 TTFT **`129.0 ms`** vs. uncached dynamic prefix **`657.0 ms`** (**`-80.4%`**). |
| **Hot/Cold lazy tools cut prompt bloat** | **PROVEN (Reproduced)** | A3 (`74` tools: `4` HOT / `70` COLD): `8,226` ch (`2,171` est. tok) → **`363` ch** on weather query (**`-95.6%`**) → **`0` ch** on pure chat (**`-100.0%`**). |
| **Hard-ceiling context guard prevents `HTTP 400` overflow** | **PROVEN WITH TRADE-OFF** | A4 (`gemma-4-e2b`, `--ctx 4096`): No-op overhead **`0.0031 ms`**; raw **`HTTP 400`** → N.A.D.I.A. **`HTTP 200`** with **`3/3` constraint recall** (`peanuts`, `54321`, `src/secret.py`). **Limitation:** adversarial non-constraint casual fact (*"cobalt blue bicycle"*) was **missed (`False`)**. |
| **UI & 17 dormant specialists stay lightweight** | **PROVEN WITH TRADE-OFF** | A5 (`/nadia/telemetry` Python FastAPI RSS): `--serve-only` **`81.92 MB`**, Full UI **`86.02 MB`** (**`+4.10 MB` UI delta**). Once `/nadia/ui/agents/catalog` is queried, Python caches the module (`+5.12–8.19 MB`). **Caveat:** A separate desktop browser tab adds **`~400–800 MB` RAM** unless using `--serve-only` or Tauri WebView2. |
| **Optical Memory (`nadia-vision`) — Overcome context & RAM limits with zero permanent RAM** | **PROVEN WITH TRADE-OFF** | A6 & Gate 5: **`0 MB` resident RAM** while idle, **`0.137 ms`** JSON index query, transient OCR worker (`52.9–111.5 MB` peak, `0.1–0.3 MB` leak, `10/10` recall). *Secondary disk trade-off:* PNG pages are `72,437 B` vs. `1,351 B` UTF-8 text (`53.6×` larger on disk) — appropriate for visual/VLM archival and OCR recall, while SQLite FTS5 is lighter when plain-text search suffices. |
| **Phase 22 — Frontier-app *day-to-day UX* (ChatGPT/Claude/Gemini-style workflow) via tools & drift defense** | **PROVEN WITH CLEAR BOUNDARIES** | Delivers everyday companion polish on small models: `66/70` (`94.3%`) live QA (`v1.7.0`), `30/30` Golden v2 (`gemma-4-e2b` / `30B MoE`), `36/36` Golden v3 framework, zero `HTTP 400` context overflows (`3/3` constraint + `ORION-9942` doc recall), `-80.4%` Turn-2 TTFT, `-95.6%`/`-100%` tool prompt cut, `a2ui/v1` cards, voice, local RAG, web cache & 17 opt-in specialists. *Expected boundaries:* raw un-tooled reasoning still trails frontier cloud models (`llama-3.2-1b-q4` `2/4`, `gemma-4-e2b` `3/4`, `qwen3-8b-q4` `3/4`), GBNF guarantees syntax not truth, and casual un-flagged Turn-1 facts (`cobalt blue bicycle`) drop on overflow without evicted-turn BM25 fallback. |
| **`4 GB` Linux 30-min soak, `>= 32 GB` Pool, 2-node LAN, Apple Silicon, native binary builds** | **PENDING PHYSICAL HW** | Code implemented & unit-tested; physical target hardware / packaging toolchains (Rust, Node, Inno Setup, Android SDK) not yet run on this host. |

---

## 2. Measured Ablation Details (A1–A7)

### A1 — Per-Flag Runtime Ablation (`llama-server.exe` CPU, `-c 4096`, 3-run median)

| Model (GGUF) | Config | Boot (s) | Peak RSS (GiB) | Decode `tg` (min–max) | Prefill `pp tok/s` | TTFT (ms) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| **`llama-3.2-3b-q4`** (`1.88 GiB`) | `1_raw_default` | `3.11` | `4.343` | `26.32` (`24.36–26.43`) | **`200.32`** | `3,477.8` |
| | `2_single_slot_np1` | `2.28` | `4.340` | `30.63` (`22.15–34.16`) | `167.80` | `4,137.7` |
| | `3_np1_t6` | `2.24` | `4.340` | **`33.15`** (`33.05–33.30`) | `142.42` | `4,861.3` |
| | `4_np1_t6_fa_q8kv` | `2.29` | `4.136` | `29.98` (`23.84–30.01`) | `141.22` | `4,902.8` |
| | `5_np1_t6_fa_q8kv_norepack` | **`1.56`** | `2.264` | `30.27` (`25.54–30.55`) | `94.52` | `7,348.3` |
| | `6_np1_t6_fa_q4kv_norepack` | **`1.56`** | **`2.153`** | `29.28` (`28.82–29.47`) | `90.59` | `7,641.6` |
| **`gemma-4-e2b`** (`2.89 GiB`) | `1_raw_default` | `2.98` | `2.897` | `41.32` (`25.80–44.01`) | `631.84` | `1,131.7` |
| | `2_single_slot_np1` | `2.24` | `2.873` | `41.11` (`24.49–41.46`) | **`647.86`** | `1,117.2` |
| | `3_np1_t6` | `2.24` | `2.873` | `40.40` (`40.30–40.79`) | `541.97` | `1,333.0` |
| | `4_np1_t6_fa_q8kv` | `2.27` | `2.861` | **`41.89`** (`41.55–42.14`) | `536.20` | `1,332.9` |
| | `5_np1_t6_fa_q8kv_norepack` | `1.56` | `1.606` | `41.14` (`41.11–41.34`) | `369.71` | `1,931.5` |
| | `6_np1_t6_fa_q4kv_norepack` | **`1.55`** | **`1.595`** | `39.57` (`39.42–39.62`) | `368.61` | `1,937.4` |
| **`qwen3-30b-a3b-q2`** (`10.49 GiB`) | `1_raw_default` | `4.79` | `9.499` | `24.69` (`20.54–24.75`) | `61.59` | `11,293.7` |
| | `2_single_slot_np1` | `3.01` | `9.491` | **`28.30`** (`21.74–28.36`) | **`62.73`** | `11,066.9` |
| | `3_np1_t6` | `3.69` | `9.505` | `25.84` (`19.01–25.89`) | `48.75` | `14,240.9` |
| | `4_np1_t6_fa_q8kv` | `3.67` | `9.300` | `25.22` (`20.05–25.38`) | `49.19` | `14,112.0` |
| | `5_np1_t6_fa_q8kv_norepack` | `3.01` | `9.070` | `24.91` (`20.07–24.93`) | `49.16` | `14,140.7` |
| | `6_np1_t6_fa_q4kv_norepack` | **`2.98`** | **`9.054`** | `25.45` (`20.83–25.51`) | `49.33` | `14,073.4` |

**Honest takeaway:** `--no-repack` is a *phenomenal* tight-RAM lever (`-43.9%` to `-45.3%` RSS, faster startup, flat decode), **not** a free lunch — prefill drops `-31%` to `-33%` on CPU. And `-t 6` stabilizes jitter on `3B`/`2.6B` while slightly slowing `30B MoE` streaming prefill & decode on this 8-core Snapdragon X Plus.

### A2 — KV Prefix Cache & Invariant System Prompt (`gemma-4-e2b`, 3-run median)

| Mode | Turn-1 TTFT | Turn-2 TTFT | Change vs. Uncached Turn-2 |
| :--- | ---: | ---: | :---: |
| **`cache_prompt=true` + invariant system prefix** | **`76.1 ms`** | **`129.0 ms`** | **`-80.4%`** |
| `cache_prompt=false` + dynamic timestamp prefix | `566.6 ms` | `657.0 ms` | baseline |

### A3 — Hot/Cold Tool Prompt Gating (`74` Registered Tools: `4` HOT / `70` COLD)

| Query Type | Tools Injected | Prompt Size | Est. Tokens | Reduction vs. All Tools |
| :--- | :---: | ---: | ---: | :---: |
| All 74 tools serialized | `74` | `8,226` chars | `2,171` tok | baseline |
| Weather query (`"What is the weather in Madrid?"`) | `4` HOT | **`363` chars** | **`102` tok** | **`-95.6%`** |
| Pure chat (`"Explain why memory bandwidth..."`) | **`0`** | **`0` chars** | **`0` tok** | **`-100.0%`** |

### A4 — Context-Guard & Adversarial Boundary Audit (`gemma-4-e2b`, `--ctx 4096`)

- **Un-triggered overhead (100 short turns avg):** **`0.0031 ms`** per turn.
- **Multi-turn overflow (`19` turns, `6,340` real tok / `11,117` est.):**
  - Raw `llama-server`: **HTTP `400`**
  - N.A.D.I.A. gateway: **HTTP `200`** (`X-NADIA-Context-Guard: triggered;evicted=13;anchors=1;before=11117;after=3539`)
  - **Constraint & identifier recall:** `peanuts` = **`True`**, `port 54321` = **`True`**, `src/secret.py` = **`True`** (`3/3`)
  - **Adversarial non-constraint casual needle (`"favorite childhood bicycle was painted cobalt blue"`):** **`False`** — model honestly replied *"I do not have information about the color of your favorite childhood bicycle."*
- **Single-turn giant doc (`v1.6.0`, `40,813` chars / `6,369` real tok):** Raw **HTTP `400`** → N.A.D.I.A. **HTTP `200`** (`922.1 ms`, `ORION-9942` exact recall `True`).

### A5 — Real FastAPI Gateway RSS & 17-Specialist Dormant Overhead (`/nadia/telemetry`)

*(Corrected during audit: an earlier draft read `psutil.Process(proc.pid)` on Windows, which measured the `5.32 MB` `nadia.exe` launcher stub instead of the child Python FastAPI process. Reading `/nadia/telemetry` inside FastAPI gives the real number.)*

| Mode | `/ui` Status | GW RSS (Before `/catalog`) | GW RSS (After `/catalog`) | On-Disk Specialist Packs |
| :--- | :---: | ---: | ---: | :---: |
| `--serve-only` | `404` | **`81.92 MB`** | `90.11 MB` *(+8.19 MB)* | `367.0 KB` JSON + `22.7 KB` `catalog.py` |
| Full UI (0 installed, 17 dormant) | `200` | **`86.02 MB`** *(+4.10 MB vs. serve-only)* | `91.14 MB` *(+5.12 MB)* | `367.0 KB` JSON + `22.7 KB` `catalog.py` |

*Transparent caveat:* A separate desktop web browser tab rendering the UI consumes `~400–800 MB` RAM on top of the `~86 MB` Python gateway. Use `--serve-only` (UI on phone/PC) or Tauri WebView2 on tight `4 GB` hosts.

### A6 — KV Compression (`zstd=True`) & Optical Memory Trade-Off Check

- **Synthetic low-rank `128×256` `f16` matrix (`64.0 KiB` raw `f16` / `131,072 B` internal `f32`):**
  - `kvtc_r025_int8_sinks`: **`18.5 KiB`** (**`3.46×` vs. `f16`**, `6.92×` vs. `f32`, `cosine_similarity = 0.99995`, compress `10.1 ms`, decompress `0.20 ms`)
  - `kvtc_r015_int8_sinks`: **`13.0 KiB`** (**`4.93×` vs. `f16`**, `9.86×` vs. `f32`, `cosine_similarity = 0.99996`, compress `2.1 ms`, decompress `0.21 ms`)
  - *(Note: Real `llama-server` `f16` slot compression was measured separately at `7.28×` in Phase 2.)*
- **Optical Memory PNG Archive (`nadia-vision`) — Goal: Overcome context & RAM limits with `0 MB` idle RAM:**
  - `20` turns (`1,351 B` raw UTF-8 text) → **`1` PNG page (`72,437 B`, `53.6×` larger on disk than plain text)**, render `126.7 ms`, JSON index query **`0.137 ms`**.
  - **Honest verdict:** Optical archival **achieves its actual goal** of keeping evicted conversation history accessible outside the LLM context window with **`0 MB` permanent resident RAM** and visual/VLM interoperability (transient OCR spikes `<= 112 MB` and exits cleanly). The honest *secondary* trade-off is disk size (`53.6×` larger than UTF-8 text) — so use SQLite FTS5 (`nadia docs` / Phase 16A) whenever plain-text search is all you need, and reserve Optical PNG pages for visual/OCR recall.

### A7 — Raw Small-Model Reasoning Boundaries (Why Day-to-Day UX Relies on Tools)

The goal of Phase 22 is **not** to match frontier cloud models' raw IQ or world knowledge, but to give small `1B–4B` local models the scaffolding and deterministic tools to deliver a **ChatGPT/Claude/Gemini-caliber day-to-day experience**. These live stress prompts confirm *why* tools matter:

- **Offline framework regression (`nadia frontier golden-v3`):** **`36/36` (`100%`)**
- **Live un-tooled adversarial stress prompts** *(corrected during audit to eliminate a substring `"5"` false positive on `"$0.25"`)*:

| Model | Live Score | `strawberry` `'r'` count | Bat & Ball (`5¢`) | Fake Lib Abstention | JSON `capital: true` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | **`2/4`** | FAIL (`"2"`) | FAIL (`"$0.25"`) | PASS *(honest refusal + placeholder import)* | PASS |
| **`gemma-4-e2b`** | **`3/4`** | PASS (`"3"`) | FAIL (`"The ball costs 10 cents."`) | PASS | PASS |
| **`qwen3-8b-q4`** | **`3/4`** | FAIL (`"5"`) | PASS (`"The ball costs 5 cents."`) | PASS | PASS |

*Also note from `v1.6.0` overflow Test C:* with a slightly ambiguous prompt, `gemma-4-e2b` under `grammar_mode="json"` produced valid JSON with `"capital": false` for Madrid — proving that **GBNF grammars enforce syntax/schema, not factual accuracy**.

---

## 3. Evidence-Backed Next Optimizations (Actionable Recommendations)

1. **Test MoE-specific thread count (`-np 1` without `-t 6` cap):** In A1, `qwen3-30b-a3b-q2` ran faster on both decode (`28.30` vs. `25.84 tok/s`) and prefill (`62.73` vs. `48.75 pp tok/s`) without capping threads to `6`. Worth benchmarking across all MoEs before changing defaults.
2. **Keep `--no-repack` adaptive by free RAM:** Now that A1 proves its exact `-31%` to `-33%` prefill penalty, `planner.py` should keep repacking ON whenever `available_ram_gb >= disk_gb * 2.0 + 1.5` so `16 GB+` users keep fast TTFT on smaller `1B–4B` models.
3. **Optional BM25 recall fallback over evicted turns:** A4 proved `context_guard` nails explicit constraints (`3/3`) while missing un-flagged casual facts (`"cobalt blue bicycle"`). Keeping a lightweight in-memory/FTS5 copy of evicted turns and running `bm25_extract_sentences` against the user query on `triggered=True` would recover casual earlier facts with zero extra LLM RAM.
4. **Update optical-archive wording everywhere:** Clearly frame `nadia-vision` PNG pages as **zero-residency visual/OCR archival**, never as disk compression relative to UTF-8 text.
5. **Continue pairing small models with deterministic tools:** Given `bat_and_ball` / `strawberry_r` misses even on `8B` (`3/4`), routing arithmetic, citations (`cross_check_claim`), and structured data directly through Python tools remains essential.

---

## 4. Honest Overall Project Assessment (Through the Everyday Frontier-App UX Lens)

Evaluating N.A.D.I.A. against its **true mission** — delivering a private, lightweight, **ChatGPT/Claude/Gemini-like everyday companion experience** on modest `4–16 GB` hardware — here is the candid picture:

- **What N.A.D.I.A. genuinely nails:**
  - **Real speed & memory engineering:** `+114%` to `+324%` faster decode than raw `llama.cpp` defaults, `-80.4%` Turn-2 TTFT via invariant prefix caching, `-95.6%`/`-100%` tool prompt pruning, and live `6,340`-token overflow survival on `4K` contexts.
  - **Everyday companion polish:** Cohesive zero-CDN UI (`Simple | Pro`), `a2ui/v1` interactive cards, voice I/O, offline handbook + web cache, 17 opt-in specialists with bespoke mascots, and smart-home/calendar/recipe/budget workflows that feel noticeably closer to consumer cloud apps than a raw `llama-server` web page.
  - **Modular, honest engineering:** Six clean standalone layer repos, `197` passing tests, real measured JSON logs, and zero paid CI bloat.
- **Where real gaps remain:**
  - **Breadth is ahead of polish & real-world soak:** 24 phases of features exist, while genuine end-user confidence now depends less on adding new features and more on dogfooding, rough-edge fixes, and physical testing (`4 GB` Linux 30-min soak, `>= 32 GB` pool, LAN peering, real mic/Docker daemon sessions, Apple Silicon).
  - **Total desktop RAM story:** The Python gateway is light (`~82–86 MB`), **but a separate desktop browser tab adds `~400–800 MB`** — so shipping compiled **Tauri v2** / **Android APK** / **`NadiaSetup.exe`** artifacts is the single biggest remaining UX/memory win for non-technical users.
  - **Context-guard casual-fact gap:** Explicit constraints/paths/secrets survive overflow `3/3`, while un-flagged casual facts (`cobalt blue bicycle`) still drop unless backed by evicted-turn BM25 recall or saved memory.
  - **Default flag tuning nuance:** A1 shows `-np 1` without `-t 6` beat `-t 6` on `30B MoE`, and `--no-repack` costs `-31%` to `-33%` prefill on hosts with spare RAM.
- **Highest-ROI next phase:** Pause large feature expansion briefly, consolidate & dogfood what exists (`4 GB` / `8 GB` / mobile / voice), land the 2–3 small evidence-backed fixes (`evicted-turn BM25 fallback`, `adaptive --no-repack`, `MoE thread check`), and compile native desktop/mobile/installer artifacts once build-host disk space is ready.

---

## 5. `v1.9.0` Follow-Up Experiment Proof (Closing Phase 24 Action Items)

Measured via [`benchmarks/run_v190_experiment_proof.py`](../benchmarks/run_v190_experiment_proof.py) → [`snapdragon_x_plus_v190_experiment_proof.json`](benchmarks/results/snapdragon_x_plus_v190_experiment_proof.json):

| Phase 24 Finding | Change Tested in `v1.9.0` | Measured Before (`v1.8.0`) | Measured After (`v1.9.0`) | Decision |
| :--- | :--- | :---: | :---: | :--- |
| **Casual non-constraint fact dropped on 4K overflow** | Evicted-turn BM25 fallback in `context_guard.py` | Raw HTTP `400` · N.A.D.I.A. **`3/4`** (`cobalt blue`: `False`) | Raw HTTP `400` · N.A.D.I.A. **`4/4`** (`cobalt blue`: **`True`**) | **SHIPPED (`PROVEN`)** |
| **Adaptive `--no-repack` cut prefill on roomy hosts** | Raise free-RAM trigger `2.5× → 2.0×` disk (`planner.py`) | `repack_off`: `281.84 pp tok/s`, `42.59 tg`, `1.590 GiB` | `repack_on`: **`542.37 pp tok/s` (`+92.4%`)**, **`44.63 tg`**, `2.846 GiB` | **SHIPPED (`PROVEN`)** |
| **MoE thread cap (`-t 6` vs `-t 8`)** | Controlled sweep across all 3 MoEs (3 runs each) | `olmoe`: `58.74 tg` (`-t 6`) vs `49.12` (`-t 8`) · `26B`: `21.29` (`-t 6`) vs `14.87` (`-t 8`) · `30B`: `22.77` (`-t 6`) vs `27.80` (`-t 8`) | `-t 6` won **2 of 3 MoEs** (`+19.6%` `olmoe`, **`+43.2%`** `26B`!) | **KEPT `-t 6` (Evidence-gated)** |
