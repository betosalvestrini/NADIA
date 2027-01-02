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

> **Current overall status (2026-12-31, `v1.9.1`):** Phases **1–5, 7, Pre-Phase 8, and 8–24** are implemented & verified (**Phase 2 closed** on shipped `ngram-mod` & `KV` `7.28×` results; optional C++ `SubTernary` moved to **Future R&D / Backlog**), including **`v1.9.1`** Linux x86_64 (`Ryzen 5 8600G`, `11/14` GGUFs + `--serve-only` parity proof), LLM-first `web_search`, dynamic COLD tool index, offline `05_connections_reference.md` + `a2ui/v1` guided connection cards, Settings → Models downloads, live CPU/RAM telemetry during inference, and **[HONEST_EVALUATION_REPORT.md](HONEST_EVALUATION_REPORT.md)**. Phase 6A/6B/6C + macOS layers remain `IMPLEMENTED & UNIT_TESTED`. Only **physical-hardware acceptance runs** and **native binary packaging** remain pending (`4 GB` Linux 30-min soak, `>= 32 GB` pool, LAN peering, Apple Silicon, live mic/Docker daemon soak, and Inno Setup / Tauri / Capacitor binary builds).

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

## Phase 2: Unified Speculation & KV Budget (`PASSED — Shipped Speculation & KV Gate` — See [PHASE2_REPORT.md](archive/phases/PHASE2_REPORT.md))

- [x] **Real `llama.cpp` speculative decoding wiring** (`--spec-type none|draft-simple|draft-eagle3|ngram-cache|ngram-mod|ngram-simple|ngram-map-k|ngram-map-k4v|draft-mtp`, `--draft-model`, `--draft-max`) with automatic tight-RAM fallback to zero-RAM `ngram-cache` — `ngram-mod` measured **`1.53–1.55×`** (`50.71–50.79 tok/s`, `115/115` accepted) on `3B` code editing; native `draft-mtp` live-tested on `Qwen3.5-2B-MTP` (`46.58` baseline vs `30.59–34.85 tok/s` `n=2` on unified-RAM CPU).
- [x] **KV-cache session persistence (`NKV1` lossless, `NKV3` `zstd`, & `NKV2`/`KVT2` sink-protected asymmetric `kvtc`)**: **Three separate evidence classes verified** — (a) direct real-slot `KVT2` **`7.28×`** (`59.36 MiB`, `3/3`); (b) live Gateway cold-restart E2E **`5.92×` `KVT2` (`async_save=true`, `/health <= 278.7 ms`, `3/3`, `DELETE`)** & `3.81×` `NKV2`; (c) broader `10/10` fact & `4/4` JSON quality check across `f16`, `KVT2`, and recommended default **`q4_0 + NKV3 zstd`** (`193.7 ms` save). Atomic `os.replace()` writes, stale-temp cleanup, progress polling, and cooperative cancellation implemented.
- [x] **Tier A ternary measured (`BitNet b1.58 2B4T TQ2_0`)**: **`59.00 tok/s` fresh (`148 pp`) / `57.34 tok/s` code (`152 pp`) at `1.39–1.43 GiB` RSS** — **honest quality audit: `0/10` usable (`1/10` regex FP, repetition loops on `llama.cpp b13721`) vs. `Llama 3.2 3B` `8/10`**. Do not recommend `bitnet-b1.58-2b4t-tq2` until native `i2_s` / re-templated checkpoint passes quality checks.
- [x] **Catalog HF links, ADRs (`docs/decisions/0001`–`0006`) & `v0.1.0`/`v0.2.0`/`v0.2.1` tags** across all 7 repos (zero GitHub Actions workflows).

**Validation Gate**: **PASSED** on shipped zero-RAM speculation & KV persistence — KV disk-reduction gate passed at **`7.28×` real `f16` compression with `3/3` exact recall**, and `ngram-mod` hits **`1.53–1.55×` (`3B`) / `1.75×` peak (`8B`, `31.81 tok/s`)** on code editing. *(Optional C++ `SubTernary` unified memory-arena compiler for `>= 2.5–4.24×` general-prose CPU speedup moved to **Future R&D / Backlog** below so Phase 2 reflects shipped, measured scope; `draft-mtp` on `2B` and `F16 EAGLE-3` on `8B` regressed on unified-RAM CPU. See [PHASE2_REPORT.md](archive/phases/PHASE2_REPORT.md).)*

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

