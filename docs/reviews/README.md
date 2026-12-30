# N.A.D.I.A. Reviews & Action Tracker

This folder archives external architecture and code reviews of N.A.D.I.A. alongside a prioritized action tracker for follow-up engineering work.

## Documents

- [SERVICE_ARCHITECTURE_REVIEW.md](../archive/reviews/SERVICE_ARCHITECTURE_REVIEW.md) — Service-Oriented Architecture Review (dated 2026-12-26; design review of Architecture v2 and repository documentation).
- [FINDINGS_AND_SUGGESTIONS.md](../archive/reviews/FINDINGS_AND_SUGGESTIONS.md) — Code & Design Findings and Suggestions (dated 2026-12-26; review of commit `1f22410`).
- [PROJECT_REVIEW_AND_BENCHMARK_METHODOLOGY.md](../archive/reviews/PROJECT_REVIEW_AND_BENCHMARK_METHODOLOGY.md) — Project Review and Benchmark Methodology (dated 2026-12-26; methodology, maturity ladder, claim discipline, and Phase 1.5 acceptance guidance).
- [PROJECT_FEEDBACK.md](../archive/reviews/PROJECT_FEEDBACK.md) — Project and Testing Feedback (dated 2026-12-26; review of commit `9ded11c` with claim corrections and test procedure).
- [BENCHMARK_FEEDBACK_2026_12_26.md](../archive/reviews/BENCHMARK_FEEDBACK_2026_12_26.md) — Feedback on the 26 December 2026 Benchmark Update (repeating 1B/8B tests, fair 8B `--no-think` comparison, live gateway reliability, doc reconciliation, and Phase 1.5 closure criteria).
- [UPDATED_REPOSITORY_REVIEW_2026_12_26.md](../archive/reviews/UPDATED_REPOSITORY_REVIEW_2026_12_26.md) — Updated Repository Review (2026-12-26; KVT2 7.28× direct-slot vs gateway E2E distinction, async/atomic saves, broader KV quality, BitNet task-quality suite, multi-prompt `ngram-mod`, and sustained MoE thermal soak).

---

## Prioritized Action Tracker

### P0 — Blocks Launching a Real Model (from `FINDINGS_AND_SUGGESTIONS.md`)

- [x] **`cli.py`**: Fixed `nadia run <model>` crashing (extracted `_execute_deploy` helper; added `--prompt` & `--max-tokens`).
- [x] **`cli.py`**: Fixed `deploy --serve` passing explicit `backend_port` via `_execute_serve`.
- [x] **`nadia-compute` (`ik_llama.py`)**: Emits `-fa on` (verified against `llama-cli.exe b13721 --help`).
- [x] **`nadia-compute` (`ik_llama.py` & `manager.py`)**: Separated `server_binary_names` (`llama-server`) from `cli_binary_names` (`llama-cli`).
- [x] **`nadia-compute` (`manager.py`)**: Searches `~/.nadia/bin/<name>/`, `~/.nadia/bin/`, and `~/.nadia/backends/<name>/build/bin[/Release]` before `PATH`; added `--prebuilt` `ggml-org/llama.cpp` installer.
- [x] **`nadia-compute` (`bitnet.py`)**: Clones BitNet with `--recursive` and builds via `setup_env.py`.
- [x] **`nadia-compute` (`openset.py`)**: Removed fake root CMake build and `--ram-floor-gb`; uses model IDs per upstream pattern.
- [x] **`nadia-compute` (`bitnet.py`)**: Isolated BitNet binary names (`bitnet-server`, `llama-bitnet-cli`) from `ik_llama`.

### P1 — Runtime Accuracy, Gateway & Catalog

