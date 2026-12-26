# N.A.D.I.A. Phase 1 Progress Report & Pre-Phase-2 Improvement Plan

**Date:** 2026-12-26  
**Target Hardware Tested:** Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `ARM NEON+dotprod`, `15.60 GB` RAM, Adreno X1-45 GPU, Hexagon NPU) — Windows 11 ARM64  
**Test Suite Status:** `0` lint errors, **`57/57` tests passing** across all 7 repositories

---

> **Status note (2026-12-26):** Phase 1.5 is **`CLOSED`** (`INTEGRATION_TESTED` & `HARDWARE_VALIDATED` on Windows 11 ARM64 `15.60 GiB` Snapdragon X Plus — see [PHASE1_5_REPORT.md](PHASE1_5_REPORT.md)). **Phase 1 `ACCEPTANCE_PASSED` remains `PENDING`** until the required 30-minute soak test runs on a physical 4 GB Linux device. Units: `GiB` = `1024³` bytes, `GB` = `1000³` bytes. See [docs/reviews/BENCHMARK_FEEDBACK_2026_12_26.md](reviews/BENCHMARK_FEEDBACK_2026_12_26.md).

## 1. Executive Answer: Where We Stand Today

**Yes — Phase 1 is the only full phase implemented and stabilized so far**, with a few early slices of Phases 3 and 4 pulled forward to validate real hardware acceleration and recall on this machine. **Phase 2 has not started yet** (only typed protocol contracts exist).

| Roadmap Phase | Status | What Actually Works Today | What Remains |
| :--- | :--- | :--- | :--- |
| **Phase 1: Static Runtime Core & Hardware-Aware Deployer** | **Implemented & Stabilized** | Cross-platform probe (`Linux`/`Windows`), deterministic memory governor, 18-model LLM & 17-engine sidecar catalogs, `nadia-compute` adapters & prebuilt `llama.cpp` installer, SSE-streaming OpenAI gateway (`/v1/*`, `/nadia/*`), live `--web-search`, honest 6-gate `nadia bench` | Populate HF download repos for remaining manual-only catalog entries; validate a real Tier A ternary model (`BitNet b1.58 2B4T`); add ADRs under `docs/decisions/` |
| **Phase 2: Unified Speculation & KV Budget** | **Contract Stub Only** | `SpeculationConfig` / `TransactionalKvCheckpoint` protocols in `nadia-compute`; `KvPersistenceStore` protocol stub | `SubTernary` unified-graph compiler, `openset-llm` MTP heads, `kvtc-poc` KV compression pipeline, `quant.cpp` adapter |
| **Phase 3: Generic MoE Streaming & Chipset Offload** | **Partial / Early** | Qualcomm Hexagon NPU (`QNN HTP`) in-process execution, `OpenCL Adreno` prebuilt installer, `--offload mixed --gpu-layers N`, `nadia-router` honest fallback | Live `ClassLRU` MoE expert-cache hit-rate telemetry, automated `ToRc`/`OpenVINO`/`SYCL` prefill policies, SATA SSD throttling |
| **Phase 4: Dynamic Optical Recall & Voice I/O** | **Partial / Early** | Zero-residency `OpticalMemoryIndex`, `recall_archived_context` tool schema, Gate 5/6 evaluators, OCR/VAD/STT/TTS sidecar recommendations | Live image archival renderer, transient OCR worker subprocesses, live `silero-vad` + STT + streaming TTS loop |
| **Phase 4.5: Animated Customizable Mascot** | **Not Started** | Static pixel-art Shiba Inu logos created and embedded in all 7 repo READMEs | Lightweight `<= 80 MB` companion UI with animated states (`idle`, `listening`, `thinking`, `searching`, `speaking`, `sleep`), custom mascot packs, dual chat + voice |
| **Phase 5: Decentralization & Model Forge** | **Contract Stub Only** | `ClusterCoordinator` / `ModelForge` protocol stubs | `Cascadia` LAN peer pooling, `imatrix` / `BitDistiller` / `EfficientQAT` CLI pipeline |
| **macOS Milestone** | **Planned Later** | Explicitly documented across READMEs | Apple Silicon / Metal / Accelerate probing & CI runner |

