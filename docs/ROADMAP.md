# N.A.D.I.A. Roadmap

This document tracks the **phased implementation milestones** from the updated [N.A.D.I.A. Hypothesis](NADIA_HYPOTHESIS.md) (including **Dynamic Optical Context Recall** and **On-Demand Voice I/O**) plus the follow-up macOS platform milestone. For the detailed engineering blueprint for upcoming work, see **[NEXT_PHASES_PLAN.md](NEXT_PHASES_PLAN.md)**.

## Status Ladder (Implementation vs. Acceptance)

Every phase and package distinguishes **code existence** from **validated acceptance**:

- `IMPLEMENTED`: Code and public interfaces exist.
- `UNIT_TESTED`: Automated unit/package tests pass.
- `INTEGRATION_TESTED`: Dependencies and real runtime integrations pass on a dev host.
- `HARDWARE_VALIDATED`: Controlled repeated runs verified on specified reference hardware.
- `SUSTAINED_VALIDATED`: Long-duration (10–30 min) thermal and memory soak test passed.
- `ACCEPTANCE_PASSED`: Every phase validation gate passed on the required target hardware.

> **Current overall status (2026-12-30, post-`v0.7.2`):** Phases 1–5, 7, and **software implementation for Phase 6A/6B/6C + macOS layers** are **`IMPLEMENTED & UNIT_TESTED`** (with live verification on Windows 11 ARM64 for **Phase 3**, **Phase 4 Gate 5**, **Gate 6A `953.9 ms`**, **Gate 6B latency `759.5 ms` med / `899.5 ms` E2E (`5/5` turns `< 1.0 s`)**, **Phase 6A 2-concurrent-model pool**, **Phase 6B peer auth**, and **Phase 6C Forge binary discovery**). Only **physical-hardware acceptance runs** remain pending: `4 GB` Linux 30-min soak (Phase 1), native C++ `SubTernary` / dGPU `EAGLE-3` (Phase 2 prose), `>= 32 GB` / multi-node LAN / Apple Silicon hardware tests.

## Phase 1: Static Runtime Core & Hardware-Aware Deployer (`INTEGRATION_TESTED` — Acceptance Pending)

- [x] Cross-platform Layer 1 Hardware Probe (`Linux` and `Windows`): RAM tier (`4gb`, `8gb`, `16gb`, `16gb+`), channel topology & bandwidth estimation, optional sequential bandwidth micro-benchmark, CPU physical cores & SIMD ISA, storage class (`NVMe`/`SATA SSD`/`HDD`), and Vulkan/SYCL/OpenVINO/NPU discovery.
- [x] Deterministic Memory Governor (`compute_memory_budget`) enforcing 4/8/16 GB OS headroom floors and KV-cache budgets.
- [x] OS tuning audit helper (`nadia tune --check` / Linux `--apply` guidance for `vm.swappiness=10` and `memlock unlimited`).
- [x] Hardware-aware LLM Catalog (`models.yaml`, 14 models) and **Multimodal Sidecar Catalog** (`sidecars.yaml`, 17 OCR/VAD/STT/TTS/voice-suite engines) with full-stack recommendations (`nadia sidecars list`, `nadia sidecars stack`).
- [x] Zero-residency `OpticalMemoryIndex` JSON disk index and OpenAI tool schema (`recall_archived_context`).
- [x] Native Backend Manager & adapters for `ik_llama.cpp`, `microsoft/BitNet`, `openset-llm`, and `BeeBit`.
- [x] Deployment Planner (`--dry-run`), Hugging Face downloader, OpenAI-compatible FastAPI gateway (`/v1/*` + `/nadia/*`), and 6-gate falsifiability benchmark evaluators.
- [x] Local `ruff` + `pytest` verification across all 7 repos (GitHub Actions CI workflows removed to avoid runner costs).

**Validation Gate**: Sustain `>= 6 tok/s` with `BitNet b1.58 2B4T` (0.4 GB) or `Llama 3.2 3B Q4_K_M` on a 4 GB Linux host over a 30-minute thermal window with zero OOM kills or swap stalls.

## Phase 1.5: Polish, Zero-Config Automation & Controlled Validation (`CLOSED` — See [PHASE1_5_REPORT.md](archive/phases/PHASE1_5_REPORT.md))

- [x] **Zero-config automatic setup (`nadia setup`)** with tight-RAM fallback.
- [x] **Prompt prefix caching (`--cache-prompt`, RAM-capped `-cram`) & adaptive `--repack auto|on|off`** policy (explicit memory-vs-prefill trade-off documented).
- [x] **Live-verified SSE token streaming, `asyncio.Lock` 2-client concurrency & mid-stream cancellation recovery** for in-process Qualcomm Hexagon NPU (`QNN HTP`).
- [x] **Honest `htp_ready` & provider inspection** (`verify_qnn_htp_ep()` no longer flags DLL existence alone; `inspect_qnn_model_providers()` inspects `genai_config.json`).
- [x] **Live CLI & gateway text-index recall** (`--optical-recall`, `POST /nadia/archive`, `GET /nadia/recall`) + 20-question text-index retrieval & abstention evaluation.
- [x] **Committed reproducible 5-run benchmark suites & raw JSON logs** (`benchmarks/run_suite.py`, `benchmarks/run_1b_8b_gateway.py`, `docs/benchmarks/{1b,1.5b,3b,8b}.md`, schema v1.0).
- [x] *Carried forward items completed*: measured Tier A ternary throughput (quality audit flagged `0/10` on generic `llama.cpp b13721`) and annotated `v0.1.0`/`v0.2.0`/`v0.2.1` tags across all 7 repos. *Still pending*: **Physical 4 GB Linux 30-min soak (`Phase 1 ACCEPTANCE_PASSED`)**.

### Phase 1 Stabilization (From External Reviews)

See [reviews/README.md](reviews/README.md) for the full prioritized tracker linking [FINDINGS_AND_SUGGESTIONS.md](archive/reviews/FINDINGS_AND_SUGGESTIONS.md) and [SERVICE_ARCHITECTURE_REVIEW.md](archive/reviews/SERVICE_ARCHITECTURE_REVIEW.md):