## Phase 8: Zero-Bloat Local Document RAG & Native Vision Chat (`--mmproj`) (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)

- [x] **Stdlib `sqlite3` FTS5 + BM25 local document index:** `src/nadia/rag/` (TXT/MD/CSV/TSV/DOCX stdlib zip+XML/PDF stdlib FlateDecode+optional `pypdf` + transient OCR images, `15 MiB` cap, citations, **`0.0 MB` permanent embedding RAM**), `nadia docs add|list|search|remove|stats`, `/nadia/ui/docs*`, 3 COLD tools (`search_local_docs`, `list_local_docs`, `index_local_doc`), and `.agents/skills/nadia-local-docs-and-vision/SKILL.md`.
- [x] **Native local multimodal chat (`--mmproj`) + transient OCR fallback:** `mmproj_path` forwarded in `nadia-compute` (`IkLlamaAdapter`), `supports_vision: true` on 6 catalog VLMs, UI attach/drop/paste/RAG toggle (`#attachChips`, `#btnDocRag`), and automatic `nadia-vision` OCR fallback (`image_url` stripped when `--mmproj` is not loaded). **Live verified (`v1.0.0`)**: RAG chat cited `54892` and PNG OCR fallback read `MOCHI-8421`.

**Validation Gate**: Query a multi-document local PDF/Markdown folder with accurate page citations and zero resident vector-DB RAM (`PASSED` live); analyze an image in chat via `--mmproj` or transient OCR fallback (`OCR fallback PASSED` live; `--mmproj` projector download/run verified by unit tests).

## Phase 9: First-Class MCP (Model Context Protocol) Client & Server (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)

- [x] **N.A.D.I.A. as MCP Client:** `src/nadia/mcp/` stdio + SSRF-guarded HTTP JSON-RPC 2.0 client mounting external MCP tools as **COLD lazy-loaded tools**, `/nadia/ui/mcp*`, and `nadia mcp list|add|remove|test`.
- [x] **N.A.D.I.A. as MCP Server (`nadia mcp serve`):** stdio MCP server exposing 12 safe local tools to external AI IDEs and agents.

**Validation Gate**: CRUD & unit tests passing (`tests/test_phases_9_to_15.py` + live `/nadia/ui/mcp` E2E verified). Connecting an external community MCP server remains opt-in per user environment.

## Phase 10: Always-Available Companion & Independent Persona Agents (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)

- [x] **Independent Persona Agents (`~/.nadia/agents/<id>.json`):** `src/nadia/agents/` (`~1–2 KB` declarative manifests sharing 1 resident LLM, 3 starter agents: `home-concierge`, `dev-research`, `study-coach`), invariant prefix-cached system prompt, isolated optical memory namespace (`agent:<id>`), least-privilege `active_tool_policy_turn` scoping, bounded `@mention` handoffs (`max_hops=1`), and `X-NADIA-Agent` / `X-NADIA-Agent-Handoff` headers.
- [x] **LLM Chat-Driven Agent Creation Skill:** 4 COLD tools (`list_agent_personas`, `create_agent_persona`, `update_agent_persona`, `delete_agent_persona`) + `.agents/skills/nadia-persona-agents/SKILL.md`.
- [x] **Dedicated `Agents` UI Tab & Left-Rail Switcher:** `#viewAgents` (`src/nadia/ui/static/ui_agents_docker.js`) supporting create, use, toggle, clone, and delete.
- [x] **Proactive Local Schedules (`nadia schedule`):** stdlib scheduler (`list|add|remove`) + `/nadia/ui/schedules*`.
- [x] **Installable Mobile LAN PWA:** `/ui/manifest.json` and `/ui/sw.js` offline manifest/service worker. *(Optional OS desktop tray/hotkey & Telegram/Matrix bot bridges remain deferred to keep `4–8 GB` footprints minimal.)*

