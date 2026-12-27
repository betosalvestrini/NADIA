<p align="center">
  <img src="assets/logo.jpg" alt="N.A.D.I.A. Pixel-Art Shiba Inu Logo" width="180" />
</p>

# N.A.D.I.A.

**Nano Assistant for Decentralized Intelligence and Autonomy**

N.A.D.I.A. is a hardware-aware local AI inference orchestrator and CLI engineered to turn discarded, legacy, and edge hardware with **4 GB to 16 GB of system RAM** into self-sufficient, privacy-preserving, voice-capable intelligence nodes with expansive cross-conversation memory. It translates the [N.A.D.I.A. Hypothesis](docs/NADIA_HYPOTHESIS.md) and [Engineering Implementation Specification](docs/IMPLEMENTATION_SPEC.md) into a single Python orchestrator that profiles host hardware, recommends LLMs **and multimodal OCR/voice sidecars** tailored to actual RAM/bandwidth/storage limits, composes proven native C++/Rust inference runtimes, and exposes an OpenAI-compatible local API gateway.

## Self-Hosted Household Workspace & Hardware-Tiered UI (`v0.5.0`)

N.A.D.I.A. ships with a **zero-npm, zero-CDN offline web workspace** (`http://127.0.0.1:8080/ui`) that automatically adapts to your hardware's RAM tier (`Auto | Lite | Full`):

| UI Tier | Target Hardware | What's Active | Measured Overhead (`v0.5.0`) |
| :--- | :--- | :--- | :--- |
| **`Lite`** | **`4 GB` RAM** *(default in `Auto`)* | Built-in Chat + animated Mascot + core widgets (`Model`, `RAM`, `CPU`), `15s` polling, no floating overlays | Streamlined low-RAM footprint |
| **`Full`** | **`8–16 GB+` RAM** *(default in `Auto`)* | Full Household Workspace: **Google Calendar UI** (`Month`/`Week`/`Day`/`Schedule`), **Writable Google OAuth & CalDAV calendars**, **Notes/Tasks/Recipes** draggable & resizable editor, **Smart Dense Auto-Sorting Widget Grid**, **Optical Memory** viewer, draggable Quick-Chat mascot, `4s` polling | **`-3.2 MB` to `+3.5 MB`** gateway RSS Δ vs. Lite! |

- **Smart Dense Widget Grid:** Compact `1×` metric cards (`Model`, `RAM`, `CPU`, `Location`) pair cleanly side-by-side with zero clipping; rich `2×` cards (`Weather` 5-day pixel-art forecast, `Next Events`, `Tasks`) expand taller for extra detail; drag any card to reorder or leave **Auto-Sort Grid** ON for zero blank spaces.
- **Auto-Optimal Context Sizing + `nadia-vision` Auto-Compact:** Automatically computes the safest context window & KV quant (`4K` → `8K` → `16K` → `32K`) per host RAM + model `max_context`, and compacts older chat turns into tiny PNGs at `82%`.
- **Voice Mic Silence Auto-Send:** Click the mic button beside Send — stops & sends automatically after configurable silence (`5s` default).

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

Following the [Service-Oriented Architecture Review](docs/reviews/SERVICE_ARCHITECTURE_REVIEW.md), each N.A.D.I.A. layer is maintained as an independent Python package orchestrated by this repository in **embedded mode** by default (zero extra daemon overhead on 4-8 GB machines):