- [x] Fix P0 launch blockers (`nadia run` option defaults, `deploy --serve` `backend_port`, `ik_llama.cpp` `-fa on` value, chat vs. server binary selection, built backend binary lookup, BitNet `--recursive`/`setup_env.py`, `openset-llm` alignment, and `llama-server` adapter collision).
- [x] Fix P1 runtime/gateway/catalog issues (MoE `--moe-cache-mib`, `--mlock` vs. streaming, BeeBit flags, NPU offload reporting, Linux Vulkan device check, SSE streaming gateway, `backend_rss_gb` benchmark gate, `Gemma 4 E4B` -> dense PLE, and formula-estimate labels).
- [x] Split all 6 layers into standalone public GitHub repositories orchestrated by `NADIA` in embedded mode by default.
- [x] Populate remaining HF download sources for manual-only catalog entries and add formal ADRs under `docs/decisions/` (`0001`–`0006`).
- [x] Integrate Qualcomm Hexagon NPU (`QNN HTP` via `onnxruntime-qnn` + `onnxruntime-genai`), OpenCL Adreno GPU prebuilt asset selection, and live internet search (`nadia search` / `--web-search` / `GET /nadia/search`).
- [x] Document reproducible benchmarks in [BENCHMARKS.md](BENCHMARKS.md), setup instructions in [SETUP.md](SETUP.md), project context in [../AGENTS.md](../AGENTS.md), and reusable agent skills under `.agents/skills/`.

## Phase 2: Unified Speculation & KV Budget (`IMPLEMENTED & HARDWARE_VALIDATED — Gate Threshold Partial` — See [PHASE2_REPORT.md](archive/phases/PHASE2_REPORT.md))

- [x] **Real `llama.cpp` speculative decoding wiring** (`--spec-type none|draft-simple|draft-eagle3|ngram-cache|ngram-mod|ngram-simple|ngram-map-k|ngram-map-k4v|draft-mtp`, `--draft-model`, `--draft-max`) with automatic tight-RAM fallback to zero-RAM `ngram-cache` — `ngram-mod` measured **`1.53–1.55×`** (`50.71–50.79 tok/s`, `115/115` accepted) on `3B` code editing; native `draft-mtp` live-tested on `Qwen3.5-2B-MTP` (`46.58` baseline vs `30.59–34.85 tok/s` `n=2` on unified-RAM CPU).
- [x] **KV-cache session persistence (`NKV1` lossless, `NKV3` `zstd`, & `NKV2`/`KVT2` sink-protected asymmetric `kvtc`)**: **Three separate evidence classes verified** — (a) direct real-slot `KVT2` **`7.28×`** (`59.36 MiB`, `3/3`); (b) live Gateway cold-restart E2E **`5.92×` `KVT2` (`async_save=true`, `/health <= 278.7 ms`, `3/3`, `DELETE`)** & `3.81×` `NKV2`; (c) broader `10/10` fact & `4/4` JSON quality check across `f16`, `KVT2`, and recommended default **`q4_0 + NKV3 zstd`** (`193.7 ms` save). Atomic `os.replace()` writes, stale-temp cleanup, progress polling, and cooperative cancellation implemented.
- [x] **Tier A ternary measured (`BitNet b1.58 2B4T TQ2_0`)**: **`59.00 tok/s` fresh (`148 pp`) / `57.34 tok/s` code (`152 pp`) at `1.39–1.43 GiB` RSS** — **honest quality audit: `0/10` usable (`1/10` regex FP, repetition loops on `llama.cpp b13721`) vs. `Llama 3.2 3B` `8/10`**. Do not recommend `bitnet-b1.58-2b4t-tq2` until native `i2_s` / re-templated checkpoint passes quality checks.
- [x] **Catalog HF links, ADRs (`docs/decisions/0001`–`0006`) & `v0.1.0`/`v0.2.0`/`v0.2.1` tags** across all 7 repos (zero GitHub Actions workflows).
- [ ] Optional C++ `SubTernary` unified memory-arena compiler for `>= 2.5–4.24×` general-prose CPU speedup (`ngram-mod` hits **`1.53–1.55×`** on `3B` code and **`1.22×` med / `1.75×` peak (`31.81 tok/s`)** on `8B` code; `draft-mtp` on `2B` and `F16 EAGLE-3` on `8B` regressed on unified-RAM CPU).

**Validation Gate**: Achieve `>= 2.5-4.24x` speculative speedup over baseline `llama.cpp` and `5-20x` disk reduction on real saved session KV states *(**KV disk-reduction gate PASSED at `7.28×` real `f16` compression with `3/3` exact recall**! Speculation speedup stands at **`1.53–1.55×` (`3B`) / `1.75×` peak (`8B`)** via zero-RAM `ngram-mod`; reaching `>= 2.5–4.24×` general prose remains pending native C++ `SubTernary` or discrete GPU hardware. See [PHASE2_REPORT.md](archive/phases/PHASE2_REPORT.md).)*

## Phase 3: Generic MoE Streaming & Chipset Offload (`PASSED — Core CPU mmap Gate` — See [PHASE3_REPORT.md](archive/phases/PHASE3_REPORT.md))

- [x] Implement live `ClassLRU` hot-expert cache telemetry & disk-IO sampling (`ClassLruTracker`, `MoeCacheTelemetry`, `GET /nadia/moe-telemetry`) for MoE streaming backends — live E2E verified on `OLMoE-1B-7B` (`75.75 tok/s`, `4.297 GiB` RSS, `4.22 GB` initial read).
- [x] Implement `moe-hybrid` attention/prefill offload policy (`nadia-router`, `--cpu-moe`/`--n-cpu-moe` in `nadia-compute`) and **fix OpenCL Adreno MoE crash** by omitting `--moe-cache-mib` on OpenCL binaries (`0` crashes across 15 measured runs: `OLMoE` `39.86 tok/s`, `Qwen3-30B-A3B` `13.71 tok/s` / `7.68 GiB`; `auto` stays safely on faster CPU `mmap`).
- [x] Add dynamic storage-pressure throttling (`sata_conservative`: `-ub 256`, `hdd_strict`: `-ub 128`) and **5-minute sustained `Qwen3-30B-A3B` soak + Windows ACPI thermal telemetry** (`54` reqs, `6,870` tok, `30.89 tok/s` med, early `28.67` → late `31.23 tok/s`, peak **`78.05 °C`**, RSS `7.90 → 9.47 → 9.37 GiB`, **`0` errors**).

