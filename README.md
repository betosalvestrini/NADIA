<p align="center">
  <img src="assets/logo.jpg" alt="N.A.D.I.A. Pixel-Art Shiba Inu Logo" width="180" />
</p>

# N.A.D.I.A.

**Nano Assistant for Decentralized Intelligence and Autonomy**

N.A.D.I.A. is a hardware-aware local AI inference orchestrator and CLI engineered to turn discarded, legacy, and edge hardware with **4 GB to 16 GB of system RAM** into self-sufficient, privacy-preserving, voice-capable intelligence nodes with expansive cross-conversation memory. It translates the [N.A.D.I.A. Hypothesis](docs/NADIA_HYPOTHESIS.md) and [Engineering Implementation Specification](docs/IMPLEMENTATION_SPEC.md) into a single Python orchestrator that profiles host hardware, recommends LLMs **and multimodal OCR/voice sidecars** tailored to actual RAM/bandwidth/storage limits, composes proven native C++/Rust inference runtimes, and exposes an OpenAI-compatible local API gateway.

## Self-Hosted Household Workspace & Hardware-Tiered UI (`v1.0.0`)

N.A.D.I.A. ships with a **zero-npm, zero-CDN offline web workspace** (`http://127.0.0.1:8080/ui`) that automatically adapts to your hardware's RAM tier (`Auto | Lite | Full`):

| UI Tier | Target Hardware | What's Active | Measured Overhead |
| :--- | :--- | :--- | :--- |
| **`Lite`** | **`4 GB` RAM** *(default in `Auto`)* | Built-in Chat + animated Mascot + core widgets (`Model`, `RAM`, `CPU`), `15s` polling, no floating overlays | Streamlined low-RAM footprint |
| **`Full`** | **`8–16 GB+` RAM** *(default in `Auto`)* | Full Household Workspace: **Google Calendar UI** (`Month`/`Week`/`Day`/`Schedule`), **Writable Google OAuth & CalDAV calendars**, **Notes/Tasks/Recipes/Budget** draggable & resizable editor, **Smart Dense Auto-Sorting Widget Grid**, **Home Assistant widget & modal**, **two-pane Settings & Customize Companion modals**, **Optical Memory** viewer, draggable Quick-Chat mascot, `4s` polling | **`-3.2 MB` to `+3.5 MB`** gateway RSS Δ vs. Lite! |

- **Two-Pane Centered Settings Modal (`?settings=<tab>`):** Comfortable `980px` modal with left sidebar navigation (**Models**, **Tools**, **Widgets**, **Integrations**, **Audit**), card-grouped content, **Models search, sort (`Params`, `Disk`, `Context` ↑/↓), task filters (`Coding`, `Reasoning`, `Chat`, `RAG`, `Ready`) & `"Best for"` tooltips**, inline API key inputs per connector card, collapsible `+` setup forms, and a horizontally scrollable mobile layout (`390px+`).
- **Two-Pane Customize Companion Modal (`?customize=1`):** Live animated pixel-art preview stage (click to pet!) with state preview pills (`idle`, `listening`, `thinking`, `searching`, `speaking`, `sleep`), clickable **Mascot Pack** tiles, **Theme Palette** cards with real 3-dot color swatches, and **Accessory Overlay** pills.
- **Categorized Multi-Action Home Assistant Control & Widget:** Separates entities into **Lights**, **TV / Media**, **Switches**, **Climate**, **Covers & Locks**, and **Sensors**; supports multi-action commands with pronoun resolution (`"turn it off and turn on the living room light"`), bulk `"all"` control (`"turn on all the lights in living room"`), ambiguity clarification prompts, LLM-assisted fuzzy matching, ARP-aware full `/24` LAN discovery, and a `2×` Home Assistant widget with quick toggles and an expandable categorized modal (`POST /nadia/ui/ha/action`).
- **Smart Dense Widget Grid:** Compact `1×` metric cards (`Model`, `RAM`, `CPU`, `Location`) pair cleanly side-by-side with zero clipping; rich `2×` cards (`Weather` 5-day pixel-art forecast, `Next Events`, `Tasks`, `Home Assistant`) expand taller for extra detail; drag any card to reorder or leave **Auto-Sort Grid** ON for zero blank spaces.
- **Auto-Optimal Context Sizing (up to `1M`) + `nadia-vision` Auto-Compact:** Automatically computes the safest context window & KV quant (`4K` → `128K` → `1M` on capable hosts) per host RAM + model `max_context`, and compacts older chat turns into tiny PNGs at `82%`.
- **Voice Mic Silence Auto-Send & Lightweight Multi-Voice (Female/Male):** Click the mic button beside Send — stops & sends automatically after configurable silence (`5s` default). Switch instantly between **12 built-in Kokoro voices (`0` extra RAM)** and **8 on-demand lightweight Piper voices** (`nadia voice voices` or *Customize → Voice*).
- **Non-Loopback LAN Auth & Phase 6 Power Features (Zero Overhead on `4–16 GB`):** Automatic Bearer token auth on non-loopback `--host` binds, **Multi-Model Pool** (`nadia serve --pool`, `nadia pool`), **Cascadia LAN Peer-Pooling** (`nadia peer serve|join|status`, `--rpc-peers`), **Model Forge CLI** (`nadia forge recipes|imatrix|quantize|verify`), and **Apple Silicon / Metal** layer support — see [docs/ROADMAP.md](docs/ROADMAP.md) and [docs/PERFORMANCE_ARCHITECTURE.md](docs/PERFORMANCE_ARCHITECTURE.md).

### UI Screenshots (`Full` vs. `Lite`)