**Validation Gate**: Live verified (`v1.0.0`): agent CRUD/clone/toggle, schedule CRUD, `nadia_agent` scoped live chat (`X-NADIA-Agent: e2e-bot`), and `@dev-research` handoff (`X-NADIA-Agent-Handoff: 1`) with zero extra resident LLM memory.

## Phase 11: Guided Self-Hosted Docker Service Launcher, Monitor & Safe Network Exposure Assistant (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)

- [x] **Curated Lightweight Docker Service Catalog (`src/nadia/docker_ops/`):** 10 pinned-tag blueprints paired with `nadia-profiler` RAM/disk fit checks.
- [x] **Plain-English Service Explainer & Interactive Setup Coach:** `nadia docker explain` + manual setup steps returned on every draft.
- [x] **Guardrailed Container Setup & Lifecycle (`nadia docker` CLI + 6 COLD LLM tools):** safe loopback (`127.0.0.1`) memory-capped Compose generation under `~/.nadia/stacks/<service>/docker-compose.yml`, `[CONFIRMATION REQUIRED]` approval gates on `up`/`stop`/`action`, and `.agents/skills/nadia-docker-services/SKILL.md`.
- [x] **Safe Network Exposure Advisor:** 4-option guide (loopback, LAN + firewall, Caddy/Traefik HTTPS, Tailscale/WireGuard VPN) via `nadia docker expose` and `/nadia/ui/docker/exposure-guide`.
- [x] **Lightweight Docker Service Monitor (`Services` UI tab):** `#viewDocker` (`ui_agents_docker.js`) backed by `/nadia/ui/docker/{catalog,containers,draft,action,exposure-guide}`.

**Validation Gate**: Live verified (`v1.0.0`): catalog (`10`), loopback Compose draft, 4-option exposure guide, container probe, and `confirmation_required: true` guard (`docker` daemon start/stop itself depends on host Docker installation).

## Phase 12: Hands-Free Wake Word ("Hey Mochi") & Barge-In Voice Mode (`IMPLEMENTED & UNIT_TESTED — v1.0.0`)

- [x] **Optional lightweight wake-word detector & barge-in controller (`nadia-voice/src/nadia_voice/wakeword.py`):** `WakeWordConfig`, `WakeWordDetector`, and `BargeInController` (`tests/test_wakeword_and_barge_in.py` passing) plus `barge_in_enabled`/`wake_word_phrase` UI prefs.

**Validation Gate**: Unit-tested (`11/11` `nadia-voice` tests passing); live microphone wake-word false-positive & acoustic barge-in soak pending hardware mic session.

## Phase 13: Household Multi-User Profiles, Outbound PII Redactor & Encrypted Backup/Restore (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)

- [x] **Household member profiles & role boundaries:** `src/nadia/privacy/profiles.py` (Admin/Member/Kid-safe allowlists), `/nadia/ui/profiles*`, `nadia profiles list|add|use`.
- [x] **Zero-ML outbound PII & secret redactor:** `src/nadia/privacy/redactor.py` wired into `app.py` `web_search` when `pii_redaction=True` and previewed at `/nadia/ui/privacy/redact-preview` (**live verified**: `alice@example.com` & `sk-...` redacted).
- [x] **One-file encrypted backup & restore (`nadia backup export|restore`):** stdlib-only PBKDF2 + CTR-SHA256 + HMAC-SHA256 archive (`src/nadia/privacy/backup.py`).

**Validation Gate**: Unit-tested & live E2E verified (`v1.0.0`: profile CRUD + redaction preview + backup round-trip unit test).

## Phase 14: Edge Appliance Mode — `NKV3` Idle Hibernate, Battery/Thermal Governor & Packaging (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)

- [x] **Idle auto-hibernate & `Free RAM` UI button:** `src/nadia/ops/hibernate.py`, `/nadia/hibernate`, `/nadia/wake`, `/nadia/hibernate/status`, and `#btnHibernate` topbar pill.
- [x] **Battery & thermal governor:** `PowerThermalSnapshot` + `read_power_thermal()` in `nadia-profiler` (`tests/test_power_thermal.py` passing), `src/nadia/ops/governor.py`, and `GET /nadia/governor`.
- [x] **`nadia doctor` & OS service installer:** `src/nadia/ops/doctor.py` (`10` checks, fixed `bm.status_all()`, live verified `status=ok`), `src/nadia/ops/service_installer.py`, and `nadia service generate`.