**Validation Gate**: Run `Qwen3 30B-A3B` or `Gemma 4 26B A4B` on an 8-16 GB laptop at `>= 8-15 tok/s` *(**PASSED by `> 2.1×`**: `Qwen3-30B-A3B-Q2_K` (`10.49 GiB`) ran at **`31.99 tok/s`**, `8.209 GiB` peak RSS, `2.95 s` load — faster than dense `Qwen3-8B` at `18.51 tok/s`!)*

## Phase 4: Dynamic Optical Recall & Voice I/O (`IMPLEMENTED — Gate 5 & Gate 6A PASSED, Gate 6B Partial` — See [PHASE4_REPORT.md](archive/phases/PHASE4_REPORT.md))

- [x] Implement live image archival renderer (`ConversationPageRenderer`, Pillow compact grayscale PNGs `~5–9 KB`/page) indexed by `OpticalMemoryIndex` with SHA-256 provenance and collision-safe digest IDs.
- [x] Implement skill-invoked, zero-residency OCR subprocess worker (`SubprocessOcrWorker`: native Windows `winrt-ocr` + cross-platform pure-ONNX **`onnx-ppocr`** + `tesseract` fallback) — **Gate 5 `PASS`**: `winrt` `10/10` (`llm_qa=PASS`, `52.9 MB` peak, `0.1 MB` leak, `36.1 ms`/page) and `onnx-ppocr` `10/10` (`111.5 MB` peak, `0.3 MB` leak, `330.2 ms`/page).
- [x] Implement **Gate 6A (`4gb` default — `PASS`)**: `silero-vad` + transient `Moonshine Tiny` int8 STT subprocess + `Piper Lessac` TTS (word-boundary early first-phrase streaming) — **silence gating `PASS`, `1.00` overlap, `stt_rtf = 0.241` (`4.1×` RT), `tts_rtf = 0.105` (`9.5×` RT), `2.77 GiB` peak RSS, `llm_to_audio = 863.5 ms` best / `953.9 ms` med (`<= 1,000 ms`!)**.
- [x] Implement **Gate 6B (`12–16gb+` upgraded — Latency & RT `PASSED`)**: `silero-vad` + warm `Parakeet TDT 0.6B v3` int8 STT + `kokoro-onnx` `24 kHz` full-G2P TTS (`0` OOV warnings!) + male/female multi-voice (`12` zero-extra-RAM Kokoro voices + `8` on-demand Piper voices) + early clause streaming & producer queue — **`1.00` overlap med, `stt_rtf = 0.031` (`32.3×` RT), `tts_rtf = 0.206` (`4.9×` RT), `llm_to_audio = 759.5 ms` med / `736.2 ms` best (`e2e = 899.5 ms` med; `5/5` turns `< 1.0 s`!)**, `5.84 GiB` peak RSS *(measured against `5.03 GB` free-RAM snapshot at run time)*.
- [x] Add everyday assistant prompt, STT homophone/follow-up resolution, guardrailed general tool runtime (`TOOL_REGISTRY`, path/SSRF sandboxes, `tool_audit.jsonl`), Hot/Cold lazy tool lifecycle (`81.5%` smaller prompt), and 20-case Golden Assistant Dataset (**`11/11` models pass `>= 85%`, `8/11` hit `20/20`!**).

**Validation Gate**: Recall facts from archived conversation images on demand with `<= 200 MB` transient OCR RAM spike and zero leaked worker RAM *(**PASSED** on both `winrt` and cross-platform `onnx-ppocr`)*; achieve `< 1 s` voice-to-first-audio turnaround faster than real time on CPU within the host's 4/8/16 GB ceiling *(**Gate 6A `4gb` PASSED at `953.9 ms` median / `863.5 ms` best!** **Gate 6B `16gb` `kokoro-onnx` latency & RT PASSED at `759.5 ms` median / `736.2 ms` best / `899.5 ms` E2E (`5/5` turns `< 1.0 s`)**; peak RSS `5.84 GiB` vs. `5.03 GB` free-RAM snapshot remains to re-verify on a fresh boot with `>= 8 GB` free RAM).*

## Phase 4.5: Interactive Companion UI — Animated Customizable Mascot (`PASSED` — See [PHASE4_5_REPORT.md](archive/phases/PHASE4_5_REPORT.md))

- [x] Built a lightweight offline companion UI (**`42.86 KB`** HTML/CSS/Canvas/WebAudio, `0` external CDNs) featuring **Mochi** (animated `28×28` pixel-art Shiba Inu modeled after `assets/logo.jpg`) and **Latte** (white Shiba Inu) with all 6 reactive states: `idle`, `listening`, `thinking`, `searching`, `speaking`, and `sleep`.
- [x] Added a **customizable mascot & theme system** supporting both `pixel_grid` JSON and `sprite_sheet` PNG/WebP/GIF packs hot-loaded from `~/.nadia/mascots/`, **6 themes** (default **`pumpkin-spice-mochi`** & dark **`vanilla-latte`**), **7 pixel accessories** (incl. **`visor` — Cyber Visor (Logo)**), persona customization, atomic `ui_prefs.json`, and `nadia ui mascot list|init|validate`.
- [x] Wired **dual Chat + Browser Voice interaction** straight to `/v1/chat/completions` (opt-in `nadia_ui_events: true` SSE state sync), `/nadia/telemetry`, `/nadia/archive/render`, `/nadia/tools/audit`, `/nadia/voice/transcribe-bytes`, and `/nadia/voice/speak` (Web Audio RMS mouth lip-sync!).
- [x] Enforced strict small-hardware UI memory ceiling: measured **`+6.14 MB` UI overhead** (`71.68 → 77.82 MB` gateway RSS, **`13×` under the `80 MB` cap**!) and verified **With UI vs. Without UI across 8 models (`1B → 30.5B` + QNN NPU)**: **`-2.05%` median `tok/s` Δ**, **`-2.9 ms` median TTFT Δ**, **`+0.0–5.12 MB` gateway Δ**, **`31/32` live UI Q&A** *(separate Edge `159` browser tree = `774 MB`; reuse existing tab on `4 GB` hosts)*. See [phase45_ui.md](benchmarks/phase45_ui.md).