---

## 2. Head-to-Head Comparison vs. Other Local LLM Tools

All throughput and memory figures below are **real measured runs** on the same Snapdragon X Plus host ([docs/BENCHMARKS.md](BENCHMARKS.md)).

### A. N.A.D.I.A. vs. Raw `llama.cpp` (`b13721`)

| Dimension | N.A.D.I.A. (`-t 6 q8_0 -fa on -np 1 --no-repack`) | Raw `llama-server` Default (`f16`, 4 slots, `-t 8`) | Verdict |
| :--- | ---: | ---: | :--- |
| **4K Recall Peak RSS (`Llama 3.2 3B`)** | **`2.275 GiB`** (`--no-repack`, `4.146 GiB` repacked) | `4.399 GiB` | **NADIA `--no-repack` saves `~48%` (`~5.7%` with repack ON)** |
| **Model Load Time** | **`1.59 s`** | `2.36 s` | **NADIA wins (`1.48×` faster)** |
| **4K Recall Prefill (`3,992` tok)** | `74.36 tok/s` | **`126.09 tok/s`** | Raw wins when `>= 7 GB` free RAM exists (repacked weights) |
| **4K Recall Decode (`3,992` tok)** | `12.51 tok/s` | **`15.38 tok/s`** | Raw wins by `23%` with repacking enabled |
| **4K Recall Accuracy** | **3/3** | **3/3** | Tie |
| **Ops & Safety** | Auto-installer, budget governor, honest `FAIL` gate | Manual flags & downloads | **NADIA wins** |

### B. N.A.D.I.A. vs. Portable Ollama `v0.40.26` (Identical `Llama-3.2-3B-Instruct-Q4_K_M.gguf`, `num_ctx: 4096`)

| Dimension | N.A.D.I.A. (`-t 6 q8_0 -fa on -np 1 --no-repack`) | Ollama `v0.40.26` | Verdict |
| :--- | ---: | ---: | :--- |
| **Peak RSS (4K / Controlled 3B)** | **`2.275 GiB`** (`--no-repack`, `4.146 GiB` repacked) | `2.588 GiB` | **NADIA `--no-repack` lower in tested config** |
| **Cold Load Time** | **`1.58 s`** | `2.07 s` | **NADIA faster in tested config** |
| **Controlled 5-Run Decode (`128` tok)** | **`34.96 tok/s`** (`34.91–35.09`) | `22.01 tok/s` (`21.64–23.30`) | **NADIA faster in tested config** |
| **Controlled 5-Run Prompt (`128` tok)** | `68.52 tok/s` (`176.06` repacked) | `68.30 tok/s` | Tie (`--no-repack`); repacked faster |
| **Warm Repeated Prompt Eval** | Not yet cached in `llama-server` flags | **`1,297.45 tok/s`** | **Ollama wins (automatic KV prefix cache)** |
| **Short-Prompt Decode** | `38.52 tok/s` (`tg32` bench) | `25.85 tok/s` (cold) / `24.78 tok/s` (warm) | **NADIA wins** on `llama-bench`; Ollama solid on API |
| **Hexagon NPU (`QNN HTP`)** | **`66.7 tok/s`** (`qwen2.5-1.5b-qnn`) | Not used here | **NADIA wins** |
| **Web Search & Optical Recall** | Built-in (`-97.2%` tokens, `2/3` → `3/3`) | Not built-in | **NADIA wins** |
| **Embeddable Python Layers** | **6 standalone repos** | Daemon/API only | **NADIA wins** |
| **Install & UX Simplicity** | Python venv + CLI | Single Go binary + `ollama pull` | **Ollama wins** |

### C. N.A.D.I.A. vs. Raw `onnxruntime-genai` + `onnxruntime-qnn` (Hexagon NPU)