| Layer / Service | Repository | Responsibility |
| :--- | :--- | :--- |
| **Layer 1 / Service 0** | [nadia-profiler](https://github.com/betosalvestrini/nadia-profiler) | Host hardware probe (Linux/Windows), memory governor, opt-in OS tuning |
| **Layer 2 / Service 2** | [nadia-router](https://github.com/betosalvestrini/nadia-router) | Capability-aware execution scheduler & honest CPU/GPU/NPU dispatcher |
| **Layer 3 / Services 1 & 3** | [nadia-compute](https://github.com/betosalvestrini/nadia-compute) | Backend adapters (`ik_llama`/`llama.cpp`, `bitnet`, `openset`, `beebit`), prebuilt installer, backend-local speculation contracts |
| **Layer 4 / Service 4** | [nadia-memory](https://github.com/betosalvestrini/nadia-memory) | Storage-aware residency (`mmap`/`mlock`), MoE cache admission, memory reservations |
| **Layer 5 / Service 5** | [nadia-vision](https://github.com/betosalvestrini/nadia-vision) | Zero-residency `OpticalMemoryIndex`, OCR tool schema, Gate 5 evaluator |
| **Layer 6 / Service 6** | [nadia-voice](https://github.com/betosalvestrini/nadia-voice) | On-demand VAD/STT/TTS voice contracts & Gate 6 evaluator |
| **Orchestrator / Services 7-9** | [NADIA](https://github.com/betosalvestrini/NADIA) | LLM & sidecar catalogs, CLI, SSE-streaming OpenAI gateway, benchmark harness |

## Platform Support

- **Linux**: Supported (primary target for legacy/discarded hardware with `vm.swappiness=10` and `memlock unlimited` governance).
- **Windows**: Supported (hardware probing via CIM/WMI, physical disk detection, Vulkan/Intel accelerator discovery, and memory-pressure auditing).
- **macOS**: **Planned for a later release.** macOS (Apple Silicon / Metal / Accelerate) will be the focus of a follow-up milestone once the Linux and Windows foundations are complete.

## Six-Layer Architecture

1. **Layer 1 — Hardware Probe & Deterministic Memory Governor**: Detects total/available RAM tier (`4gb`, `8gb`, `16gb`, `16gb+`), channel topology & bandwidth, storage class (`NVMe` vs. `SATA SSD` vs. `HDD`), CPU physical cores & SIMD extensions (`AVX-512 VNNI/VBMI`, `AVX2`, `ARM NEON/dotprod/i8mm`), and available accelerators (`Vulkan iGPU`, `Intel SYCL/OpenVINO`, `Snapdragon NPU`). Enforces strict per-tier RAM and KV-cache budgets to avoid swap collapse.
2. **Layer 2 — Heterogeneous Chipset Dispatcher** *(Phase 3 extension)*: Routes compute-bound prefill and attention to iGPU/NPU silicon while pinning low-bit decode and MoE routing to physical CPU cores.
3. **Layer 3 — Multiplication-Free Compute & Unified Speculative Engine**: Composes `ik_llama.cpp` repacked/LUT kernels and `bitnet.cpp` / `openset-llm` ternary kernels; includes clean extension hooks for `SubTernary` unified-graph speculation.
4. **Layer 4 — Sparse Knowledge & On-Demand Expert Streamer**: Prioritizes sparse MoE models (`Qwen3 30B-A3B`, `Gemma 4 26B A4B`) with `ClassLRU` hot-expert RAM pinning and disk streaming flags, flagging slow SATA/HDD configurations before deployment.
5. **Layer 5 — Compact KV & Dynamic Optical Context Recall (On-Disk OCR Skill)**: Enforces Flash Attention with quantized KV caches (`q8_0`, `--kv8`/`--kv6`/`--kv5`) and provides `kvtc-poc` hooks plus a zero-residency `OpticalMemoryIndex` and OpenAI tool schema (`recall_archived_context`) for invoking tiny on-disk OCR workers (`Indra OCR`, `Myna OCR`, `franken_ocr`, `RapidOCR`, `PaddleOCR`) over image-archived conversations and immediately reclaiming their RAM.
6. **Layer 6 — Natural Voice Interaction Layer (On-Demand VAD, STT & TTS)**: Hardware-matched voice sidecar recommendations pairing always-on `silero-vad` with on-demand CPU-first STT (`whisper.cpp`, `Faster Whisper`, `Moonshine`, `tstt`, `VibeVoice`) and ultra-lightweight streaming TTS (`Chotu-TTS`, `Paradee`, `Piper`, `Pocket TTS`, `speech.cpp`).

## 4-16 GB Hardware Envelope

| Hardware Tier | Available Model Budget (After OS) | Example LLMs | OCR & Voice Sidecars | Target Usability Floor |
| :--- | :--- | :--- | :--- | :--- |
| **4 GB Base** | ~1.5-2.5 GB | `BitNet b1.58 2B4T` (0.4 GB), `HyMT2Sharp 1.8B`, `OxiBonsai 8B 1-bit`, `Bonsai 2 4B`, `Llama 3.2 3B Q4_K_M` | OCR: `Indra`/`Myna` (spawn & release); Voice: `silero-vad` + `tstt`/`whisper.cpp` Tiny + `Chotu-TTS`/`Piper` | 6-40+ tok/s + voice I/O + optical recall |
| **8 GB Mid-Tier** | ~4.0-5.0 GB | `Phi-4 Mini 3.8B Q4_K_M`, `Qwen 3.5 4B Q4_K_M`, `Gemma 4 E2B`, `Gemma 4 E4B` (`mmap`) | OCR: `Myna`/`franken_ocr`; Voice: `Moonshine`/`Faster Whisper` + `Paradee`/`Piper` | 15-44 tok/s (dual-channel) |
| **12-16 GB Ceiling** | ~8.0-12.0 GB | `Qwen3 8B Q4_K_M`, `DeepSeek-R1 7B Q4_K_M`, `Qwen3 30B-A3B`, `Gemma 4 26B A4B` | OCR: `RapidOCR`/`PaddleOCR`; Voice: `speech.cpp` / `Pocket TTS` / `VibeVoice` | 8-20+ tok/s on 25B-30B MoE |

## Documentation, Agent Context & Skills

- **[docs/SETUP.md](docs/SETUP.md)** — Complete setup guide (orchestrator, standalone layers, CPU/OpenCL/Hexagon NPU runtimes, live web search, troubleshooting)
- **[docs/BENCHMARKS.md](docs/BENCHMARKS.md)** — Reproducible head-to-head benchmarks vs. raw `llama.cpp` and `onnxruntime-genai`
- **[docs/PHASE1_REPORT.md](docs/PHASE1_REPORT.md)** — Phase 1 progress report, multi-tool comparison, and pre-Phase-2 improvement plan
- **[docs/PHASE1_5_REPORT.md](docs/PHASE1_5_REPORT.md)** — Phase 1.5 closure report (controlled 5-run suite, live gateway reliability, open physical 4 GB gate)
- **[docs/PHASE2_REPORT.md](docs/PHASE2_REPORT.md)** — Phase 2 comparative report (`50.79 tok/s` code, **`7.28×` real KV compression**, `BitNet` `59.0 tok/s`)
- **[docs/PHASE3_REPORT.md](docs/PHASE3_REPORT.md)** — Phase 3 MoE report (**`Qwen3-30B-A3B` `31.99 tok/s`**, `OLMoE-1B-7B` `89.97 tok/s`, live `/nadia/moe-telemetry`)
- **[docs/PHASE4_REPORT.md](docs/PHASE4_REPORT.md)** — Phase 4 multimodal report (**Gate 5 `PASS`: `10/10` OCR + `KYOTO-42`**, tiered `Parakeet TDT 0.6B v3` + zero-OOV `kokoro-onnx` voice, guardrailed assistant tools)
- **[docs/PHASE4_5_REPORT.md](docs/PHASE4_5_REPORT.md)** — Phase 4.5 **Interactive Companion UI** (**`PASSED`: `+6.14 MB` UI overhead**, `42.86 KB` offline animated Shiba Inu UI, custom mascot packs, browser voice)
- **[docs/PHASE4_6_REPORT.md](docs/PHASE4_6_REPORT.md)** — Phase 4.6 **Daily Skills, Multi-Provider Calendar Connector & Golden v2.0** (`30/30` on `gemma-4-e2b` & `qwen3-30b-a3b-q2`, `4` HOT + `27` COLD tools)
- **[docs/benchmarks/v05_tiered_ui_and_context.md](docs/benchmarks/v05_tiered_ui_and_context.md)** — **`v0.5.0` Auto-Optimal Context Sizing & 11-Model Tiered UI / Tools Benchmark** (`0` OOMs, `7/10` `5/5` QA, `-3.2 to +3.5 MB` Full vs Lite RSS Δ)
- **[docs/benchmarks/QUALITY.md](docs/benchmarks/QUALITY.md)** — Latest **12-model quality + guardrailed tool-use sweep** (`1B → 30.5B`) & Ollama/raw `llama.cpp` comparison
- **[docs/benchmarks/GOLDEN_DATASET.md](docs/benchmarks/GOLDEN_DATASET.md)** — **Golden Assistant Dataset & Hot/Cold Tool Calling** (**`81.5%–90.0%` smaller tool prompt**, `0` safety breaches)
- **[docs/benchmarks/LAYER_BASELINES.md](docs/benchmarks/LAYER_BASELINES.md)** — Per-layer baseline docs (`docs/benchmarks/layers/`) & raw JSON archive (`docs/benchmarks/results/README.md`)
- **[docs/decisions/README.md](docs/decisions/README.md)** — Architecture Decision Records (ADRs 0001–0007)
- **[AGENTS.md](AGENTS.md)** — Concise project context, engineering invariants, and quick commands for AI coding agents
- **`.agents/skills/`** — Ready-to-use agent skills (`nadia-deploy-and-run`, `nadia-benchmark-and-compare`, `nadia-embed-layers`, `nadia-troubleshoot-edge`, `nadia-daily-assistant`, `nadia-calendar-connector`, `nadia-integrations-setup`, `nadia-custom-tools-and-widgets`)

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

### 2. List deployable LLMs and multimodal sidecars tailored to your hardware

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

### 3. Install a backend, search the web, deploy, or serve (OpenAI-compatible API)

```bash
# Download latest matching prebuilt ggml-org/llama.cpp release (cpu|vulkan|opencl-adreno)
nadia backend install ik_llama --prebuilt --gpu-backend opencl-adreno
nadia backend list

# Run on Qualcomm Hexagon NPU (onnxruntime-qnn + onnxruntime-genai)
nadia run qwen2.5-1.5b-qnn --prompt "Explain memory bandwidth." --max-tokens 64

# Run with live internet search citations (--web-search)
nadia search "Snapdragon X Plus NPU TOPS"
nadia run qwen2.5-1.5b-qnn --web-search --prompt "What is the Snapdragon X Plus NPU rated in TOPS?"

nadia deploy llama-3.2-1b-q4 --dry-run
nadia serve llama-3.2-1b-q4 --web-search --host 127.0.0.1 --port 8080
```

## Measured Benchmarks (Snapdragon X Plus X1P42100, 15.6 GB RAM, ~4 GB Free)

| Model | Backend / Silicon | Disk / RSS | Prompt Eval | Decode |
| :--- | :--- | ---: | ---: | ---: |
| `llama-3.2-3b-q4` | `llama.cpp` CPU (`-t 8`, `-np 1 --no-repack`) | 1.88 GB / 3.90 GB | 15.60 tok/s | 0.66 tok/s |
| `llama-3.2-1b-q4` | `llama.cpp` CPU (`-t 4`) | 0.75 GB | 54.03 tok/s | 11.37 tok/s |
| `qwen2.5-1.5b-q4` | `llama.cpp` CPU (`-t 4`) | 1.04 GB | 62.56 tok/s | 12.64 tok/s |
| `qwen2.5-1.5b-q4` | `llama.cpp` OpenCL Adreno X1-45 GPU (`-ngl 99`) | 1.04 GB | **233.21 tok/s** | **12.78 tok/s** |
| `qwen2.5-1.5b-qnn` | Qualcomm Hexagon NPU (`QNN HTP`, `onnxruntime-genai`) | 1.40 GB / 1.92 GB | **107.19-212.55 tok/s** | **13.94-24.64 tok/s** |
| `llama-3.2-1b-q4` | `llama.cpp` OpenCL Adreno X1-45 GPU (`-ngl 99`) | 0.75 GB | **331.71 tok/s** | **30.40 tok/s** |

*Note: On Qualcomm Adreno X1-45 Windows drivers, `llama-bench` OpenCL succeeded cleanly while Vulkan hung during shader init.*

### 4. Audit OS memory tuning, manage backends, and benchmark

```bash
nadia tune --check
nadia backend list
nadia backend register ik_llama /path/to/llama-server
nadia bench llama-3.2-3b-q4 --url http://127.0.0.1:8080 --duration-min 1
```

## Five-Phase Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md) for the complete milestone checklist and six falsifiability gates:

- **Phase 1 (Implemented — Stabilization Open)**: Hardware probe & memory governor (Linux + Windows), hardware-aware LLM & multimodal sidecar catalogs, `OpticalMemoryIndex` disk index & tool schema, native backend manager (`ik_llama.cpp`, `bitnet.cpp`, `openset-llm`, `beebit`), deployment planner, OpenAI-compatible gateway (`/v1/*`, `/nadia/*`), and 6-gate benchmark evaluators. Real-engine launch fixes from the code review are tracked in [docs/reviews/README.md](docs/reviews/README.md).
- **Phase 1.5 (Current)**: Zero-config `nadia setup`, prompt prefix caching (`--cache-prompt` / capped `-cram`), adaptive `--repack`, QNN SSE streaming + lock, live `--optical-recall` gateway/CLI wiring, and independent per-size benchmark profiles (`docs/benchmarks/{1b,1.5b,3b,8b}.md`).
- **Phase 2 (Scaffolded)**: `SubTernary` unified-graph speculative decoding & `kvtc-poc` 5-20x KV session compression.
- **Phase 3 (Scaffolded)**: `ToRc` / `OpenVINO` heterogeneous NPU/iGPU prefill offload and live MoE hot-expert cache telemetry.
- **Phase 4 (Scaffolded)**: Live image-archived context renderer, zero-residency OCR worker invocation, and `silero-vad` + STT/TTS voice loop.
- **Phase 4.5 (`PASSED`)**: **Interactive Companion UI — Animated Customizable Mascot** (`Mochi` & `Latte` pixel-art Shiba Inu, 6 reactive states, custom sprite packs, browser voice, `+6.14 MB` overhead).
- **Phase 4.6 (`PASSED`)**: **Daily Skills, Multi-Provider Calendar Connector & Golden v2.0** (`local`/`ics`/`google`/`caldav`, `manage_checklist`, `convert_timezone`, `split_bill`, `morning_briefing`, `search_personal_memory`).
- **Phase 4.7 (`PASSED — v0.5.0`)**: **Self-Hosted Household Workspace, Tiered UI & Writable Calendars** — Offline multi-view UI (`Auto | Lite | Full` hardware tiering), Google Calendar `Month`/`Week`/`Day`/`Schedule` UI, in-browser Google OAuth wizard + live `Allow Connected Calendar Writes` toggle, smart dense **Auto-Sorting Widget Grid** with drag-and-drop reordering and selective vertical resizing, resizable/draggable floating Notes & Tasks editor, `save_recipe` structured recipes, smart fuzzy edit/merge with delete-only verification, Context Window Meter/Optimizer + `nadia-vision` auto-compact, and mic silence auto-send.
- **Phase 5 (Planned)**: Home Assistant smart home connector, LAN/mDNS self-hosted service discovery, dedicated Recipes Hub, and Household Budgeting tracker.
- **Phase 6 (Planned)**: `Cascadia` LAN peer-pooling across multiple 4-8 GB nodes and optional `Model Forge` (`--estimate-imatrix`, `BitDistiller`, `EfficientQAT`).
- **macOS Milestone (Planned)**: Apple Silicon / Metal / Accelerate probing and native backend builds.

## Reference Specifications & Upstream Ecosystem

- [docs/NADIA_HYPOTHESIS.md](docs/NADIA_HYPOTHESIS.md) — Updated hypothesis with Optical Recall & Voice I/O
- [docs/IMPLEMENTATION_SPEC.md](docs/IMPLEMENTATION_SPEC.md) — Engineering implementation specification
- [docs/reviews/README.md](docs/reviews/README.md) — External reviews & prioritized action tracker
- [docs/reviews/SERVICE_ARCHITECTURE_REVIEW.md](docs/reviews/SERVICE_ARCHITECTURE_REVIEW.md) — Service-Oriented Architecture Review
- [docs/reviews/FINDINGS_AND_SUGGESTIONS.md](docs/reviews/FINDINGS_AND_SUGGESTIONS.md) — Code & Design Findings and Suggestions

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

### Dynamic Optical Recall (OCR) & Voice Interaction (VAD / STT / TTS)

| Role | Upstream Repositories |
| :--- | :--- |
| On-Disk OCR Recall | [Indra OCR](https://github.com/datalab-to/indra), [Myna OCR](https://github.com/BevinV/myna-ocr), [franken_ocr](https://github.com/Dicklesworthstone/franken_ocr), [RapidOCR](https://github.com/RapidAI/RapidOCR), [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) |
| Voice Activity Detection | [silero-vad](https://github.com/snakers4/silero-vad) |
| Speech-to-Text (STT) | [whisper.cpp](https://github.com/ggml-org/whisper.cpp), [Faster Whisper](https://github.com/SYSTRAN/faster-whisper), [Moonshine](https://github.com/moonshine-ai/moonshine), [tstt](https://github.com/spelabs-ai/tstt), [VibeVoice](https://github.com/microsoft/VibeVoice) |
| Text-to-Speech (TTS) & Suites | [Chotu-TTS](https://github.com/zhu-j-faceonlive/Chotu-TTS), [Paradee](https://github.com/sahilmahendrakar/paradee), [Piper TTS](https://github.com/OHF-Voice/piper1-gpl), [Pocket TTS](https://github.com/kyutai-labs/pocket-tts), [speech.cpp](https://github.com/nyosegawa/speech.cpp), [Pipecat](https://github.com/pipecat-ai/pipecat) |

## License

MIT License — see [LICENSE](LICENSE).