**Validation Gate**: Live verified `/nadia/doctor` (`status=ok`, `10` checks), `/nadia/governor`, and `/nadia/hibernate/status` in `v1.0.0`.

## Phase 15: Developer FIM Bridge, Declarative `.nadia-pack` Ecosystem & Local A/B Eval Lab (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)

- [x] **Local IDE autocomplete (FIM `/v1/completions`):** live OpenAI completions endpoint in `app.py` + `nadia ide-config` presets.
- [x] **Declarative `.nadia-pack` sharing (`nadia pack init|validate|install`):** `src/nadia/packs/bundle.py` schema-validated bundles (**zero arbitrary Python execution on import**).
- [x] **Local A/B Eval Lab (`nadia eval`):** `src/nadia/bench/eval_lab.py` reproducible side-by-side comparison harness.

**Validation Gate**: Live verified `POST /v1/completions` (`v1.0.0`) and `.nadia-pack` validation/round-trip unit tests (`tests/test_phases_9_to_15.py`).

## Phases 16–20: Adaptive Personalization, Serve-Only Offload, Modern UX, Native Apps & One-Click Installers (`APPROVED — See [PHASES_16_TO_20_PLAN.md](PHASES_16_TO_20_PLAN.md)`)

- **Phase 16 (`v1.2.0` — `IMPLEMENTED & E2E_VERIFIED`):** Two-tier adaptive user memory (`UserCoreCard` + `SQLite FTS5` episodic/procedure store + deterministic `< 1 ms` correction aliases, **`ask` default** / `auto` / `off`), strictly opt-in local feedback / adaptive tool promotion / idle consolidation (**zero hidden telemetry**), **declarative `a2ui/v1` interactive surface engine** (zero raw HTML/script execution, rendered in chat & floating window via `POST /nadia/ui/a2ui/action`), Hot/Cold online knowledge cache (`web_knowledge.sqlite3` with TTLs & offline fallback), and built-in offline N.A.D.I.A. Handbook (`ask_nadia_handbook`). Live verified `13/13` E2E on `gemma-4-e2b`.
- **Phase 17 (`v1.2.0` — `IMPLEMENTED & E2E_VERIFIED`):** True `--serve-only` appliance mode (skips `/ui` routes & widget polling), `X-NADIA-Client-Caps` sidecar offload, 5-second QR pairing (`/nadia/pair/qr`, `nadia pair`), `/nadia/node/info`, and optional `_nadia._tcp.local.` mDNS LAN beacon. Live verified `9/9` E2E on `gemma-4-e2b`.
- **Phase 18 (`v1.3.0` — `IMPLEMENTED & E2E_VERIFIED`):** Modern Cozy UI overhaul (`Simple`/`Pro` toggle, duplicate-Mochi hero hiding, time-aware greeting + 3 starter cards, `Mochi's Memory` bento card, explicit Transparency checkboxes, frosted `Ctrl+K`/`Alt+Space` Floating Mochi Concierge with `Setup` & `QR` buttons, safe `<img>`-backed Phone Pairing QR modal, and `a2ui/v1` Setup Concierge card with `setup.show_qr`). Live verified `9/9` E2E on `gemma-4-e2b` + 14-model `v1.3.0` sweep.
- **Phase 19 (`v1.4.0` — `IMPLEMENTED & SOFTWARE_VERIFIED`, native packaging pending toolchain):** Gateway `CORSMiddleware` (Tauri/Capacitor origins), `GET /nadia/client/bootstrap`, shared DOM-safe `ui_client_bridge.js` (`Host Connection` Local/Remote `--serve-only` switcher & `X-NADIA-Client-Caps`), fixed-preset responsive grid widgets (`1×1`/`2×1`/`2×2`, small-screen default dock hiding, mobile `<= 640px` layout polish), **Tauri v2** Desktop workspace (`apps/desktop/`, tray + global `Ctrl+Space` `quick-mochi`), **Capacitor** Android-first Mobile workspace (`apps/mobile/`, iOS-ready, bottom nav, QR pairing, device STT/TTS offload, Android Home Screen widget), and `nadia apps status|sync|validate`. *(Native `.exe`/`.AppImage`/`.apk` binary builds require Rust/Node/Android SDK on build host.)*
- **Phase 20 (`v1.5.0` — `IMPLEMENTED & SOFTWARE_VERIFIED`, native packaging pending toolchain):** Zero-CLI **Visual First-Run Setup Wizard** (`#onboardingModal`, `?welcome=1`, `GET /nadia/ui/onboarding/plan`, `POST /nadia/ui/onboarding/complete` — Everyday Companion / Rescue Old Laptop `--serve-only` / Connect to Another N.A.D.I.A. + explicit privacy toggles), direct confirmation-gated Docker **`Run App` / `Deploy (Up)` / `Down`** (`auto_draft=True`), Windows (`install-windows.ps1`, `nadia_setup.iss`) & Linux (`install-appliance.sh`, `build-appimage.sh`, `build-deb.sh`) installers, and `nadia installer status|validate|rescue-plan` (`8/8` checks passing). *(Binary compilation requires Inno Setup / `appimagetool` / `dpkg-deb`.)*
- **Phase 21 (`IMPLEMENTED & VERIFIED`):** Comprehensive step-by-step **Manual & Real-World QA Guide** ([`docs/QA_GUIDE.md`](QA_GUIDE.md)) covering all 8 deployment modes and every feature with reproducible pass/fail checklists and automated route/CLI/link verification (`tests/test_phase21_qa_guide.py`).
- **Phase 22 (`v1.6.0` — `PASSED — Released v1.6.0`):** **Research & Tooling for Frontier-App Everyday UX on Small Models** (`src/nadia/frontier/`, `src/nadia/eval/golden_v3.py`, `nadia frontier status|golden-v3|cross-check`) — focused on giving `1B–4B` local models the scaffolding/tools for a ChatGPT/Claude/Gemini-like *day-to-day experience* (not matching frontier cloud IQ/knowledge): unconditional hard-ceiling hierarchical context guard with KV-cache-preserving `system` prefix, progressive working-turn shrinking (`6 -> 4 -> 2 -> 1`), word-boundary `220`-char anchor fact extraction, BM25 single-turn oversized doc compression (`X-NADIA-Context-Guard` header), GBNF grammars (`tool_call`/`json`/`a2ui`), opt-in 2-pass reflection (`verify_pass` / `X-NADIA-Verify: 1`), deterministic multi-source citation cross-checker (`cross_check_claim` COLD tool), **`36/36` Golden v3**, live `--ctx 4096` overflow proof (`gemma-4-e2b`: `6,340`-tok multi-turn & `6,369`-tok doc both raw HTTP `400` → N.A.D.I.A. HTTP `200`, `3/3` + `ORION-9942` recall), and 14-model `v1.6.0` sweep (`14/14` OK, `64/70` QA). See [v160_all_models.md](benchmarks/v160_all_models.md).
- **Phase 23 (`v1.7.0` — `PASSED — Released v1.7.0`):** **17 On-Demand Pre-Built Persona Agents & Matching `28×28` Pixel-Art Mascots (`0 MB` idle, opt-in only)** (`src/nadia/agents/catalog.py`, `src/nadia/ui/packs/specialists/*.json`, `assets/specialist_mascots_showcase.png`) across **23.1** Shiba Core (*Dev*, *Support*), **23.2** Infra (*Docker Whale*, *Podman Mole*, *Kubernetes Octopus*, *Networking Pigeon*), **23.3** Research & Press (*Research Fox*, *Journalist Raven* wired to `cross_check_claim`), **23.4** Owl Teachers (*Coding*, *Tech*, *TA* w/ `ask_user_question`), and **23.5** Household & Life (*Chef Red Panda* + `@cook-researcher` *Mouse*, *Budget Hedgehog*, *Smart Home Firefly*, *Security Tortoise*, *Writing Crane*). Lazy loading keeps default startup strictly at 10 core mascots and zero seeded specialists. Verified live in built-in webview browser (`assets/ui_agents.png`) + `14/14` `v1.7.0` sweep (`66/70` QA). See [v170_all_models.md](benchmarks/v170_all_models.md).
- **Phase 24 (`v1.8.0` — `PASSED — Released v1.8.0`):** **Independent Honest Evaluation & Optimization Evidence Audit** ([`docs/HONEST_EVALUATION_REPORT.md`](HONEST_EVALUATION_REPORT.md), [`benchmarks/run_honest_ablation_audit.py`](../benchmarks/run_honest_ablation_audit.py), [`snapdragon_x_plus_v180_honest_audit.json`](benchmarks/results/snapdragon_x_plus_v180_honest_audit.json)) — controlled live A1–A7 ablations evaluated against each feature's actual design goals: proves `-np 1`, `-80.4%` KV prefix cache TTFT, `-95.6%`/`-100%` tool gating, `0 MB` idle Optical Memory (`0.137 ms` lookup), and `3/3` constraint recall at `6,340` tok (`0.0031 ms` no-op), while transparently reporting `--no-repack`'s `-31–33%` prefill trade-off, `-t 6`'s slight MoE dip, real FastAPI RSS (`81.92 / 86.02 MB`), Optical PNG's `53.6×` disk trade-off vs. UTF-8 text, adversarial casual-fact miss (`cobalt blue bicycle`), and expected un-tooled small-model reasoning limits (`2/4`–`3/4`).