| Dimension | N.A.D.I.A. (`qnn` Adapter) | Raw `onnxruntime-genai` | Verdict |
| :--- | :--- | :--- | :--- |
| **Decode (`qwen2.5-1.5b-qnn`)** | **`66.72 tok/s`** | `66.97 tok/s` | Tie (**zero orchestration overhead**) |
| **Warm Load Time** | **`0.00 s` (`cached=True`)** | `2.61–2.96 s` (without custom cache) | **NADIA wins** |
| **Chat Templates & Multi-Turn** | Auto-detects Llama-3/Phi-3/ChatML + `messages` | Manual | **NADIA wins** |
| **Sliding-Window Handling** | Reads `sliding_window.window_size` | Manual | **NADIA wins** |
| **Token Streaming & Concurrency** | **Implemented & live-verified** (SSE `[DONE]`, `asyncio.Lock` 2-client concurrency & cancel recovery **PASS**) | Manual generator access | **Closed in Phase 1.5** |

### D. N.A.D.I.A. vs. LM Studio / Desktop Apps *(Architectural)*
- **Gateway footprint**: N.A.D.I.A.'s idle FastAPI gateway uses **`~77 MB` RAM**, vs. heavier Electron desktop apps.
- **Standalone modularity**: Only N.A.D.I.A. splits probing, routing, compute, memory, optical recall, and voice into 6 independent embeddable packages.
- **Where desktop apps lead**: Polished graphical chat UI and one-click model discovery — which N.A.D.I.A. plans to close in **Phase 4.5** with the lightweight (`<= 80 MB`) animated customizable mascot companion.

---

## 2.1 Controlled 5-Run Corrections (from `benchmarks/run_suite.py`)

- **Why `--no-repack` saves RAM**: Single-variable ablation (`A0`→`A4`) proves the `~48%` RAM reduction (`4.399` → `2.275 GiB`) comes from standard `llama.cpp` flag `--no-repack` (saving `~5.7%` with repacking on).
- **Why decode dipped before `-t 6`**: `q8_0` KV + Flash Attention (`A2`) cut RSS by `0.25 GiB` **and** caused the decode drop at `-t 8` (`35.32` → `29.34 tok/s`). Moving to `-t 6` (`A3`) recovered decode to `34.54 tok/s` and hit `176.06 tok/s` prefill.
- **Same-client Ollama `v0.40.26` comparison (`Llama 3.2 3B`, identical GGUF SHA-256, `1` warm-up + `5` measured runs)**: `A4_add_norepack` outperformed the tested Ollama configuration on cold load (`1.58` vs `2.07 s`), peak RSS (`2.275` vs `2.588 GiB`), and median decode (`34.96` vs `22.01 tok/s`) at nearly identical prompt throughput (`68.52` vs `68.30 tok/s`).
- **QNN honesty & reconciliation**: `verify_qnn_htp_ep()` no longer sets `htp_ready=True` from DLL existence alone, and `inspect_qnn_model_providers()` verifies `provider_configured = ['qnn']`. Earlier `13.9–24.6 tok/s` runs occurred under higher background memory pressure (`~3.9–4.0 GB` free RAM, single uncached web-search turns); 5-run controlled medians stabilized at `61.39 tok/s` (`61.33–62.09`).
- **Text-index retrieval (no image OCR yet)**: `OpticalMemoryIndex` is a summary/tag text index, not OCR. On a 20-question evaluation (15 answerable + 5 abstention), it scored `recall@3 = 1.000`, `precision@3 = 0.682`, `abstention_accuracy = 1.000`, and `0.12 ms` median latency.
- **Simulated low-RAM failure restored**: Under `~3.8–4.1 GiB` free RAM on this `15.60 GiB` host (NOT a physical 4 GB device), `llama-3.2-3b-q4` hit `3.90 GiB` RSS (`92.7%` used) and honestly failed `nadia bench` (`0.31 tok/s`, single chat reply `0.66 tok/s`).

## 3. Prioritized Improvements Before Starting Phase 2

### P0 — High-ROI Performance & Stability