| Full Household Workspace (`8–16 GB+`) | Lite Companion UI (`4 GB`) |
| :---: | :---: |
| <img src="assets/ui_full_workspace.png" alt="N.A.D.I.A. Full Household Workspace UI" width="460" /> | <img src="assets/ui_lite_workspace.png" alt="N.A.D.I.A. Lite Companion UI" width="460" /> |
| *All 6 workspace views (Chat, Calendar, Tasks, Tools, Models, Memory) + smart dense widget grid.* | *Streamlined left rail (Chat & Tools), no floating overlays, and lightweight `15s` polling.* |

### Full-Version Workspace Views

| Calendar (`Month / Week / Day / Schedule`) | Tasks, Reminders & Notes / Recipes |
| :---: | :---: |
| <img src="assets/ui_full_calendar.png" alt="N.A.D.I.A. Calendar View" width="460" /> | <img src="assets/ui_full_tasks.png" alt="N.A.D.I.A. Tasks and Notes View" width="460" /> |
| *Google Calendar-style layout with hidden `+ Create`, multi-provider feeds & draggable Quick-Chat mascot.* | *Tasks, shopping lists, reminders & expandable notes/recipes with draggable/resizable floating editor.* |

| Grouped Hot / Cold Tools (`49` Tools) | Two-Pane Settings → Integrations (`v0.7.2`) |
| :---: | :---: |
| <img src="assets/ui_full_tools.png" alt="N.A.D.I.A. Hot and Cold Tools View" width="460" /> | <img src="assets/ui_full_integrations.png" alt="N.A.D.I.A. Two-Pane Settings Integrations Modal" width="460" /> |
| *Search, filter, enable/disable, unload cold tools, or generate new safe tools with your local model.* | *Centered two-pane Settings modal with Connected Services (Home Assistant, Sure), inline API keys & collapsible setup forms.* |

| Two-Pane Customize Companion (`v0.7.2`) | Floating Quick-Chat on Non-Chat Tabs |
| :---: | :---: |
| <img src="assets/ui_full_customize.png" alt="N.A.D.I.A. Two-Pane Customize Companion Modal" width="460" /> | <img src="assets/ui_full_quickchat.png" alt="N.A.D.I.A. Floating Quick-Chat Window on Non-Chat Tabs" width="460" /> |
| *Live animated mascot stage, clickable mascot tiles, real 3-dot theme color swatches & accessory pills.* | *Draggable floating Quick-Chat popup (with voice mic) accessible from any non-Chat tab without leaving the page.* |

### 10 Animated Pixel-Art Mascots, Fitted Accessories & 7 Built-In Themes

Every mascot ships as a crisp `28×28` animated sprite with **6 reactive states** (`idle`, `listening`, `thinking`, `searching`, `speaking` with audio lip-sync, and `sleep`), plus **bespoke per-mascot animated accessories** (`visor`, `scarf`, `glasses`, `headphones`, `crown`, `bandana`) that track every frame via `frame_offsets`. Drop custom JSON or sprite-sheet packs into `~/.nadia/mascots/` (`nadia ui mascot init my-pet`).

<p align="center">
  <img src="assets/mascots_showcase.png" alt="N.A.D.I.A. 10 Built-In Animated Pixel-Art Mascots" width="900" />
</p>

<p align="center">
  <img src="assets/accessories_showcase.png" alt="N.A.D.I.A. Bespoke Fitted & Animated Accessories" width="840" />
</p>

| Mascot ID | Persona & Character | Default Theme |
| :--- | :--- | :--- |
| `shiba-default` | **Mochi** — Warm ginger Shiba Inu (repo logo default) | `pumpkin-spice-mochi` |
| `shiba-latte` | **Latte** — Fluffy white Shiba Inu | `vanilla-latte` |
| `skull` | **Hone** (骨) — Friendly-spooky Undertale-inspired skeleton with glowing cyan eye & wide grin | `voyage-slate` |
| `cat-tuxedo` | **Kuro** (黒) — Black & white tuxedo cat | `vanilla-latte` |
| `capybara` | **Yuzu** — Chill capybara with orange yuzu citrus | `matcha-sage` |
| `spider` | **Kumo** (蜘蛛) — Friendly fuzzy jumping spider | `cyber-teal` |
| `bat` | **Koumori** (蝙蝠) — Midnight fruit bat with flapping wings | `voyage-slate` |
| `hamster` | **Kinako** (きなこ) — Round golden-cream hamster | `pumpkin-spice-mochi` |
| `bunny` | **Usagi** (うさぎ) — Snow-white bunny with twitching ears | `paper-light` |
| `rat` | **Remy** — Hooded grey-and-white fancy rat | `vanilla-latte` |

<p align="center">
  <img src="assets/themes_showcase.png" alt="N.A.D.I.A. 7 Built-In Color Themes" width="900" />
</p>

## Modular Six-Layer Repository Architecture

Following the [Service-Oriented Architecture Review](docs/archive/reviews/SERVICE_ARCHITECTURE_REVIEW.md), each N.A.D.I.A. layer is maintained as an independent Python package orchestrated by this repository in **embedded mode** by default (zero extra daemon overhead on 4-8 GB machines):