- [x] **`nadia-memory` & `nadia-compute`**: `--moe-cache-cpu-share` only emitted alongside `--moe-cache-mib` when `gpu_layers > 0`.
- [x] **`nadia-memory`**: Disabled `--mlock` for MoE models and models larger than available RAM.
- [x] **`nadia-compute` (`openset.py`)**: Removed unsupported `--stream-experts` flag for `BeeBit`.
- [x] **`nadia-router`**: Never reports `offload=npu` with `-ngl 0` on `ik_llama`; falls back honestly to `cpu`.
- [x] **`nadia-profiler`**: Linux Vulkan detection checks `vulkaninfo --summary` (filtering `llvmpipe`) or `/dev/dri/renderD128`.
- [x] **`server/app.py`**: Added SSE streaming (`stream: true`) pass-through to `POST /v1/chat/completions` and live `backend_rss_gb` telemetry.
- [x] **`bench/runner.py`**: Reads live `backend_rss_gb` from `/nadia/telemetry` so already-loaded over-budget models cannot falsely pass.
- [x] **`catalog/models.yaml`**: Fixed `gemma-4-e4b` to `arch: dense` (Per-Layer Embeddings, 8B total / 4.5B effective).
- [x] **UX / Docs**: Labeled calculated `tok/s` values as formula estimates (`Est tok/s**`), distinct from measured benchmarks, and added `Src` column (`HF`/`local`/`manual`).
- [x] **`catalog/models.yaml`**: All 46/46 catalog entries now include verified `hf_repo` download links.

### P2 — Service-Oriented Architecture Evolution (from `SERVICE_ARCHITECTURE_REVIEW.md`)

