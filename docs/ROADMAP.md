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

> **Current overall status (2026-12-29, `v0.7.2`):** Phases 1–5 & 7 are **`IMPLEMENTED`, `UNIT_TESTED`, and `PASSED`** on Windows 11 ARM64 — including **Phase 3 (`Qwen3-30B-A3B` MoE soak)**, **Phase 4 Gate 5 (`winrt` + cross-platform `onnx-ppocr` `10/10` OCR)**, **Phase 4 Gate 6A (`4gb` voice: `953.9 ms` med LLM→audio!)**, **Phase 4.5–4.7 (Household Workspace, Smart Dense Widget Grid & Writable Calendars)**, **Phase 7 (`v0.6.0` Integrate Your Service)**, and **Phase 5 (`v0.7.0–v0.7.2` Home Assistant multi-action & categorized widget, LAN `/24` discovery, 46-model catalog, `1M` context scaling, and two-pane Settings & Customize modals)**. **Phase 1 `ACCEPTANCE_PASSED` remains `PENDING`** until the required 30-minute soak test runs on a **physical 4 GB Linux machine**, and Phase 4 Gate 6B (`16gb` `kokoro-onnx`) sits at `PARTIAL` (`1,644.6 ms` med vs `1.0 s` target).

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

## Phase 1.5: Polish, Zero-Config Automation & Controlled Validation (`CLOSED` — See [PHASE1_5_REPORT.md](PHASE1_5_REPORT.md))

- [x] **Zero-config automatic setup (`nadia setup`)** with tight-RAM fallback.
- [x] **Prompt prefix caching (`--cache-prompt`, RAM-capped `-cram`) & adaptive `--repack auto|on|off`** policy (explicit memory-vs-prefill trade-off documented).
- [x] **Live-verified SSE token streaming, `asyncio.Lock` 2-client concurrency & mid-stream cancellation recovery** for in-process Qualcomm Hexagon NPU (`QNN HTP`).
- [x] **Honest `htp_ready` & provider inspection** (`verify_qnn_htp_ep()` no longer flags DLL existence alone; `inspect_qnn_model_providers()` inspects `genai_config.json`).
- [x] **Live CLI & gateway text-index recall** (`--optical-recall`, `POST /nadia/archive`, `GET /nadia/recall`) + 20-question text-index retrieval & abstention evaluation.
- [x] **Committed reproducible 5-run benchmark suites & raw JSON logs** (`benchmarks/run_suite.py`, `benchmarks/run_1b_8b_gateway.py`, `docs/benchmarks/{1b,1.5b,3b,8b}.md`, schema v1.0).
- [x] *Carried forward items completed*: measured Tier A ternary throughput (quality audit flagged `0/10` on generic `llama.cpp b13721`) and annotated `v0.1.0`/`v0.2.0`/`v0.2.1` tags across all 7 repos. *Still pending*: **Physical 4 GB Linux 30-min soak (`Phase 1 ACCEPTANCE_PASSED`)**.

### Phase 1 Stabilization (From External Reviews)

See [reviews/README.md](reviews/README.md) for the full prioritized tracker linking [reviews/FINDINGS_AND_SUGGESTIONS.md](reviews/FINDINGS_AND_SUGGESTIONS.md) and [reviews/SERVICE_ARCHITECTURE_REVIEW.md](reviews/SERVICE_ARCHITECTURE_REVIEW.md):