## Phase 25: Linux Edge Kernel & Runtime Optimizations (`PASSED — Released v1.9.2`)

- [x] **Split decode vs. batch threads (`-t` / `-tb`) on SMT hosts:** `IkLlamaAdapter` keeps `-t 6` for decode (avoiding SMT contention on Zen 4/similar) while adding `-tb min(logical_cores, 12)` for parallel prompt evaluation (`+5.2%` uncached long-prompt prefill on Ryzen 5 8600G `gemma-4-e2b`).
- [x] **Lazy Per-Layer Embedding (PLE) loading (`--lazy-mode on`):** `planner.py` enables `lazy_ple_tensors` on non-HDD hosts for PLE models (`gemma-4-e2b`, `gemma-4-e4b`), gated via cached `--help` capability probing (`_BINARY_HELP_CACHE`) in `nadia-compute v0.5.6`. Full sweeps cut `gemma-4-e2b` RSS **`4.280 → 2.795 GiB` (`-34.7%`)** / `23.14 tok/s` (`+0.5%` vs raw) on Linux and **`3.464 → 1.974 GiB` (`-43.0%`)** on Snapdragon X Plus; `gemma-4-e4b` RSS **`6.801 → 3.095 GiB` (`-54.5%`)** / **`11.89 tok/s` (`+3.0%` vs raw)** on Linux and **`5.299 → 3.159 GiB` (`-40.4%`)** on Snapdragon X Plus.
- [x] **`RLIMIT_MEMLOCK` runtime guard:** `nadia-profiler v0.5.3` checks `RLIMIT_MEMLOCK` on POSIX before advertising `allow_mlock=True` (`allow_mlock=False` live on Fedora 45 default `8 MB` limit, zero failed `mlock` startup warnings).
- [x] **Linux CPU governor & `zram` pressure audits:** `nadia tune --check` flags `powersave` governor and heavy `zram0` swap usage (`>= 2.00 GiB` uncompressed data; live detected `4.11 GiB data / 1.32 GiB compressed`) with actionable fixes.