| Layer / Service | Repository | Responsibility |
| :--- | :--- | :--- |
| **Layer 1 / Service 0** | [nadia-profiler](https://github.com/betosalvestrini/nadia-profiler) | Host hardware probe (Linux/Windows), memory governor, opt-in OS tuning |
| **Layer 2 / Service 2** | [nadia-router](https://github.com/betosalvestrini/nadia-router) | Capability-aware execution scheduler & honest CPU/GPU/NPU dispatcher |
| **Layer 3 / Services 1 & 3** | [nadia-compute](https://github.com/betosalvestrini/nadia-compute) | Backend adapters (`ik_llama`/`llama.cpp`, `bitnet`, `openset`, `beebit`), prebuilt installer, backend-local speculation contracts |
| **Layer 4 / Service 4** | [nadia-memory](https://github.com/betosalvestrini/nadia-memory) | Storage-aware residency (`mmap`/`mlock`), MoE cache admission, memory reservations |
| **Layer 5 / Service 5** | [nadia-vision](https://github.com/betosalvestrini/nadia-vision) | Zero-residency `OpticalMemoryIndex`, OCR tool schema, Gate 5 evaluator |
| **Layer 6 / Service 6** | [nadia-voice](https://github.com/betosalvestrini/nadia-voice) | On-demand VAD/STT/TTS voice contracts & Gate 6 evaluator |
| **Orchestrator / Services 7-9** | [NADIA](https://github.com/betosalvestrini/NADIA) | LLM & sidecar catalogs, auto context sizing, setup wizard, CLI, SSE gateway, Household Workspace UI (`10` mascots, `7` themes), Hot/Cold guardrailed tools, calendar connector, benchmarks |

## Platform Support

- **Linux**: Supported (primary target for legacy/discarded hardware with `vm.swappiness=10` and `memlock unlimited` governance).
- **Windows**: Supported (hardware probing via CIM/WMI, physical disk detection, Vulkan/Intel accelerator discovery, and memory-pressure auditing).
- **macOS**: **Planned for a later release.** macOS (Apple Silicon / Metal / Accelerate) will be the focus of a follow-up milestone once the Linux and Windows foundations are complete.

## Six-Layer Architecture

1. **Layer 1 — Hardware Probe & Deterministic Memory Governor**: Detects total/available RAM tier (`4gb`, `8gb`, `16gb`, `16gb+`), channel topology & bandwidth, storage class (`NVMe` vs. `SATA SSD` vs. `HDD`), CPU physical cores & SIMD extensions (`AVX-512 VNNI/VBMI`, `AVX2`, `ARM NEON/dotprod/i8mm`), and available accelerators (`Vulkan iGPU`, `Intel SYCL/OpenVINO`, `Snapdragon NPU`). Enforces strict per-tier RAM and KV-cache budgets to avoid swap collapse.
2. **Layer 2 — Heterogeneous Chipset Dispatcher**: Live capability-aware routing across `cpu`, `opencl-adreno`, `qnn` (Qualcomm Hexagon NPU HTP), and `moe-hybrid` with honest CPU fallbacks whenever a GPU/NPU path is slower or unstable.
3. **Layer 3 — Multiplication-Free Compute & Unified Speculative Engine**: Composes `ik_llama.cpp` / `llama.cpp` (`--spec-type ngram-mod|ngram-cache|draft-mtp`), Qualcomm `onnxruntime-genai` (`QNN HTP`), `bitnet.cpp`, `openset-llm`, and `beebit` adapters with automatic tight-RAM guards.
4. **Layer 4 — Sparse Knowledge, KV Persistence & On-Demand Expert Streamer**: Prioritizes sparse MoE models (`Qwen3 30B-A3B`, `Gemma 4 26B A4B`, `OLMoE 1B-7B`) with live `ClassLruTracker` telemetry (`GET /nadia/moe-telemetry`), storage-pressure throttling, and persisted KV-cache sessions (`NKV1` `zlib`, `NKV2`/`KVT2` `kvtc` `7.28×`, `NKV3` `zstd`).
5. **Layer 5 — Compact KV & Dynamic Optical Context Recall (On-Disk OCR Skill)**: Enforces Flash Attention with hardware+model-aware `q4_0`/`q8_0`/`f16` KV sizing, renders archived chat turns into tiny grayscale PNGs (`ConversationPageRenderer`), and runs zero-residency OCR workers (`SubprocessOcrWorker`: native Windows `winrt-ocr` + cross-platform `onnx-ppocr`, **Gate 5 `PASS`: `10/10` both**) plus automatic UI context compaction at `82%`.
6. **Layer 6 — Natural Voice Interaction Layer (On-Demand VAD, STT & TTS)**: Hardware-tiered local voice pairing `silero-vad` with: `moonshine-tiny` + `piper-lessac` (`4 GB` default — **Gate 6A `PASS`: `953.9 ms` med LLM→audio**), `whisper-base` + `piper-kristin-medium` (`8 GB`), and `parakeet-tdt-0.6b-v3` + `kokoro-onnx` `24 kHz` zero-OOV TTS (`12–16 GB+`), plus browser mic silence auto-send (`voice_silence_s`).

## 4-16 GB Hardware Envelope

| Hardware Tier | Available Model Budget (After OS) | Recommended Verified LLMs | Auto Ctx / KV | OCR & Voice Sidecars |
| :--- | :--- | :--- | :---: | :--- |
| **4 GB Base** | ~1.5-2.5 GB | `llama-3.2-1b-q4`, `qwen2.5-1.5b-qnn` (NPU), `qwen3.5-2b-mtp-q4`, `llama-3.2-3b-q4` | `2K–4K / q4_0` | OCR: `winrt` / `onnx-ppocr`; Voice: `silero-vad` + `moonshine-tiny` + `piper-lessac` |
| **8 GB Mid-Tier** | ~4.0-5.0 GB | `qwen3.5-2b-mtp-q4`, `gemma-4-e2b`, `gemma-4-e4b`, `phi-4-mini-3.8b-q4` | `4K–8K / q4_0` | OCR: `winrt` / `onnx-ppocr`; Voice: `whisper-base` + `piper-kristin-medium` |
| **12-16 GB Ceiling** | ~8.0-12.0 GB | `gemma-4-e2b`, `olmoe-1b-7b-q4`, `qwen3-8b-q4`, `gemma-4-26b-a4b-q2`, `qwen3-30b-a3b-q2` | `4K–16K` (`f16` on OLMoE) | OCR: `winrt` / `onnx-ppocr`; Voice: `parakeet-tdt-0.6b-v3` + `kokoro-onnx` (`24 kHz`) |

## Documentation, Agent Context & Skills

- **[docs/SETUP.md](docs/SETUP.md)** — Complete setup guide (orchestrator, standalone layers, CPU/OpenCL/Hexagon NPU runtimes, live web search, troubleshooting)
- **[docs/BENCHMARKS.md](docs/BENCHMARKS.md)** — Reproducible head-to-head benchmarks vs. raw `llama.cpp` and `onnxruntime-genai`
- **[docs/PERFORMANCE_ARCHITECTURE.md](docs/PERFORMANCE_ARCHITECTURE.md)** — Deep dive into where all N.A.D.I.A. speed and memory gains come from (and honest trade-offs)
- **[docs/archive/phases/PHASE1_REPORT.md](docs/archive/phases/PHASE1_REPORT.md)** — Phase 1 progress report, multi-tool comparison, and pre-Phase-2 improvement plan
- **[docs/archive/phases/PHASE1_5_REPORT.md](docs/archive/phases/PHASE1_5_REPORT.md)** — Phase 1.5 closure report (controlled 5-run suite, live gateway reliability, open physical 4 GB gate)
- **[docs/archive/phases/PHASE2_REPORT.md](docs/archive/phases/PHASE2_REPORT.md)** — Phase 2 comparative report (`50.79 tok/s` code, **`7.28×` real KV compression**, `BitNet` `59.0 tok/s`)
- **[docs/archive/phases/PHASE3_REPORT.md](docs/archive/phases/PHASE3_REPORT.md)** — Phase 3 MoE report (**`Qwen3-30B-A3B` `31.99 tok/s`**, `OLMoE-1B-7B` `89.97 tok/s`, live `/nadia/moe-telemetry`)
- **[docs/archive/phases/PHASE4_REPORT.md](docs/archive/phases/PHASE4_REPORT.md)** — Phase 4 multimodal report (**Gate 5 `PASS`: `10/10` OCR + `KYOTO-42`**, tiered `Parakeet TDT 0.6B v3` + zero-OOV `kokoro-onnx` voice, guardrailed assistant tools)
- **[docs/archive/phases/PHASE4_5_REPORT.md](docs/archive/phases/PHASE4_5_REPORT.md)** — Phase 4.5 **Interactive Companion UI** (**`PASSED`: `+6.14 MB` UI overhead**, `42.86 KB` offline animated Shiba Inu UI, custom mascot packs, browser voice)
- **[docs/archive/phases/PHASE4_6_REPORT.md](docs/archive/phases/PHASE4_6_REPORT.md)** — Phase 4.6 **Daily Skills, Multi-Provider Calendar Connector & Golden v2.0** (`30/30` on `gemma-4-e2b` & `qwen3-30b-a3b-q2`, `4` HOT + `27` COLD tools)
- **[docs/benchmarks/v05_tiered_ui_and_context.md](docs/benchmarks/v05_tiered_ui_and_context.md)** — **`v0.5.0` Auto-Optimal Context Sizing & 11-Model Tiered UI / Tools Benchmark** (`0` OOMs, `7/10` `5/5` QA, `-3.2 to +3.5 MB` Full vs Lite RSS Δ)
- **[docs/benchmarks/QUALITY.md](docs/benchmarks/QUALITY.md)** — Latest **12-model quality + guardrailed tool-use sweep** (`1B → 30.5B`) & Ollama/raw `llama.cpp` comparison
- **[docs/benchmarks/GOLDEN_DATASET.md](docs/benchmarks/GOLDEN_DATASET.md)** — **Golden Assistant Dataset & Hot/Cold Tool Calling** (**`81.5%–90.0%` smaller tool prompt**, `0` safety breaches)
- **[docs/benchmarks/LAYER_BASELINES.md](docs/benchmarks/LAYER_BASELINES.md)** — Per-layer baseline docs (`docs/benchmarks/layers/`) & raw JSON archive (`docs/benchmarks/results/README.md`)
- **[docs/ROADMAP.md](docs/ROADMAP.md)** — Phased roadmap & status tracker
- **[docs/NEXT_PHASES_PLAN.md](docs/NEXT_PHASES_PLAN.md)** — Detailed implementation plan for **Phase 6A (Multi-Model Deployment on Big Machines)**, **Phase 6B (`Cascadia` LAN Peer-Pooling)**, **Phase 6C (`Model Forge`)**, open gates & **macOS**
- **[docs/decisions/README.md](docs/decisions/README.md)** — Architecture Decision Records (ADRs 0001–0007)
- **[AGENTS.md](AGENTS.md)** — Concise project context, engineering invariants, and quick commands for AI coding agents
- **`.agents/skills/`** — Ready-to-use agent skills (`nadia-deploy-and-run`, `nadia-benchmark-and-compare`, `nadia-embed-layers`, `nadia-troubleshoot-edge`, `nadia-daily-assistant`, `nadia-calendar-connector`, `nadia-integrations-setup`, `nadia-custom-tools-and-widgets`, `nadia-integrate-your-service`, `nadia-smart-home-and-household`, `nadia-local-docs-and-vision`, `nadia-persona-agents`, `nadia-docker-services`)

## Quickstart

```bash
pip install -e ".[dev]"
```

### 1. Guided Interactive Initial Setup (Recommended)

```bash
# Evaluates models for your hardware, sets optimal context window & KV quant,
# lets you pick Tool/Skill packs, optional Voice/OCR sidecars, UI Tier, Mascot & Theme
python scripts/setup_wizard.py
# Or via the CLI:
nadia setup --interactive
nadia setup --interactive --dry-run  # Preview without downloading

# Non-interactive zero-config setup:
nadia setup
nadia setup --dry-run
```

### 2. Probe host hardware and deterministic memory budget

```bash
nadia probe
nadia probe --bench-bw
nadia probe --json
```

### 3. List deployable LLMs and multimodal sidecars tailored to your hardware

```bash
# LLMs for this machine or a simulated legacy host
nadia models list
nadia models list --task coding
nadia models list --simulate-ram 4 --simulate-storage hdd --simulate-channels 1
nadia models list --simulate-ram 16 --simulate-storage nvme --simulate-channels 2

# Hardware-matched OCR & Voice (VAD/STT/TTS) sidecars
nadia sidecars list
nadia sidecars list --kind ocr
nadia sidecars list --simulate-ram 4

# Complete 6-layer local assistant stack (LLM + OCR + VAD + STT + TTS)
nadia sidecars stack
nadia sidecars stack --simulate-ram 4
nadia sidecars stack --simulate-ram 16 --json
```

### 4. Serve the Household Workspace UI, Voice, Calendar & Tools

```bash
# Serve best balanced local model with auto context sizing & smart web search
nadia serve gemma-4-e2b --web-search-mode auto --host 127.0.0.1 --port 8080

# Open the offline Household Workspace UI (or launch frameless desktop window)
nadia ui open --url http://127.0.0.1:8080

# Voice sidecars & terminal push-to-talk
nadia voice setup
nadia voice chat --url http://127.0.0.1:8080 --model gemma-4-e2b

# Multi-provider calendars, self-hosted connectors & Hot/Cold tool lifecycle
nadia calendar sources
nadia connectors templates
nadia connectors discover sure --base-url http://192.168.1.48:3002 --allow-lan --save-draft
nadia connectors list
# Phase 5: Home Assistant, LAN discovery, recipes/budget, cloud providers & context scaling bench
nadia connectors discover-lan
nadia bench-ctx gemma-4-e2b
nadia bench-ctx qwen3.5-2b-mtp-q4
```

### 5. Install backends, audit OS tuning & benchmark

```bash
# Download latest matching prebuilt ggml-org/llama.cpp release (cpu|vulkan|opencl-adreno)
nadia backend install ik_llama --prebuilt --gpu-backend opencl-adreno
nadia backend list
nadia backend register ik_llama /path/to/llama-server

# Audit OS memory tuning & run reproducible benchmarks / quality checks
nadia tune --check
nadia bench gemma-4-e2b --url http://127.0.0.1:8080 --duration-min 1
nadia golden gemma-4-e2b --url http://127.0.0.1:8080
```

## Measured Benchmarks (`v1.0.0` — 14-Model Release Sweep + Ollama `0.40.26` Ref)

Fresh **`v1.0.0`** measurements with N.A.D.I.A.'s **auto-selected optimal context windows (`4K → 128K`)** using order-balanced `ABC / CBA / BAC` interleaved rounds across **Headless**, **Lite UI + Tools**, and **Full UI + Tools** ([docs/benchmarks/v100_all_models.md](docs/benchmarks/v100_all_models.md), [`v1.0.0` raw JSON](docs/benchmarks/results/snapdragon_x_plus_v100_all_models.json)), alongside **Ollama `0.40.26` (`4K` default)** ref ([`v0.8.0` comparison JSON](docs/benchmarks/results/snapdragon_x_plus_v080_full_comparison.json)) and [docs/PERFORMANCE_ARCHITECTURE.md](docs/PERFORMANCE_ARCHITECTURE.md).

| Model | Auto Ctx / KV | Raw `llama.cpp` | Ollama `0.40.26` *(ref)* | Headless | Lite UI | Full UI | vs. Raw *(H)* | `v0.8.0 → v1.0.0` Full UI | Live QA |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `128K / q4_0` | `32.24` | `54.03` | **`86.01`** | **`67.53`** | **`86.17`** | **`+166.8%`** | `81.8 → 86.2 (+5.4%)` | `4/5` |
| **`qwen2.5-1.5b-q4`** | `32K / q8_0` | `26.66` | `42.90` | **`68.77`** | **`61.52`** | **`65.13`** | **`+157.9%`** | `62.3 → 65.1 (+4.6%)` | **`5/5`** |
| **`deepseek-r1-1.5b-q4`** | `128K / q8_0` | `26.96` | `49.65` | **`66.41`** | **`63.00`** | **`61.19`** | **`+146.3%`** | `60.3 → 61.2 (+1.5%)` | `4/5` |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | — | **`64.30`** | **`62.07`** | **`62.07`** | — | `62.4 → 62.1 (-0.5%)` | `4/5` |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.98` | `37.25` | **`49.44`** | **`50.10`** | **`47.06`** | **`+106.2%`** | `48.0 → 47.1 (-2.0%)` | **`5/5`** |
| **`llama-3.2-3b-q4`** | `128K / q4_0` | `13.39` | `25.52` | **`36.62`** | **`32.58`** | **`32.73`** | **`+173.5%`** | `30.8 → 32.7 (+6.4%)` | `4/5` |
| **`gemma-3-4b-q4`** | `64K / q4_0` | `8.50` | `20.47` | **`30.11`** | **`26.91`** | **`26.99`** | **`+254.2%`** | `25.2 → 27.0 (+7.2%)` | `4/5` |
| **`qwen3-4b-q4`** | `32K / q4_0` | `11.29` | `20.34` | **`30.55`** | **`26.22`** | **`26.88`** | **`+170.6%`** | `25.0 → 26.9 (+7.6%)` | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.48` | `28.70` | **`44.02`** | **`41.81`** | **`42.09`** | **`+126.0%`** | `43.3 → 42.1 (-2.8%)` | **`5/5`** |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `35.25` | `56.73` | **`92.31`** | **`71.04`** | **`74.24`** | **`+161.9%`** | `67.4 → 74.2 (+10.1%)` | **`5/5`** |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.59` | `15.46` | **`26.14`** | **`24.07`** | **`24.12`** | **`+204.3%`** | `23.1 → 24.1 (+4.2%)` | **`5/5`** |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.51` | `11.36` | **`18.01`** | **`16.73`** | **`16.58`** | **`+226.9%`** | `16.0 → 16.6 (+3.6%)` | `4/5` |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `5.01` | `13.46` | **`21.33`** | **`19.92`** | **`19.65`** | **`+325.8%`** | `18.5 → 19.7 (+6.3%)` | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `3.04` | `16.54` | **`29.76`** | **`28.75`** | **`29.64`** | **`+879.0%`** | `29.3 → 29.6 (+1.1%)` | **`5/5`** |

*\*`14/14` models completed with `0` errors (**`64/70` = `91.4%` live QA**, `56/56` on math/weather/note/coding, `cold_loaded_after_unload == 0` on all 14). Full UI TTFT dropped **`-32.0%` to `-54.6%`** across 11 models vs. `v0.8.0`. For `v0.8.0` results see [docs/benchmarks/v080_all_models.md](docs/benchmarks/v080_all_models.md).*

- **Expanded Open-Weight Catalog (`46` models across `4 GB → 64 GB+`):** includes **DeepSeek-R1 Distill** (`1.5B`, `7B`, `14B`, `32B`, `70B`), **Moonshot Kimi** (`Kimi-VL A3B`, `Kimi K2`), **Qwen2.5-1M** (`7B`/`14B` native `1M` context), **Qwen3** (`4B`, `8B`, `14B`, `30B-A3B`, `32B`, `235B`), **Gemma 3/4**, **Mistral / Devstral 24B**, **Llama 3.2/3.3/4 Scout (`1M`)**, **Phi-4**, **GLM-4 9B**, **OLMoE**, and **BitNet/Bonsai**. `GET /nadia/ui/models` strictly filters to host-compatible models.
- **Lite/Full UI Latency Optimization (`v0.7.1-opt`):** skipped unnecessary auto web searches on timeless conceptual prompts (`"Explain ..."`), offloaded `search_web_live()` to a worker thread, and added a 15s TTL cache on `calendar_next` polling — cutting Full UI TTFT by **`45–53%`** and boosting `llama-3.2-3b-q4` Lite UI from `16.12 → 27.77 tok/s` (`+72%`, **`5/5` QA**) and `qwen3.5-2b-mtp-q4` Lite UI from `31.62 → 47.58 tok/s` (`+50%`). See [v071_all_models.md](docs/benchmarks/v071_all_models.md).

## Implementation Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md) for the complete milestone checklist and six falsifiability gates:

- **Phase 1 (`INTEGRATION_TESTED` — Acceptance Pending)**: Hardware probe & memory governor (Linux + Windows), LLM & multimodal sidecar catalogs, `OpticalMemoryIndex`, native backend manager, deployment planner, OpenAI-compatible gateway, and 6-gate evaluators. *Pending: 30-min soak on a physical 4 GB Linux machine.*
- **Phase 1.5 (`CLOSED`)**: Zero-config `nadia setup`, prompt prefix caching (`--cache-prompt` / capped `-cram`), adaptive `--repack`, QNN SSE streaming + lock, and controlled 5-run benchmark suites.
- **Phase 2 (`KV Gate PASSED 7.28×; Prose Spec Partial`)**: Real `ngram-mod` (`1.53–1.55×` on `3B` code), `NKV1`/`NKV2`/`NKV3` (`zstd`) KV persistence (**`7.28×` real compression, `3/3` recall**), and honest `BitNet TQ2_0` quality audit. Native C++ `SubTernary` remains open for general-prose speedup.
- **Phase 3 (`PASSED`)**: Live `ClassLruTracker` (`/nadia/moe-telemetry`), `moe-hybrid` offload, and **`Qwen3-30B-A3B-Q2_K` at `31.99 tok/s`** + 5-min thermal soak (`0` errors, peak `78.05 °C`).
- **Phase 4 (`Gate 5, Gate 6A & Gate 6B Latency PASSED`)**: `ConversationPageRenderer` PNG archival, `winrt` + cross-platform `onnx-ppocr` (`10/10` OCR, `0 MB` idle), tiered CPU voice (**`4 GB` `953.9 ms` med `PASS`**; **`16 GB` `kokoro-onnx` `759.5 ms` med / `899.5 ms` E2E, `5/5 < 1.0 s`**), everyday assistant prompt, and guardrailed Hot/Cold tools.
- **Phase 4.5 (`PASSED`)**: **Interactive Companion UI — Animated Customizable Mascot** (`Mochi` & `Latte` pixel-art Shiba Inu, 6 reactive states, custom sprite packs, browser voice, `+6.14 MB` overhead).
- **Phase 4.6 (`PASSED`)**: **Daily Skills, Multi-Provider Calendar Connector & Golden v2.0** (`local`/`ics`/`google`/`caldav`, `manage_checklist`, `convert_timezone`, `split_bill`, `morning_briefing`, `search_personal_memory`).
- **Phase 4.7 (`PASSED — v0.5.0`)**: **Self-Hosted Household Workspace, Tiered UI & Writable Calendars** — Offline multi-view UI (`Auto | Lite | Full` hardware tiering), Google Calendar `Month`/`Week`/`Day`/`Schedule` UI, in-browser Google OAuth wizard + live `Allow Connected Calendar Writes` toggle, smart dense **Auto-Sorting Widget Grid** with drag-and-drop reordering and selective vertical resizing, resizable/draggable floating Notes & Tasks editor, `save_recipe` structured recipes, smart fuzzy edit/merge with delete-only verification, Context Window Meter/Optimizer + `nadia-vision` auto-compact, and mic silence auto-send.
- **Phase 5 (`PASSED — v0.7.2`)**: Home Assistant smart home connector (`ha_list_entities` w/ category aliases, `ha_get_state`, `ha_call_service`, `ha_execute_actions`, `ha_control_by_name`, `summarize_ha_entities` — controllable-only filtering, device categorization into lights/TV/sensors/switches/climate/locks/covers, multi-action commands w/ pronoun resolution, bulk `"all"` control, ambiguity clarification prompts, LLM-assisted fuzzy matching, direct-reply bypass, opt-in writes & lock/alarm confirmation, rich `2×` Home Assistant widget & expandable modal via `POST /nadia/ui/ha/action`), ARP-aware full `/24` LAN self-hosted service discovery (`nadia connectors discover-lan`), 5 homelab blueprints (`homeassistant`, `jellyfin`, `pihole`, `paperless-ngx`, `nextcloud`), dedicated **Recipes Hub** (structured ingredients, scaling, shopping list sync), **Household Budgeting** ledger (monthly category totals, recurring bills, OCR receipt import), **opt-in Cloud Frontier LLM API providers** (`openai`, `gemini`, `anthropic`, `custom` via `cloud:*`, local-first default, SSE streaming), **two-pane Settings & Customize Companion modals** (live mascot stage, clickable tiles, real color swatches, collapsible setup forms), **`> 16 GB` workstation hardware discovery (`16gb+`, `32gb`, `64gb+` + dGPU VRAM), 46-model open-weight catalog (`1B → 235B`), and context scaling up to `1M` (`1,048,576`) tokens on capable hosts**, plus the **live context-window scaling benchmark (`nadia bench-ctx`)** verifying native-128K small models (`gemma-4-e2b` **`46.30 tok/s @ 128K`, `+211 MB` RSS**; `llama-3.2-1b-q4` **`86.94 tok/s @ 128K`**; `llama-3.2-3b-q4` **`35.26 tok/s @ 128K`, `-6.1%`**) under `q4_0` KV cache. See [phase5_context_scaling.md](docs/benchmarks/phase5_context_scaling.md).
- **Phase 6 (`Software Implemented — Hardware Validation Pending`)**: **Multi-Model Pool & Auto-Router** (`ModelPoolManager`, `nadia pool`, `#modelPoolCard`), **`Cascadia` LAN Peer-Pooling** (`src/nadia/cluster/`, `nadia peer`, `--rpc-peers`), and optional **`Model Forge` CLI** (`src/nadia/forge/`, `nadia forge`). Live loopback/auth/pool/binary-discovery verified; physical multi-node LAN & `>= 32 GB` workstation acceptance pending.
- **Phase 7 (`PASSED — v0.6.0` — "Integrate Your Service")**: Open declarative connector platform (`src/nadia/connectors/`), 3-layer endpoint discovery & draft skill (`discover_and_draft_connector`, `nadia-integrate-your-service`), pinned-origin SSRF + LAN opt-in, `0600` local secret vault, read-only defaults with `[CONFIRMATION REQUIRED]` destructive gates, COLD lazy-loaded service tools (`0` idle prompt bloat), optional read-only connector metric widget cards, hardware-aware UI model list (filters by host RAM tier/NPU rather than temporarily low free RAM), CLI (`nadia connectors`), and **Settings → Integrations → Connected Services** UI. Verified live against **Sure (`sure.am`)** at `http://192.168.1.48:3002`.
- **Pre-Phase 8 (`PASSED — v0.8.0`)**: UI `tok/s` & multi-turn KV prefix-cache optimizations (pause polling while streaming, merged `/nadia/telemetry`, `mtime_ns` caches, paced mascot canvas, `rAF` DOM batching, zero-copy SSE byte passthrough, static system prompt prefix `-62.4%` Turn-2 TTFT on `1B` / `-41.6%` on `gemma-4-e2b`), `deepseek-r1-1.5b-q4` & `qwen2.5-1.5b-q4` **`5/5` QA**, `qwen2.5-1.5b-qnn` NPU streaming fix (**`64.73 / 62.51 / 62.41 tok/s`, `4/5` QA**), archived historical docs/benchmarks, extracted `routes_ui_household.py` & `ui_weather.js`, and aligned `v0.8.0` versions across all 7 repos.
- **Phase 8 (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)**: Zero-bloat local Document RAG (`sqlite3` FTS5 + BM25, `0.0 MB` embedding RAM, on-demand OCR, `nadia docs`) and native vision chat (`--mmproj` + transient OCR fallback).
- **Phase 9 (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)**: First-class MCP Client (stdio + SSRF-guarded HTTP, COLD lazy-loaded tools) and MCP Server (`nadia mcp serve`).
- **Phase 10 (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)**: **Independent Persona Agents, Schedules & Mobile LAN PWA** — `~1–2 KB` JSON manifests sharing 1 LLM (`src/nadia/agents/`, 3 starters, scoped tool policy, `max_hops=1` `@mention` handoff, `X-NADIA-Agent` header), COLD creation tools + `.agents/skills/nadia-persona-agents/`, dedicated **`Agents`** UI tab, `nadia schedule`, and `/ui/manifest.json` + `/ui/sw.js`.
- **Phase 11 (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)**: **Guided Self-Hosted Docker Service Launcher, Monitor & Safe Network Exposure Assistant** — 10 pinned-tag blueprints (`src/nadia/docker_ops/`), `nadia docker` CLI + 6 COLD tools + `.agents/skills/nadia-docker-services/`, loopback/RAM-capped Compose drafts, confirmation gates, 4-option exposure guide, and dedicated **`Services`** UI tab.
- **Phase 12 (`IMPLEMENTED & UNIT_TESTED — v1.0.0`)**: Wake-word detector & live barge-in controller (`nadia_voice/wakeword.py`, `11/11` voice tests passing; mic soak pending).
- **Phase 13 (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)**: Household multi-user profiles (`nadia profiles`), zero-ML outbound PII/secret redactor (`/nadia/ui/privacy/redact-preview`), and stdlib encrypted `nadia backup export|restore`.
- **Phase 14 (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)**: Edge Appliance Mode — `NKV3` hibernate + `Free RAM` topbar button, battery/thermal governor (`nadia-profiler` `read_power_thermal()`), `nadia doctor` (`10` checks), and `nadia service generate`.
- **Phase 15 (`IMPLEMENTED & E2E_VERIFIED — v1.0.0`)**: Local IDE FIM autocomplete (`POST /v1/completions`, `nadia ide-config`), zero-code-exec `.nadia-pack` (`nadia pack`), and `nadia eval` local A/B playground.
- **macOS Milestone (`Layer Support Implemented — Hardware Verification Pending`)**: Apple Silicon / Metal / Accelerate probing, router dispatch, compute flags, and optional `apple_vision` OCR hook.

## Reference Specifications & Upstream Ecosystem

- [docs/NADIA_HYPOTHESIS.md](docs/NADIA_HYPOTHESIS.md) — Updated hypothesis with Optical Recall & Voice I/O
- [docs/IMPLEMENTATION_SPEC.md](docs/IMPLEMENTATION_SPEC.md) — Engineering implementation specification
- [docs/reviews/README.md](docs/reviews/README.md) — External reviews & prioritized action tracker
- [docs/archive/reviews/SERVICE_ARCHITECTURE_REVIEW.md](docs/archive/reviews/SERVICE_ARCHITECTURE_REVIEW.md) — Service-Oriented Architecture Review
- [docs/archive/reviews/FINDINGS_AND_SUGGESTIONS.md](docs/archive/reviews/FINDINGS_AND_SUGGESTIONS.md) — Code & Design Findings and Suggestions

### Core Inference, Chipset Backends, & MoE Streamers

| Subsystem | Upstream Repositories |
| :--- | :--- |
| Core Runtime & API Server | [ik_llama.cpp](https://github.com/ikawrakow/ik_llama.cpp), [llama.cpp](https://github.com/ggml-org/llama.cpp), [openset-llm](https://github.com/opensetlabs/openset-llm), [BeeBit](https://github.com/layer8labs8/beebit), [Frink](https://github.com/antonellof/frink), [MemVanta](https://github.com/sauravsingla/MemVanta) |
| LUT & Ternary Kernels | [microsoft/T-MAC](https://github.com/microsoft/T-MAC), [microsoft/BitNet](https://github.com/microsoft/BitNet), [OxiBonsai](https://github.com/cool-japan/oxibonsai), [HyMT2Sharp](https://github.com/sdcb/HyMT2Sharp) |
| Unified Speculation | [llama-modchip](https://github.com/synchopate/llama-modchip), SubTernary (`arXiv:2610.28671v1`) |
| MoE Expert Streaming | [Janas](https://github.com/prabanta-dev/janas), [Colibri](https://github.com/JustVugg/colibri), [BigMoeOnEdge](https://github.com/Helldez/BigMoeOnEdge) |
| Chipset Offload & Pooling | [ToRc](https://github.com/Rendeverance/ToRc), [ExecuTorch](https://github.com/pytorch/executorch) |
| KV Compression & Persistence | [kvtc-poc](https://github.com/bet0x/kvtc-poc), [quant.cpp](https://github.com/quantumaikr/quant.cpp) |
| Edge Serialization & QAT | [CTranslate2](https://github.com/OpenNMT/CTranslate2), [Alibaba MNN](https://github.com/alibaba/MNN), [BitDistiller](https://github.com/DD-DuDa/BitDistiller), [EfficientQAT](https://github.com/OpenGVLab/EfficientQAT) |
| Workspace UI Inspiration | [Odysseus](https://github.com/odysseus-dev/odysseus) *(inspired the 3-pane workspace layout; re-implemented from scratch in lightweight MIT vanilla HTML/CSS/JS)* |

### Dynamic Optical Recall (OCR) & Voice Interaction (VAD / STT / TTS)

| Role | Upstream Repositories |
| :--- | :--- |
| On-Disk OCR Recall | [Indra OCR](https://github.com/datalab-to/indra), [Myna OCR](https://github.com/BevinV/myna-ocr), [franken_ocr](https://github.com/Dicklesworthstone/franken_ocr), [RapidOCR](https://github.com/RapidAI/RapidOCR), [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) |
| Voice Activity Detection | [silero-vad](https://github.com/snakers4/silero-vad) |
| Speech-to-Text (STT) | [whisper.cpp](https://github.com/ggml-org/whisper.cpp), [Faster Whisper](https://github.com/SYSTRAN/faster-whisper), [Moonshine](https://github.com/moonshine-ai/moonshine), [tstt](https://github.com/spelabs-ai/tstt), [VibeVoice](https://github.com/microsoft/VibeVoice) |
| Text-to-Speech (TTS) & Suites | [Chotu-TTS](https://github.com/zhu-j-faceonlive/Chotu-TTS), [Paradee](https://github.com/sahilmahendrakar/paradee), [Piper TTS](https://github.com/OHF-Voice/piper1-gpl), [Pocket TTS](https://github.com/kyutai-labs/pocket-tts), [speech.cpp](https://github.com/nyosegawa/speech.cpp), [Pipecat](https://github.com/pipecat-ai/pipecat) |

## License

MIT License — see [LICENSE](LICENSE).