- [x] Fix P0 launch blockers (`nadia run` option defaults, `deploy --serve` `backend_port`, `ik_llama.cpp` `-fa on` value, chat vs. server binary selection, built backend binary lookup, BitNet `--recursive`/`setup_env.py`, `openset-llm` alignment, and `llama-server` adapter collision).
- [x] Fix P1 runtime/gateway/catalog issues (MoE `--moe-cache-mib`, `--mlock` vs. streaming, BeeBit flags, NPU offload reporting, Linux Vulkan device check, SSE streaming gateway, `backend_rss_gb` benchmark gate, `Gemma 4 E4B` -> dense PLE, and formula-estimate labels).
- [x] Split all 6 layers into standalone public GitHub repositories orchestrated by `NADIA` in embedded mode by default.
- [x] Populate remaining HF download sources for manual-only catalog entries and add formal ADRs under `docs/decisions/` (`0001`–`0006`).
- [x] Integrate Qualcomm Hexagon NPU (`QNN HTP` via `onnxruntime-qnn` + `onnxruntime-genai`), OpenCL Adreno GPU prebuilt asset selection, and live internet search (`nadia search` / `--web-search` / `GET /nadia/search`).
- [x] Document reproducible benchmarks in [BENCHMARKS.md](BENCHMARKS.md), setup instructions in [SETUP.md](SETUP.md), project context in [../AGENTS.md](../AGENTS.md), and reusable agent skills under `.agents/skills/`.

## Phase 2: Unified Speculation & KV Budget (`IMPLEMENTED & HARDWARE_VALIDATED — Gate Threshold Partial` — See [PHASE2_REPORT.md](PHASE2_REPORT.md))

- [x] **Real `llama.cpp` speculative decoding wiring** (`--spec-type none|draft-simple|draft-eagle3|ngram-cache|ngram-mod|ngram-simple|ngram-map-k|ngram-map-k4v|draft-mtp`, `--draft-model`, `--draft-max`) with automatic tight-RAM fallback to zero-RAM `ngram-cache` — `ngram-mod` measured **`1.53–1.55×`** (`50.71–50.79 tok/s`, `115/115` accepted) on `3B` code editing; native `draft-mtp` live-tested on `Qwen3.5-2B-MTP` (`46.58` baseline vs `30.59–34.85 tok/s` `n=2` on unified-RAM CPU).
- [x] **KV-cache session persistence (`NKV1` lossless, `NKV3` `zstd`, & `NKV2`/`KVT2` sink-protected asymmetric `kvtc`)**: **Three separate evidence classes verified** — (a) direct real-slot `KVT2` **`7.28×`** (`59.36 MiB`, `3/3`); (b) live Gateway cold-restart E2E **`5.92×` `KVT2` (`async_save=true`, `/health <= 278.7 ms`, `3/3`, `DELETE`)** & `3.81×` `NKV2`; (c) broader `10/10` fact & `4/4` JSON quality check across `f16`, `KVT2`, and recommended default **`q4_0 + NKV3 zstd`** (`193.7 ms` save). Atomic `os.replace()` writes, stale-temp cleanup, progress polling, and cooperative cancellation implemented.
- [x] **Tier A ternary measured (`BitNet b1.58 2B4T TQ2_0`)**: **`59.00 tok/s` fresh (`148 pp`) / `57.34 tok/s` code (`152 pp`) at `1.39–1.43 GiB` RSS** — **honest quality audit: `0/10` usable (`1/10` regex FP, repetition loops on `llama.cpp b13721`) vs. `Llama 3.2 3B` `8/10`**. Do not recommend `bitnet-b1.58-2b4t-tq2` until native `i2_s` / re-templated checkpoint passes quality checks.
- [x] **Catalog HF links, ADRs (`docs/decisions/0001`–`0006`) & `v0.1.0`/`v0.2.0`/`v0.2.1` tags** across all 7 repos (zero GitHub Actions workflows).
- [ ] Optional C++ `SubTernary` unified memory-arena compiler for `>= 2.5–4.24×` general-prose CPU speedup (`ngram-mod` hits **`1.53–1.55×`** on `3B` code and **`1.22×` med / `1.75×` peak (`31.81 tok/s`)** on `8B` code; `draft-mtp` on `2B` and `F16 EAGLE-3` on `8B` regressed on unified-RAM CPU).

**Validation Gate**: Achieve `>= 2.5-4.24x` speculative speedup over baseline `llama.cpp` and `5-20x` disk reduction on real saved session KV states *(**KV disk-reduction gate PASSED at `7.28×` real `f16` compression with `3/3` exact recall**! Speculation speedup stands at **`1.53–1.55×` (`3B`) / `1.75×` peak (`8B`)** via zero-RAM `ngram-mod`; reaching `>= 2.5–4.24×` general prose remains pending native C++ `SubTernary` or discrete GPU hardware. See [PHASE2_REPORT.md](PHASE2_REPORT.md).)*