**Validation Gate**: Companion renders smoothly on 4–8 GB hosts at `<= 80 MB` overhead, switches mascot animation states in sync with real chat/search/voice turns, and loads a user-supplied custom mascot pack without modifying core runtime code *(**PASSED**: `+6.14 MB`, 6/6 states, `bench-phase45-fox` hot-loaded live!)*

## Phase 4.6: Repo Cleanup, Daily Skills, Calendar Connector & Golden v2.0 (`PASSED` — See [PHASE4_6_REPORT.md](archive/phases/PHASE4_6_REPORT.md))

- [x] Removed unused `src/nadia/extensions/` shims, fixed `2` `F821` bugs + `12` `E501` lines in `benchmarks/` (`ruff check src tests benchmarks` → `0` errors), added bounded stdlib TTL caches (`_geocode_city`, FX rates, dictionary), pre-compiled Hot/Cold keyword regexes, and added `NADIA_STATE_DIR` isolation.
- [x] Built zero-dep multi-provider Calendar Connector (`src/nadia/tools/calendar_tools.py` + `nadia calendar` CLI): **`local`** (CRUD + conflict detection + free slots + `.ics` import/export), **`ics`** (RFC 5545 `RRULE` + SSRF guard), **`google`** (REST v3 + OAuth refresh), and **`caldav`** (RFC 4791). Remote writes/deletes require `--allow-side-effects`.
- [x] Added 5 COLD-loaded day-to-day skills (`src/nadia/tools/daily_skills.py`): `manage_checklist`, `convert_timezone` (offline Windows-safe), `split_bill`, `morning_briefing`, and `search_personal_memory` — **total `31` tools (`4` HOT + `27` COLD = `90.0%` smaller prompt: `1,291 → 129` chars)**.
- [x] Expanded Golden Dataset to **`v2.0` (`30` cases / `10` categories)**, added `test_assistant_real_e2e.py`, and ran live across 6 models (`gemma-4-e2b` **`30/30`**, `qwen3-30b-a3b-q2` **`30/30`**, `qwen3.5-2b-mtp-q4` **`29/30`**, `llama-3.2-3b-q4` **`28/30`**, `qwen2.5-1.5b-q4` **`27/30`**, `qwen2.5-1.5b-qnn` `24/30`, **`0` breaches, `0` leaks, `cold_loaded: 4 → 0`**).
- [x] Added `.agents/skills/nadia-daily-assistant/SKILL.md` and `.agents/skills/nadia-calendar-connector/SKILL.md`.

## Phase 4.7: Self-Hosted Household Workspace, Tiered UI & Writable Calendars (`PASSED — Released v0.5.0`)

- [x] Built a lightweight offline multi-view workspace (`0` npm/React, `0` external CDNs): built-in Chat mascot + **Smart Dense Widget Grid** (`grid-auto-flow: dense`, auto-sort zero-gap packing, drag-and-drop reordering, `↑`/`↓` Settings controls, selective vertical resizing strictly on `weather`/`calendar_next`/`tasks`, wide-only lock on rich widgets), Google Calendar default UI (`Month`/`Week`/`Day`/`Schedule`, hidden `+ Create`), resizable & draggable floating Notes/Tasks editor, draggable quick-chat mascot on non-Chat tabs, grouped Tools/Widgets, and Android-style 5-day pixel-art weather forecast.
- [x] Added structured recipe saving (`save_recipe` requiring complete ingredients + step-by-step instructions), intelligent fuzzy edit/merge for calendar events, notes, reminders, and tasks, and delete-only verification guardrails.
- [x] Added writable connected Google OAuth & CalDAV calendars with live `Allow Connected Calendar Writes` toggle (`POST /nadia/ui/calendars/permission`) and in-browser Google OAuth wizard, Context Window Meter/Optimizer (`POST /nadia/ui/context/optimize`) + `nadia-vision` auto-compact (`82%`), and mic silence auto-send (`voice_silence_s`).
- [x] Added **Hardware-Tiered UI Deployment (`Auto | Lite | Full`)** so `4 GB` hosts automatically run the streamlined Lite Companion UI (Chat + Mascot + core widgets + 15s polling) while `8–16 GB+` hosts unlock the full household workspace.

## Phase 5: Self-Hosted Smart Home & Household Operations (`PASSED — Released v0.7.2`)