**Validation Gate**: Unit tests pass (`tests/test_phase25_linux_optimizations.py`, `nadia-profiler v0.5.3` `13/13`, `nadia-compute v0.5.6` `21/21`); live proofs & full sweeps recorded in [`linux_ryzen5_8600g_phase25_proof.json`](benchmarks/results/linux_ryzen5_8600g_phase25_proof.json), [`linux_ryzen5_8600g_v192_exact_all_modes.json`](benchmarks/results/linux_ryzen5_8600g_v192_exact_all_modes.json) (`11/11` OK), and [`snapdragon_x_plus_v192_all_models.json`](benchmarks/results/snapdragon_x_plus_v192_all_models.json) (`14/14` OK, `63/70` QA).

## Phase 26: Autonomous Persona Agents, Background Tasks, Scheduling & Artifacts (`IMPLEMENTED & UNIT_TESTED`)

- [x] **Structured Mascot Persona Names & Collapsible Agents UI:** Added `persona_name` across all 17 pre-built specialists (*Byte*, *Mint*, *Docky*, *Pip*, *Kubo*, *Ping*, *Scout*, *Quill*, *Professor Barnaby*, *Nova*, *Pebble*, *Miso*, *Brie*, *Penny*, *Lumen*, *Aegis*, *Sora*), aligned `whale-docker.json` to *Docky (Blue Whale)*, and refactored `#viewAgents` into clean collapsible `<details>` cards (Active Assistants, Background Tasks & Monitor, Scheduled Routines, grouped Pre-Built Specialist Catalog, collapsed Custom Assistant builder).
- [x] **Chat Persona Selector & Always-Fresh 0-Context Launch:** Added `#btnQuickPersona` / `#quickPersonaMenu` beside the model selector in the chat composer, auto-persisted `agent_id` on saved conversations, and always starts a fresh 0-context conversation when switching personas from either the Agents tab or the chat selector.
- [x] **Strict Agent Tool Scoping & Durable Artifact/Report Tools:** Enforced `ToolPolicy.allowed_tools` inside `execute_guarded_tool()` and skipped global deterministic shortcuts in `route_assistant_tool()` when an agent allowlist is active. Added sandboxed `src/nadia/tools/artifact_tools.py` (`save_research_report`, `save_agent_artifact`, `list_agent_artifacts`, `read_agent_artifact`) under `~/.nadia/agent_artifacts/`.
- [x] **Serial Background Task Engine, Live Scheduler & Main-Persona Handoff:** Added `src/nadia/agents/tasks.py` (`AgentTaskStore` + `AgentTaskManager`, `max_concurrent=1` for `-np 1` safety, stale-run recovery, cancellation, and guaranteed research report fallback for *Scout*), live `30s` scheduler loop in FastAPI lifespan (`tick_due_schedules`, `run_schedule_now`, `toggle_agent_schedule`), `delegate_agent_task` + task/schedule/artifact COLD tools, gateway routes (`/nadia/ui/agents/tasks*`, `/nadia/ui/agents/artifacts*`, `/nadia/ui/schedules/{agent_id}/{schedule_id}/{run,toggle}`), and CLI commands (`nadia agents tasks|dispatch|artifacts`, `nadia schedule run`).
- [x] **Comprehensive 20-Agent Verification Suite:** `tests/test_phase26_agents_runtime_and_artifacts.py` tests all 3 starters + 17 specialists end-to-end plus `scripts/verify_agents_live.py` for live-model smoke testing.