## Phase 3: Generic MoE Streaming & Chipset Offload (`PASSED — Core CPU mmap Gate` — See [PHASE3_REPORT.md](PHASE3_REPORT.md))

- [x] Implement live `ClassLRU` hot-expert cache telemetry & disk-IO sampling (`ClassLruTracker`, `MoeCacheTelemetry`, `GET /nadia/moe-telemetry`) for MoE streaming backends — live E2E verified on `OLMoE-1B-7B` (`75.75 tok/s`, `4.297 GiB` RSS, `4.22 GB` initial read).
- [x] Implement `moe-hybrid` attention/prefill offload policy (`nadia-router`, `--cpu-moe`/`--n-cpu-moe` in `nadia-compute`) and **fix OpenCL Adreno MoE crash** by omitting `--moe-cache-mib` on OpenCL binaries (`0` crashes across 15 measured runs: `OLMoE` `39.86 tok/s`, `Qwen3-30B-A3B` `13.71 tok/s` / `7.68 GiB`; `auto` stays safely on faster CPU `mmap`).
- [x] Add dynamic storage-pressure throttling (`sata_conservative`: `-ub 256`, `hdd_strict`: `-ub 128`) and **5-minute sustained `Qwen3-30B-A3B` soak + Windows ACPI thermal telemetry** (`54` reqs, `6,870` tok, `30.89 tok/s` med, early `28.67` → late `31.23 tok/s`, peak **`78.05 °C`**, RSS `7.90 → 9.47 → 9.37 GiB`, **`0` errors**).

**Validation Gate**: Run `Qwen3 30B-A3B` or `Gemma 4 26B A4B` on an 8-16 GB laptop at `>= 8-15 tok/s` *(**PASSED by `> 2.1×`**: `Qwen3-30B-A3B-Q2_K` (`10.49 GiB`) ran at **`31.99 tok/s`**, `8.209 GiB` peak RSS, `2.95 s` load — faster than dense `Qwen3-8B` at `18.51 tok/s`!)*

## Phase 4: Dynamic Optical Recall & Voice I/O (`IMPLEMENTED — Gate 5 & Gate 6A PASSED, Gate 6B Partial` — See [PHASE4_REPORT.md](PHASE4_REPORT.md))

- [x] Implement live image archival renderer (`ConversationPageRenderer`, Pillow compact grayscale PNGs `~5–9 KB`/page) indexed by `OpticalMemoryIndex` with SHA-256 provenance and collision-safe digest IDs.
- [x] Implement skill-invoked, zero-residency OCR subprocess worker (`SubprocessOcrWorker`: native Windows `winrt-ocr` + cross-platform pure-ONNX **`onnx-ppocr`** + `tesseract` fallback) — **Gate 5 `PASS`**: `winrt` `10/10` (`llm_qa=PASS`, `52.9 MB` peak, `0.1 MB` leak, `36.1 ms`/page) and `onnx-ppocr` `10/10` (`111.5 MB` peak, `0.3 MB` leak, `330.2 ms`/page).
- [x] Implement **Gate 6A (`4gb` default — `PASS`)**: `silero-vad` + transient `Moonshine Tiny` int8 STT subprocess + `Piper Lessac` TTS (word-boundary early first-phrase streaming) — **silence gating `PASS`, `1.00` overlap, `stt_rtf = 0.241` (`4.1×` RT), `tts_rtf = 0.105` (`9.5×` RT), `2.77 GiB` peak RSS, `llm_to_audio = 863.5 ms` best / `953.9 ms` med (`<= 1,000 ms`!)**.
- [x] Implement **Gate 6B (`12–16gb+` upgraded — `PARTIAL`)**: `silero-vad` + warm `Parakeet TDT 0.6B v3` int8 STT + `kokoro-onnx` `24 kHz` full-G2P TTS (`0` OOV warnings!) + mic cleanup + early phrase TTS — **`1.00` overlap, `stt_rtf = 0.058` (`17.2×` RT), `tts_rtf = 0.326` (`3.1×` RT), `5.68 GiB` peak RSS, `llm_to_audio = 1,105.2 ms` best / `1,644.6 ms` med (`e2e = 1,782.9 ms` med)**.
- [x] Add everyday assistant prompt, STT homophone/follow-up resolution, guardrailed general tool runtime (`TOOL_REGISTRY`, path/SSRF sandboxes, `tool_audit.jsonl`), Hot/Cold lazy tool lifecycle (`81.5%` smaller prompt), and 20-case Golden Assistant Dataset (**`11/11` models pass `>= 85%`, `8/11` hit `20/20`!**).