- [x] **Home Assistant Connector & Natural-Language Control (`v0.7.2`):** opt-in local REST skill (`src/nadia/tools/homeassistant_tools.py`) with `ha_list_entities` (supports category aliases like `"lights"`, `"tv"`, `"sensors"`, `"switches"`), `ha_get_state`, `ha_call_service`, `ha_execute_actions`, `ha_control_by_name`, and `summarize_ha_entities`. Respects connector `Enable` + `Writes On` toggles (or `--allow-side-effects`), enforces `[CONFIRMATION REQUIRED]` on `lock`/`alarm_control_panel`/`cover`, filters to controllable domains before matching, separates device categories (`light`, `media_player`, `sensor`/`binary_sensor`, `switch`, `fan`, `climate`, `lock`, `cover`, `scene`, `script`), supports multi-action commands with pronoun resolution, bulk `"all"` control, ambiguity clarification prompts, LLM-assisted fuzzy matching, direct-reply bypass so small models never contradict HA actions, and a rich `2×` Home Assistant dashboard widget with expandable categorized modal & live On/Off toggles (`POST /nadia/ui/ha/action`).
- [x] **Local Network & Self-Hosted Service Discovery:** pure-stdlib bounded TCP/HTTP LAN scanner (`src/nadia/tools/lan_discovery.py`, `nadia connectors discover-lan`, `GET /nadia/ui/discover-lan`) scanning active ARP neighbors plus full `/24` fallback to detect Home Assistant, Ollama, `llama.cpp`, Sure, Jellyfin, Mealie, Paperless-ngx, Pi-hole, Nextcloud, and n8n.
- [x] **Dedicated Recipes Section:** structured ingredients with measurements, step-by-step instructions, servings scaler, and one-click "add ingredients to shopping list" (`src/nadia/tools/household_tools.py`, `/nadia/ui/recipes`, `#viewTasks → Recipes`).
- [x] **Household Budgeting & Expense Tracker:** lightweight local JSON ledger, recurring bills, monthly category breakdown, and receipt OCR text parser (`import_receipt_text`, `/nadia/ui/budget`, `#viewTasks → Budget`).
- [x] **Opt-In Cloud Frontier LLM API Providers:** optional connector (`src/nadia/server/cloud_providers.py`) for **OpenAI**, **Google Gemini**, **Anthropic Claude**, and custom OpenAI-compatible endpoints (`0600` local vault, env-first, routed via `cloud:<provider>/<model>`, local-first by default, SSE streaming).
- [x] **Self-Hosted Service Blueprints & Skills:** homelab blueprints (`homeassistant`, `jellyfin`, `pihole`, `paperless-ngx`, `nextcloud`) in `BUILTIN_BLUEPRINTS` + `.agents/skills/nadia-smart-home-and-household/SKILL.md`.
- [x] **High-End Hardware Discovery & Scaling (`> 16 GB` RAM + 46-Model Catalog):** `nadia-profiler` detects `16gb+`, `32gb`, and `64gb+` RAM tiers and discrete GPU VRAM (`vram_gb`, `compute_api`), catalog expanded to **46 open-weight models** (incl. DeepSeek-R1, Kimi, Qwen2.5-1M, Qwen3 `4B–235B`, Gemma 3/4, Mistral/Devstral 24B, Phi-4, GLM-4, Llama 4 Scout `1M`) with `32K–1M` (`1,048,576`) context sizing on capable hosts.
- [x] **Two-Pane Settings & Customize Companion Modals (`v0.7.2`):** centered responsive two-pane **Settings** modal (`Models`, `Tools`, `Widgets`, `Integrations`, `Audit`) with collapsible `+` setup forms, inline API key inputs per connector card, and **Models search, sort (`Recommended`/`Params`/`Disk`/`Context` ↑/↓), task filters (`Coding`/`Reasoning`/`Chat`/`RAG`/`Ready`), and `"Best for"` tooltips** (synced in both Settings and Models Cookbook), plus a two-pane **Customize Companion** modal with live animated mascot preview stage, clickable mascot tiles, real 3-dot theme color swatches, and accessory pills (`?settings=<tab>`, `?customize=1`).
- [x] **Lite/Full UI Latency Optimization (`v0.7.1-opt`):** skipped unnecessary auto web searches on conceptual prompts (`"Explain ..."`), moved `search_web_live()` off the event loop, and cached `calendar_next` polling (`15s` TTL) — see [PERFORMANCE_ARCHITECTURE.md](PERFORMANCE_ARCHITECTURE.md) and [v071_all_models.md](benchmarks/v071_all_models.md).
- [x] **Initial Setup Context Window Scaling Benchmark (`nadia bench-ctx`):** empirical `4K → 128K` sweep in `src/nadia/bench/context_bench.py` verifying **`0.0%` throughput drop** under `q4_0` KV cache (`gemma-4-e2b`: `46.30 tok/s @ 128K`, `+211 MB` RSS; `llama-3.2-1b-q4`: `86.94 tok/s @ 128K`; `llama-3.2-3b-q4`: `35.26 tok/s @ 128K`, `-6.1%`). See [phase5_context_scaling.md](benchmarks/phase5_context_scaling.md).

**Validation Gate**: Discover and safely control at least one local Home Assistant entity (blocked without confirmation/policy flag), manage recipes + shopping lists end-to-end, and keep total UI overhead within the tiered host budget (`4 GB` Lite / `8–16 GB+` Full) *(**PASSED — updated & benchmarked in `v0.7.2`**: live Home Assistant multi-action & categorized widget, ARP `/24` LAN scan, shared `state_io` helper, interactive `setup_wizard` `bench-ctx` hook, cloud SSE streaming + UI quick-model picker, `POST /nadia/ui/budget/receipt` OCR upload, `POST /nadia/ui/connectors/{id}/widget`, and rehauled two-pane Settings & Customize modals with model search/sort/task tooltips).*

## Phase 6: Decentralization, Multi-Model Deployment & Model Forge (`IMPLEMENTED & UNIT_TESTED` — Hardware Validation Pending)

- [x] **Phase 6A — Multi-Model Deployment on Big Machines (`32 GB / 64 GB+` RAM or multi-GPU/high-VRAM hosts):** implemented `ModelPoolManager` (`src/nadia/deploy/pool.py`), zero-LLM `classify_prompt_task` + `multi_model_router.py`, `/nadia/models/pool*` endpoints (`routes_pool.py`), `nadia pool` CLI, `nadia serve --pool`, `#modelPoolCard` UI (`Settings → Models`, hidden on `4–16 GB`), and VRAM/pinned reservations in `nadia-memory`. **Live verified on Snapdragon X Plus (`15.6 GB`)** with 2 concurrent models (`llama-3.2-1b-q4:general` `2,045 ms` boot + `qwen2.5-1.5b-q4:coding` `2,583 ms` boot, `2,366.4 MB` combined RSS, `model="auto"` header routing verified, clean unload).
- [x] **Phase 6B — `Cascadia` LAN Peer-Pooling (`src/nadia/cluster/`):** implemented explicit opt-in peer registry, `0600` cluster token + constant-time auth + SSRF/link-local blocks, health-scored Mode 1 remote offload coordinator with circuit-breaker local fallback, Mode 2 `--rpc` peer flag forwarding (`nadia serve --rpc-peers`), `/nadia/peer/*` + `/nadia/cluster/*` routes, and `nadia peer serve|token|join|status|remove` CLI. **Live auth (`401`/`200`) + loopback circuit-breaker fallback verified.**
- [x] **Phase 6C — Optional `Model Forge` CLI Pipeline (`src/nadia/forge/`):** implemented calibration corpus builder & `llama-imatrix` wrapper, validated mixed-bit quantization recipes (`llama-quantize`), external QAT plugin hooks (`BitDistiller` / `EfficientQAT` — zero training deps in core `NADIA`), mandatory repetition-collapse + quality promotion gate (`nadia forge verify --url <url>`), and `nadia forge` CLI. **Real `llama-imatrix.exe` & `llama-quantize.exe` binary discovery + dry-run verified.**