**Validation Gate**: `ruff check src tests scripts`, `pytest -v`, `nadia apps validate`, `nadia installer validate`, and compiled `NadiaSetup-1.9.3.exe` (Inno Setup 6.7.3).

## Phase 27: Guided 5-Step Setup Wizard, Context & Anti-Hallucination Shootout & Separate Server/Client Packages (`IMPLEMENTED & VERIFIED`)

- [x] **Workload Headroom & Service-Suggested Agents:** Setup wizard asks *Local LLM Only* vs. *LLM + Other Services/Containers* (reserving `1 / 2 / 4 GB` RAM headroom), dynamically shrinks the safe model budget, and suggests opt-in pre-built specialists (*Docky*, *Aegis*, *Ping*, *Lumen*, *Byte*, *Scout*).
- [x] **Automated Context Window & Anti-Hallucination Quality Shootout:** New `src/nadia/bench/setup_eval.py` sweeps candidate contexts and runs an 8-case suite including 3 explicit hallucination/groundedness probes (*2029 Nobel abstention*, *fictional XylophonePhone Z99 refusal*, *Project Lantern port 7412 groundedness*) plus degenerate-loop detection, ranking the winning model as `★ Recommended`.
- [x] **5 Run Modes & Live Personalization:** Interactive visual (`#onboardingModal` in `ui_onboarding.js`, zero `.innerHTML`, zero checkboxes) & CLI (`nadia setup --interactive`) wizards support **Full UI (Simple)**, **Full UI (Pro)**, **Lite UI**, **Serve (`--serve-only`)**, and **Headless (CLI/API)** plus live mascot, theme, and `★ Recommended` model pickers.
- [x] **Separate Server & Client Packages:** Built dedicated `NadiaServer` / `NadiaClient` packages for Windows (`.exe`), Linux (`.deb`, `.rpm`, `.AppImage`), and reproducible macOS `.pkg` build scripts under `installers/macos/`, alongside Android `.apk`.