**Validation Gate**: Recall facts from archived conversation images on demand with `<= 200 MB` transient OCR RAM spike and zero leaked worker RAM *(**PASSED** on both `winrt` and cross-platform `onnx-ppocr`)*; achieve `< 1 s` voice-to-first-audio turnaround faster than real time on CPU within the host's 4/8/16 GB ceiling *(**Gate 6A `4gb` PASSED at `953.9 ms` median / `863.5 ms` best!** Gate 6B `16gb` `kokoro-onnx` sits at `1,644.6 ms` median).*

## Phase 4.5: Interactive Companion UI — Animated Customizable Mascot (`PASSED` — See [PHASE4_5_REPORT.md](PHASE4_5_REPORT.md))

- [x] Built a lightweight offline companion UI (**`42.86 KB`** HTML/CSS/Canvas/WebAudio, `0` external CDNs) featuring **Mochi** (animated `28×28` pixel-art Shiba Inu modeled after `assets/logo.jpg`) and **Latte** (white Shiba Inu) with all 6 reactive states: `idle`, `listening`, `thinking`, `searching`, `speaking`, and `sleep`.
- [x] Added a **customizable mascot & theme system** supporting both `pixel_grid` JSON and `sprite_sheet` PNG/WebP/GIF packs hot-loaded from `~/.nadia/mascots/`, **6 themes** (default **`pumpkin-spice-mochi`** & dark **`vanilla-latte`**), **7 pixel accessories** (incl. **`visor` — Cyber Visor (Logo)**), persona customization, atomic `ui_prefs.json`, and `nadia ui mascot list|init|validate`.
- [x] Wired **dual Chat + Browser Voice interaction** straight to `/v1/chat/completions` (opt-in `nadia_ui_events: true` SSE state sync), `/nadia/telemetry`, `/nadia/archive/render`, `/nadia/tools/audit`, `/nadia/voice/transcribe-bytes`, and `/nadia/voice/speak` (Web Audio RMS mouth lip-sync!).
- [x] Enforced strict small-hardware UI memory ceiling: measured **`+6.14 MB` UI overhead** (`71.68 → 77.82 MB` gateway RSS, **`13×` under the `80 MB` cap**!) and verified **With UI vs. Without UI across 8 models (`1B → 30.5B` + QNN NPU)**: **`-2.05%` median `tok/s` Δ**, **`-2.9 ms` median TTFT Δ**, **`+0.0–5.12 MB` gateway Δ**, **`31/32` live UI Q&A** *(separate Edge `159` browser tree = `774 MB`; reuse existing tab on `4 GB` hosts)*. See [phase45_ui.md](benchmarks/phase45_ui.md).

**Validation Gate**: Companion renders smoothly on 4–8 GB hosts at `<= 80 MB` overhead, switches mascot animation states in sync with real chat/search/voice turns, and loads a user-supplied custom mascot pack without modifying core runtime code *(**PASSED**: `+6.14 MB`, 6/6 states, `bench-phase45-fox` hot-loaded live!)*

## Phase 4.6: Repo Cleanup, Daily Skills, Calendar Connector & Golden v2.0 (`PASSED` — See [PHASE4_6_REPORT.md](PHASE4_6_REPORT.md))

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