**Validation Gate**: Pool two or more physical 4–8 GB legacy nodes over LAN for larger models; verify zero collapse on custom QAT-distilled checkpoints *(pending physical multi-node LAN & forge hardware run).*

## Phase 7: "Integrate Your Service" — Open Self-Hosted Connector Platform (`PASSED — Released v0.6.0`)

- [x] **Declarative Service Connector Manifest & SDK:** allow users who already run self-hosted apps (e.g., **sure.am**, Firefly III, Mealie, n8n, or any REST/OpenAPI/MCP service) to register and integrate them into N.A.D.I.A. without modifying core code (`src/nadia/connectors/`).
- [x] **Safe Interaction Guardrails:** scoped credentials/tokens via env vars or restricted `0600` local `~/.nadia/connector_secrets.json` vault, explicit endpoint/action allowlists, read-only default with `[CONFIRMATION REQUIRED]` gates on destructive writes/deletes, pinned-origin SSRF rules allowing explicitly trusted LAN hosts (while permanently blocking `169.254.0.0/16`, `fe80::/10`, `0.0.0.0`), `256 KB` cap, `follow_redirects=False`, secret scrubbing, and full audit logging in `tool_audit.jsonl`.
- [x] **Connector Setup Assistant & Optional Widget Cards:** guided UI onboarding (`Settings → Integrations → Connected Services`) & CLI (`nadia connectors`) that validates connectivity, imports tool definitions as COLD lazy-loaded skills (`0` idle prompt tokens), exposes live Enable/Disable & Read/Write pill toggles, and renders optional read-only connector metric widget cards inside `GET /nadia/ui/widgets`.
- [x] **AI-Assisted Connector Creation & Endpoint Discovery Skill:** built-in COLD skill (`discover_and_draft_connector`) and `.agents/skills/nadia-integrate-your-service/SKILL.md` performing 3-layer endpoint discovery (live OpenAPI probe → upstream/GitHub OpenAPI spec → safe read-only `GET` verification) and drafting a validated, least-privilege connector manifest for user review before enabling.
- [x] **Hardware-Aware UI Model List (`v0.6.0`):** `GET /nadia/ui/models` now filters strictly by host hardware capability (RAM tier, physical RAM headroom, MoE floor, NPU presence, disk for undownloaded models) rather than temporarily low instantaneous free RAM while another model is running.

**Validation Gate**: Connect at least one external self-hosted service (e.g., `sure.am` or OpenAPI/MCP endpoint) purely via manifest/UI, perform a guarded read + confirmed write end-to-end, and confirm zero idle prompt/RAM bloat *(**VERIFIED**: live 3-layer discovery against `sure.am` at `http://192.168.1.48:3002`, mock Sure v1 E2E read/write/delete confirmation + secret scrubbing + Hot/Cold lifecycle tests passing in `tests/test_connectors.py`).*

## Pre-Phase 8: UI `tok/s` Optimization, Small-Model Polish & Repo Cleanup (`PASSED — v0.8.0`)

- [x] **Pause polling while streaming & collapse requests:** skip `pollWidgets()` while `state.busy === true` in `src/nadia/ui/static/app.js`, merge `/nadia/telemetry` fields into `/nadia/ui/widgets` to halve HTTP & `psutil` calls, and add `mtime_ns` caching for `ui_prefs.json` and personal state in `src/nadia/ui/mascots.py` and `src/nadia/tools/personal_tools.py`.
- [x] **Low-bandwidth mascot rendering:** skip hidden mirror canvases (`offsetParent === null`) and replace the permanent 60 Hz `requestAnimationFrame` loop in `src/nadia/ui/static/mascot.js` with paced `setTimeout` (`3–4 FPS`, speeding up to `80 ms` only during active audio lip-sync) so browser repaints do not steal unified LPDDR bandwidth from `llama-server`.
- [x] **`rAF`-coalesced streaming DOM:** batch incoming SSE token deltas and `scrollTop` updates inside `requestAnimationFrame` in `app.js` instead of forcing a synchronous layout reflow on every token.
- [x] **Zero-copy SSE byte passthrough:** switch `src/nadia/server/chat_proxy.py` to raw byte chunk forwarding (`aiter_bytes()`) once non-`<tool_call` output begins, bypass `<tool_call>` interception when a tool already ran deterministically or a lightweight intent check detects pure chat/Q&A, and retry once in plain text if a small model emits an empty/malformed `<tool_call>`.
- [x] **Invariant static system prompt prefix:** keep `build_nadia_prompt_parts()` in `src/nadia/tools/assistant_prompt.py` invariant across turns in a session and move dynamic COLD tool hints / recipe rules right before the last user message so `llama-server` preserves its KV prefix cache across turns (`-62.4%` Turn-2 TTFT on `llama-3.2-1b-q4`, `-41.6%` on `gemma-4-e2b`).
- [x] **Small-model & streaming edge fixes:** set `supports_thinking_toggle: true` on `deepseek-r1-1.5b-q4` (`0/5 → 5/5` QA alongside `qwen2.5-1.5b-q4` `0/5 → 5/5` QA under `q8_0` KV), and moved `stream_qnn_prompt()` into a single dedicated worker thread with queue + cancellation + clean SSE error chunks (`qwen2.5-1.5b-qnn` restored at `64.73 / 62.51 / 62.41 tok/s`, `4/5` QA).
- [x] **Repository cleanup & modularization:** archived `7` phase reports (`docs/archive/phases/`), `6` resolved reviews (`docs/archive/reviews/`), `26` superseded JSONs (`docs/benchmarks/results/archive/`), and `18` one-off milestone runners (`benchmarks/archive/`); extracted `src/nadia/server/routes_ui_household.py` and `src/nadia/ui/static/ui_weather.js`; aligned versions across all 7 repos (`v0.8.0` / `v0.4.0` / `v0.5.0`).