**Validation Gate**: `nadia apps validate` (`15/15`), `nadia installer validate` (`20/20`), `ruff check`, `pytest` Phase 20/27 suite (`12/12`), live Snapdragon X Plus shootout, and built-in browser setup screenshots.

## Phase 28: Multi-Vendor Accelerator Expansion (`PLANNED`)

- [ ] **AMD XDNA 2 (`1022:17f0`) NPU validation:** Validate `FastFlowLmAdapter` (`flm`) end-to-end when XDNA 2 hardware is available (while keeping honest CPU fallback on XDNA 1 `1022:1502`).
- [ ] **Intel SYCL / OpenVINO prebuilt & dispatch verification:** End-to-end verification of `llama.cpp` SYCL and OpenVINO assets on Intel Core Ultra / Arc hosts.
- [ ] **Prefill-length-aware routing:** Measure break-even prompt lengths where Vulkan/OpenCL iGPU prefill beats AVX-512/NEON CPU on shared-RAM APUs before flipping `auto` dispatch.

**Validation Gate**: Each newly enabled accelerator path includes reproducible apples-to-apples CPU vs. accelerator measured `timings` JSON and unit-tested fallback guards.

## Phase 29: Zero-RAM Speculation & Extreme Tight-RAM (`PLANNED`)

- [ ] **4 GB Linux appliance soak:** Reproducible low-RAM (`cgroup` / VM capped at `4 GiB`) end-to-end gateway + UI Lite + auto-hibernate soak with zero OOM kills.
- [ ] **`ngram-mod` Linux AVX-512 validation:** Benchmark zero-RAM speculative decoding (`ngram-mod` / `ngram-cache`) on structured coding/JSON workloads on Linux x86_64 AVX-512.
- [ ] **Storage-class-aware context & lazy-tensor tuning:** Validate HDD vs. SATA SSD vs. NVMe defaults for `--lazy-mode` and `--no-repack` startup/prefill trade-offs.

**Validation Gate**: Published Linux `4 GB` soak log and measured speculation delta table using exact `llama-server` `timings` fields.

## Future Platform Milestone: macOS Support (`LAYER SUPPORT IMPLEMENTED & UNIT_TESTED` — Hardware Verification Pending)

- [x] Add Apple Silicon (`arm64`) and Intel macOS hardware probing parsers (`parse_macos_sysctl`, `parse_macos_system_profiler_gpu`, `APPLE_METAL`/`APPLE_ANE`, unified-memory tuning skip) in `nadia-profiler`.
- [x] Add Metal (`-DGGML_METAL=ON`, `apple_metal_unified` `-ngl 99` auto-dispatch, macOS prebuilt asset selection) and Apple Accelerate (`GGML_ACCELERATE=1`) flags in `nadia-router` and `nadia-compute`, plus graceful optional `apple_vision` OCR hook in `nadia-vision`.
- [ ] Run physical Apple Silicon verification coverage once macOS hardware is available (no paid CI runners).

## Future R&D / Backlog

- [ ] Optional C++ `SubTernary` unified memory-arena compiler for `>= 2.5–4.24×` general-prose CPU speculative speedup (moved from Phase 2 so Phase 2 reflects shipped, measured `ngram-mod` & `KV` results).