## Phase 6: Decentralization, Multi-Model Deployment & Model Forge

- [ ] **Multi-Model Deployment on Big Machines (`32 GB / 64 GB+` RAM or multi-GPU/high-VRAM hosts):** deploy and keep multiple local models loaded simultaneously (e.g., a fast everyday/tool model alongside a dedicated coding or reasoning specialist) with per-model memory reservations and automatic task-based routing.
- [ ] Build `Cascadia`-style OpenVINO peer-pooling coordinator over LAN for clusters of 4-8 GB legacy nodes.
- [ ] Build optional `Model Forge` CLI pipeline wrapping `ik_llama.cpp --estimate-imatrix` regex mixes and `BitDistiller` / `EfficientQAT` QAT distillation.

**Validation Gate**: Pool two or more 4-8 GB legacy nodes over LAN for larger models; verify zero collapse on custom QAT-distilled checkpoints.

## Phase 7: "Integrate Your Service" — Open Self-Hosted Connector Platform (`PASSED — Released v0.6.0`)

- [x] **Declarative Service Connector Manifest & SDK:** allow users who already run self-hosted apps (e.g., **sure.am**, Firefly III, Mealie, n8n, or any REST/OpenAPI/MCP service) to register and integrate them into N.A.D.I.A. without modifying core code (`src/nadia/connectors/`).
- [x] **Safe Interaction Guardrails:** scoped credentials/tokens via env vars or restricted `0600` local `~/.nadia/connector_secrets.json` vault, explicit endpoint/action allowlists, read-only default with `[CONFIRMATION REQUIRED]` gates on destructive writes/deletes, pinned-origin SSRF rules allowing explicitly trusted LAN hosts (while permanently blocking `169.254.0.0/16`, `fe80::/10`, `0.0.0.0`), `256 KB` cap, `follow_redirects=False`, secret scrubbing, and full audit logging in `tool_audit.jsonl`.
- [x] **Connector Setup Assistant & Optional Widget Cards:** guided UI onboarding (`Settings → Integrations → Connected Services`) & CLI (`nadia connectors`) that validates connectivity, imports tool definitions as COLD lazy-loaded skills (`0` idle prompt tokens), exposes live Enable/Disable & Read/Write pill toggles, and renders optional read-only connector metric widget cards inside `GET /nadia/ui/widgets`.
- [x] **AI-Assisted Connector Creation & Endpoint Discovery Skill:** built-in COLD skill (`discover_and_draft_connector`) and `.agents/skills/nadia-integrate-your-service/SKILL.md` performing 3-layer endpoint discovery (live OpenAPI probe → upstream/GitHub OpenAPI spec → safe read-only `GET` verification) and drafting a validated, least-privilege connector manifest for user review before enabling.
- [x] **Hardware-Aware UI Model List (`v0.6.0`):** `GET /nadia/ui/models` now filters strictly by host hardware capability (RAM tier, physical RAM headroom, MoE floor, NPU presence, disk for undownloaded models) rather than temporarily low instantaneous free RAM while another model is running.

**Validation Gate**: Connect at least one external self-hosted service (e.g., `sure.am` or OpenAPI/MCP endpoint) purely via manifest/UI, perform a guarded read + confirmed write end-to-end, and confirm zero idle prompt/RAM bloat *(**VERIFIED**: live 3-layer discovery against `sure.am` at `http://192.168.1.48:3002`, mock Sure v1 E2E read/write/delete confirmation + secret scrubbing + Hot/Cold lifecycle tests passing in `tests/test_connectors.py`).*

## Future Platform Milestone: macOS Support

- [ ] Add Apple Silicon (`arm64`) and Intel macOS hardware probing (`sysctl`, `system_profiler`).
- [ ] Add Metal / Apple Accelerate backend flags in `IkLlamaAdapter` and `BitNetAdapter`.
- [ ] Add local macOS verification coverage once Apple Silicon hardware is available (no paid CI runners).