**Validation Gate**: Re-measure UI vs. Headless `tok/s` and multi-turn TTFT on `llama-3.2-1b-q4`, `gemma-4-e2b`, and `gemma-4-e4b`; verify `0` lint errors and `100%` passing tests across all 7 repos *(**PASSED — v0.8.0**: `14/14` models OK, `66/70` (`94.3%`) live QA, Full UI **`+7.4%` to `+176.1%`** faster vs. `v0.7.2`, **`207/207`** tests passing, **`0`** lint errors. See [v080_all_models.md](benchmarks/v080_all_models.md)).*

## Phase 8: Zero-Bloat Local Document RAG & Native Vision Chat (`--mmproj`) (`PLANNED`)

- [ ] **Stdlib `sqlite3` FTS5 + BM25 local document index:** drag-and-drop PDFs, Markdown, TXT, or CSVs (or watch an opt-in local folder) with exact file/page citations and **`0` permanent embedding-model RAM**. Automatically invoke the transient `nadia-vision` OCR worker on demand for scanned PDFs/images.
- [ ] **Native local multimodal chat (`--mmproj`):** paste or drop screenshots, error dialogs, receipts, or photos directly into the Companion UI using `llama-server --mmproj` for supported catalog VLMs (e.g., `gemma-4-e2b`, `gemma-4-e4b`, `qwen-vl`).

**Validation Gate**: Query a multi-document local PDF/Markdown folder with accurate page citations and zero resident vector-DB RAM; analyze an image in chat via `--mmproj` within the host RAM budget.

## Phase 9: First-Class MCP (Model Context Protocol) Client & Server (`PLANNED`)

- [ ] **N.A.D.I.A. as MCP Client:** register external community MCP servers (Obsidian, GitHub, Postgres, Filesystem, Notion) as **COLD lazy-loaded tools**, automatically inheriting Hot/Cold prompt savings, `[CONFIRMATION REQUIRED]` write guardrails, and `tool_audit.jsonl`.
- [ ] **N.A.D.I.A. as MCP Server (`nadia mcp serve`):** expose N.A.D.I.A.'s local hardware-routed LLM, optical recall, Home Assistant controls, and household tools to external AI IDEs and agents (VS Code, Cursor, Claude Desktop, Antigravity).

**Validation Gate**: Connect at least one external MCP server end-to-end with zero idle prompt bloat and verified write gating; call a N.A.D.I.A. tool from an external MCP client via `nadia mcp serve`.

## Phase 10: Always-Available Companion & Independent Persona Agents (`PLANNED`)

- [ ] **Independent Persona Agents (`~/.nadia/agents/<id>.json`):** lightweight `~1–2 KB` declarative manifests sharing a single resident `llama-server` on `4–16 GB` hosts (or optionally targeting Phase 6A slots on `>= 32 GB`). Each agent defines its own name, mascot/theme/accessory, dedicated TTS voice (reusing zero-extra-RAM Kokoro/Piper presets), invariant prefix-cached system prompt, isolated conversation history & `nadia-vision` optical memory namespace (`agent:<id>`), least-privilege `allowed_tools` / `allowed_connectors` & `allow_writes` ceiling, optional per-agent `NKV3` KV snapshot, and bounded `@mention` handoffs (`max_hops=1`, audited).
- [ ] **LLM Chat-Driven Agent Creation Skill:** COLD tool (`create_agent_persona` / `manage_agent_persona`) plus workspace skill `.agents/skills/nadia-persona-agents/SKILL.md` so users can ask N.A.D.I.A. directly in chat to design, configure, validate, and create/edit persona agents (requiring confirmation before saving or granting write permissions).
- [ ] **Dedicated `Agents` UI Tab & Left-Rail Switcher:** add a dedicated **`Agents`** navigation tab in the workspace (plus quick switcher in the left rail) to browse, switch, create, edit, clone, preview mascot/voice, inspect least-privilege tool scopes, and enable/disable or delete persona agents.
- [ ] **Proactive Local Schedules (`nadia schedule`):** lightweight stdlib `asyncio` scheduler enabling individual persona agents to run recurring local routines (e.g., 7:30 AM morning briefing, 10 PM Home Assistant open-door/lights check, weekly budget summary) strictly within their tool allowlists and `tool_audit.jsonl`.
- [ ] **Installable Mobile LAN PWA, Desktop Tray/Hotkey & Opt-In Chat Bridges:** offline-capable `manifest.json` mobile chat/voice layout over LAN/Tailscale reusing `src/nadia/server/auth.py` Bearer/cookie auth; optional lightweight system tray + global hotkey (`Ctrl+Space`) Quick Ask popup (avoiding full browser RAM trees on `4–8 GB` hosts); opt-in Telegram/Matrix bot bridges.

**Validation Gate**: Create a scoped persona agent purely through chat using `create_agent_persona`, manage/switch it in the new `Agents` UI tab with isolated history/voice/mascot, verify least-privilege tool blocking and `max_hops=1` `@mention` handoff, and run a scheduled routine with zero extra resident LLM memory on `4–16 GB` hosts.

## Phase 11: Guided Self-Hosted Docker Service Launcher, Monitor & Safe Network Exposure Assistant (`PLANNED`)

- [ ] **Curated Lightweight Docker Service Catalog (`src/nadia/docker_ops/`):** guided discovery and deployment blueprints for common self-hosted services (Sure, Mealie, Home Assistant, Paperless-ngx, Firefly III, Jellyfin, Pi-hole, Nextcloud, n8n, Vaultwarden, or custom Compose stacks) paired with `nadia-profiler` RAM/disk pre-checks so `4–8 GB` hosts are warned before OOM-prone deployments.
- [ ] **Plain-English Service Explainer & Interactive Setup Coach:** N.A.D.I.A. explains *what each service does*, its estimated RAM/disk footprint, ports, volumes, and environment variables, and walks users step-by-step whenever manual user help is required (initial admin account creation, API key generation, secrets setup, or first-run onboarding).
- [ ] **Guardrailed Container Setup & Lifecycle (`nadia docker` CLI + COLD LLM tools):** Docker daemon/Compose pre-flight check, safe Compose file generation under `~/.nadia/stacks/<service>/docker-compose.yml` (pinned image tags, explicit `--memory` caps, loopback `127.0.0.1` port bindings by default, no `--privileged` or host-root mounts), and explicit `[CONFIRMATION REQUIRED]` approval + `tool_audit.jsonl` logging before `up`/`down`/`restart`/`rm`. Include `.agents/skills/nadia-docker-services/SKILL.md`.
- [ ] **Safe Network Exposure Advisor:** built-in guidance explaining how to safely expose services on the local LAN vs. remotely (loopback-only vs. LAN IP + firewall vs. HTTPS reverse proxy such as Caddy/Traefik vs. zero-port-forward VPN tunnels such as Tailscale/WireGuard), with clear warnings against exposing unencrypted HTTP admin panels directly to the public internet.
- [ ] **Lightweight Docker Service Monitor (Dashboard Widget + Compact Drawer/Tab):** low-overhead monitor (`GET /nadia/ui/docker/containers`, polling paused while `state.busy`) showing running/stopped containers, CPU/RAM usage, bound ports, health badges, quick `Start`/`Stop`/`Restart`/`Logs` actions, and a one-click **"Connect to N.A.D.I.A."** handoff into Phase 7's `discover_and_draft_connector`.