1. **Prompt Prefix Caching (`--cache-prompt`) & Adaptive `--repack` Control**
   - *Why*: Ollama's biggest advantage in our test was **1,297.45 tok/s** warm prompt eval via prefix caching. Meanwhile, our own `--no-repack` saved **2.08 GB RAM** on tight hosts but dropped 4K prefill from `120.53` → `74.36 tok/s` when `7.5+ GB` RAM was free.
   - *Action*: Enable prompt caching in `IkLlamaAdapter` and expose `--repack / --no-repack` (with an automatic policy that keeps repacking enabled when `available_ram_gb >= max(disk_gb * 3.0, 6.0)`).

2. **True SSE Streaming + Async Request Lock for In-Process QNN (`qnn.py` + `app.py`)**
   - *Why*: `POST /v1/chat/completions` currently supports `stream: true` for `llama-server` only; in-process QNN blocks the FastAPI event loop and has no lock protecting the shared cached model.
   - *Action*: Add `stream_qnn_prompt()` yielding token chunks via a background thread + `asyncio.Lock` around QNN inference.

3. **Real Tier A Ternary Validation (`BitNet b1.58 2B4T`, `0.40 GB`)**
   - *Why*: Phase 1's original 4 GB validation gate specifically cites `BitNet b1.58 2B4T` alongside dense Q4 models, and we haven't run a measured ternary benchmark yet.
   - *Action*: Build or test `BitNet b1.58 2B4T` (`i2_s`/`tl1`) and record real throughput/RSS next to dense Q4 and Hexagon NPU in `BENCHMARKS.md`.

### P1 — Recall, Catalog & Answer Quality

4. **Wire Layer 5 Optical Recall Directly into CLI & Gateway (`--optical-recall` / `/nadia/recall`)**
   - *Why*: Our standalone `OpticalMemoryIndex` benchmark cut NPU prompt tokens by **`-97.2%`** (`3,974` → `111` in `10.12 ms`), improved recall from **`2/3` → `3/3`**, and **doubled decode speed** (`62.12` vs `30.32 tok/s`) — yet users cannot trigger it from `nadia run` / `nadia serve` yet.
   - *Action*: Add opt-in `--optical-recall` and `POST /nadia/recall` mirroring `--web-search`.

5. **Catalog Hygiene & Working 3B+ NPU Model**
   - *Why*: `llmware/llama-3.2-3b-onnx-qnn` hits a `past_key_0_in` dimension mismatch (`got 1, expected 8`) on `onnxruntime-genai 0.20.0`, and several catalog entries still have `hf_repo: null`.
   - *Action*: Find or mark a verified ORT-GenAI `0.20+` compatible 3B+ QNN package, populate verified ungated `hf_repo` entries for manual-only models, and add `nadia models verify`.

6. **Crisper Web-Search Snippet Formatting + Optional Fallback Provider**
   - *Why*: Small 1.5B–3B models sometimes miss key facts (e.g., `"MIT"` license) or append hallucinated trailing sentences when given raw prose snippets.
   - *Action*: Format extracted metadata as concise key-value lines (`Title | License | Summary`) and optionally add a DuckDuckGo/SearXNG fallback alongside Wikipedia + GitHub API.

### P2 — Ecosystem & Production Readiness

7. **Tag `v0.1.0` Releases Across All 7 Repos**
   - *Why*: `pyproject.toml` files currently reference floating `git+https://...` default branches. Pinning to `v0.1.0` tags gives external projects embedding individual layers reproducible installs.

8. **LAN Auth Policy & ADRs (`docs/decisions/`)**
   - *Why*: Two remaining P2 items from [docs/reviews/README.md](reviews/README.md) before allowing non-loopback `--host 0.0.0.0` binds.

---

## 4. Recommended Go/No-Go Path into Phase 2

Run a short **Phase 1.5 polish sprint** covering items **#1 (`--cache-prompt` + adaptive repack)**, **#2 (QNN SSE streaming + lock)**, and **#4 (`--optical-recall` CLI/gateway wiring)**. Once those three land and pass re-benchmarking against Ollama `v0.40.26`, **proceed into Phase 2** (`kvtc-poc` inter-turn KV compression and `SubTernary` / `openset-llm` unified speculative decoding).