- [x] Split all 6 layers into standalone public repositories orchestrated by `NADIA` in embedded mode by default:
  - [`nadia-profiler`](https://github.com/betosalvestrini/nadia-profiler), [`nadia-router`](https://github.com/betosalvestrini/nadia-router), [`nadia-compute`](https://github.com/betosalvestrini/nadia-compute), [`nadia-memory`](https://github.com/betosalvestrini/nadia-memory), [`nadia-vision`](https://github.com/betosalvestrini/nadia-vision), [`nadia-voice`](https://github.com/betosalvestrini/nadia-voice).
- [x] Kept speculative decoding & KV checkpoint contracts backend-local inside `nadia-compute`.
- [x] Added capability flags (`BackendCapabilities`) and explicit dispatch/residency planning.
- [x] Add formal ADRs under `docs/decisions/` (`0001`–`0006` + `README.md`) and automatic Bearer-token authentication on non-loopback binds (`src/nadia/server/auth.py`).

### Real-Engine Findings (Windows ARM64, `llama.cpp b13721`, `Llama-3.2-3B-Instruct-Q4_K_M.gguf`)

- **Fixed**: Added `-np 1` (single-slot edge default instead of auto 4 slots) and `--no-repack` on tight free RAM (`disk_gb * 2.0 > available_ram_gb`). Model load time dropped from `>45s` to **`14.2s`**.
- **Verified**: `nadia serve` -> `/health` -> `/v1/models` -> `/nadia/telemetry` -> `/v1/chat/completions` returned a real answer: *"RAM bandwidth refers to the rate at which data can be transferred between the CPU and RAM, measured in gigabytes per second (GB/s)."*
- **Measured reality**: On a Qualcomm Snapdragon ARM64 laptop with **92.7% RAM used (`1.14 GB` free after load, `backend_rss_gb: 3.90 GB`)**, prompt eval measured **15.60 tok/s** and decode measured **0.31-0.66 tok/s**. `nadia bench` correctly returned **FAIL** on the `>= 6.0 tok/s` and RSS budget gates instead of falsely passing!

### P3 — Methodology, Claim Discipline & Validation (from 2026-12-26 Reviews)

- [x] **`nadia-compute` (`qnn.py`)**: `htp_ready` is now True ONLY when a QNN execution provider is actually registered/reported by ONNX Runtime (`htp_dll_present` reported separately).
- [x] **`nadia-compute` (`qnn.py`)**: Added `inspect_qnn_model_providers()` so benchmark outputs report configured providers honestly instead of blindly labeling results as NPU.
- [x] **`NADIA/tests/test_phase15.py`**: Added concurrency serialization (`qnn_lock`) and error-recovery tests for `/v1/chat/completions`.
- [x] **`NADIA/benchmarks/run_suite.py`**: Committed single reproducible benchmark script (SHA-256, power scheme, git commit, 1 warm-up + 5 measured runs, median/min/max/stdev, single-variable ablation, single-client Ollama comparison, and 20-question text-index retrieval + abstention eval).
- [x] **Claim & status corrections**: Distinguished implementation status vs. validation/acceptance status in `ROADMAP.md`, restored the simulated low-RAM 3B failure, removed cross-model/cross-tool Ollama comparisons, attributed `--no-repack` RAM savings accurately, and labeled `OpticalMemoryIndex` tests as text-index retrieval (no image OCR yet).
- [ ] **Physical 4 GB Linux acceptance gate**: Sustain `>= 6 tok/s` for 30 minutes on genuine 4 GB Linux hardware with zero OOM kills or swap stalls (required before marking Phase 1 `ACCEPTANCE_PASSED`).
- [ ] **Real image/OCR & voice end-to-end pipelines**: Phase 4 work beyond current contracts and text-index retrieval.
- [x] **Version tags / 5-run 1B & fair 8B + live gateway reliability**: Added `benchmarks/run_1b_8b_gateway.py` (5-run 1B CPU vs OpenCL, fair 5-run 8B with `--reasoning-budget 0` on both sides, live SSE/concurrency/cancel/3-of-3 recall verification), reconciled `PHASE1_REPORT.md` / `BENCHMARKS.md`, and published `PHASE1_5_REPORT.md`.
- [x] **Version tags (`v0.1.0` & `v0.2.0`)**: Annotated tags pushed across all 7 repos for reproducible downstream installs.

### P4 — 2026-12-26 Updated Repository Review Tracker

- [x] **Clarify Phase 2 opening verdict & Layer 4 scorecard**: Explicitly separated (a) direct real-slot `KVT2` (`7.28×`), (b) Gateway cold-restart E2E (`5.92×` async `KVT2`, `3.81×` `NKV2`), and (c) cold-vs-warm latency.
- [x] **Full Gateway E2E at `KVT2` `K=0.50/4b, V=0.25/4b`**: Verified live with `async_save=true` (`5.92×` on `326.2 MiB` slot, `/health <= 278.7 ms`, `3/3` recall, `DELETE` verified).
- [x] **Async & atomic KV session persistence**: Sibling `*.tmp.*` + `os.replace()`, startup `cleanup_stale_tmp_files()`, `GET/DELETE /nadia/sessions/jobs/{job_id}`, cooperative `SessionSaveCancelled`.
- [x] **Broader KV quality battery (10 facts + JSON + summary vs `f16`)**: `10/10` facts & `4/4` JSON across `f16`, `KVT2 5.1×/7.3×` configs, and recommended default `q4_0 + NKV3 zstd`.
- [x] **`BitNet b1.58 2B4T TQ2_0` task-quality audit vs `Llama 3.2 3B`**: Honest negative finding recorded — `bitnet-2b4t-tq2_0.gguf` on generic `llama.cpp b13721` looped (`0/10` usable vs `Llama 3B` `8/10`).
- [x] **Multi-prompt `ngram-mod` sweep (6 prompts)**: Measured `0.88×–1.35×` across 4 editing + 2 prose prompts (plus earlier `1.55×` `CONTEXT_CODE`).
- [x] **5-min `Qwen3-30B-A3B` sustained soak + ACPI thermal telemetry**: `54` reqs, `30.89 tok/s` med, `+8.9%` drift (no throttling), `78.05 °C` peak, `0` errors.
- [ ] **Still open (hardware/compiler-blocked)**: Physical 4 GB Linux 30-min soak (`Phase 1 ACCEPTANCE_PASSED`) and native C++ `SubTernary` (`>= 2.5–4.24×` general-prose CPU speedup).

### Already Addressed Since Commit `1f22410` (in `28ba0bf`)

- [x] Aligned `README.md`, `docs/ROADMAP.md`, and `docs/NADIA_HYPOTHESIS.md` to the **6-layer / 5-phase** architecture.
- [x] Added **Layer 5 Optical Recall** (`OpticalMemoryIndex`, `recall_archived_context` tool schema, and OCR sidecar catalog) and **Layer 6 Voice** sidecar catalog (`nadia sidecars list`, `nadia sidecars stack`).
- [x] Added Gate 5 (`evaluate_optical_recall_gate`) and Gate 6 (`evaluate_voice_loop_gate`).