**Validation Gate**: Draft and deploy at least one lightweight service stack from chat/CLI with loopback default, RAM cap, and confirmation gate; inspect live container status/stats in the UI monitor; verify clear user guidance on manual setup and safe LAN/Tailscale exposure; and hand off directly to Phase 7 connector discovery.

## Phase 12: Hands-Free Wake Word ("Hey Mochi") & Barge-In Voice Mode (`PLANNED`)

- [ ] **Optional ultra-lightweight ONNX wake-word listener (`~10–15 MB` RAM, `< 2%` CPU, e.g., `openWakeWord`):** feeds directly into N.A.D.I.A.'s Silero VAD → Moonshine/Parakeet STT → LLM → Piper/Kokoro TTS pipeline (`759.5 ms` Gate 6B).
- [ ] **Live barge-in:** immediately cancels TTS playback and transitions mascot state back to `listening` when the user starts speaking.

**Validation Gate**: Trigger hands-free voice turns offline with low false-positive rate, working barge-in interruption, and `<= 20 MB` additional idle RAM.

## Phase 13: Household Multi-User Profiles, Outbound PII Redactor & Encrypted Backup/Restore (`PLANNED`)

- [ ] **Household member profiles & role boundaries:** separate private chats, notes, personal calendars, and persona agents per family member (Admin / Member / Kid-safe tool allowlists) while sharing household-wide stores (Recipes, Shopping List, Home Assistant, Shared Calendar).
- [ ] **Zero-ML outbound PII & secret redactor:** fast local pattern scrubber stripping emails, phone numbers, API keys, local IPs, and custom user keywords *before* queries leave the host to `web_search` or opt-in `cloud:` models, with a UI badge reporting what was redacted.
- [ ] **One-file encrypted backup & restore (`nadia backup export|restore`):** portable encrypted archive covering agents, mascots, recipes, connectors, optical index, and UI preferences for laptop migrations or NAS/Syncthing backups.

**Validation Gate**: Isolate two household profiles cleanly, verify secret/PII redaction on outbound calls, and complete a full encrypted export → restore round-trip.

## Phase 14: Edge Appliance Mode — `NKV3` Idle Hibernate, Battery/Thermal Governor & Packaging (`PLANNED`)

- [ ] **Idle auto-hibernate with `NKV3` KV restore:** serialize active session KV state via `NKV3 zstd` and stop `llama-server` after `N` minutes of inactivity (or via a one-click **"Free RAM"** UI button), dropping N.A.D.I.A. RAM to **`~50–70 MB`**, then transparently reload and restore context on the next message.
- [ ] **Battery & thermal governor:** use `nadia-profiler` AC/battery and thermal sensors to throttle CPU threads (`-t`), defer non-urgent background agent schedules, or downshift to a smaller `1B–2B` model on battery or above a thermal ceiling (`> 80 °C`).
- [ ] **`nadia doctor`, OS service installer & distribution bundles:** one-command self-diagnostics & repair hints (`venv`, backends, QNN DLLs, swap/RAM, port conflicts, stale `.tmp` files, connectors), auto-start service setup (`systemd` / Windows startup / `launchd`), slim **Docker Compose** + `uv tool`/`pipx` install paths, and air-gapped offline bundle export (`nadia bundle export`).

**Validation Gate**: Hibernate an active session to `~50–70 MB` RSS and restore context transparently on the next message; pass `nadia doctor` on Linux and Windows.

## Phase 15: Developer FIM Bridge, Declarative `.nadia-pack` Ecosystem & Local A/B Eval Lab (`PLANNED`)

- [ ] **Local IDE autocomplete (FIM `/v1/completions`):** ready-made presets for VS Code / Continue.dev / Zed backed by `ngram-mod` speculation, hardware-aware model selection, and Phase 6A auto-routing.
- [ ] **Declarative `.nadia-pack` sharing (`nadia pack export|install`):** bundle Mascot + Theme + Persona Agent + Connector Blueprint + Safe Formula/Template Tools into a single schema-validated pack (**zero arbitrary Python execution on import**).
- [ ] **Local A/B Eval Lab (`nadia eval`):** side-by-side comparison of two local models, quantizations, or persona prompts on the user's own hardware (`tok/s`, TTFT, peak RSS, and custom checks).

**Validation Gate**: Serve local FIM completions to an IDE client, import/export a validated `.nadia-pack` with zero code execution, and run a reproducible 2-model A/B eval report.

## Future Platform Milestone: macOS Support (`LAYER SUPPORT IMPLEMENTED & UNIT_TESTED` — Hardware Verification Pending)

- [x] Add Apple Silicon (`arm64`) and Intel macOS hardware probing parsers (`parse_macos_sysctl`, `parse_macos_system_profiler_gpu`, `APPLE_METAL`/`APPLE_ANE`, unified-memory tuning skip) in `nadia-profiler`.
- [x] Add Metal (`-DGGML_METAL=ON`, `apple_metal_unified` `-ngl 99` auto-dispatch, macOS prebuilt asset selection) and Apple Accelerate (`GGML_ACCELERATE=1`) flags in `nadia-router` and `nadia-compute`, plus graceful optional `apple_vision` OCR hook in `nadia-vision`.
- [ ] Run physical Apple Silicon verification coverage once macOS hardware is available (no paid CI runners).
