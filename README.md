<p align="center">
  <img src="assets/logo.jpg" alt="N.A.D.I.A. Pixel-Art Shiba Inu Logo" width="150" />
</p>

<h1 align="center">N.A.D.I.A.</h1>
<p align="center">
  <strong>Nano Assistant for Decentralized Intelligence and Autonomy</strong><br/>
  Private, hardware-aware local AI for <strong>4–16 GB RAM</strong> machines — fast, lightweight, and zero hidden telemetry.
</p>

N.A.D.I.A. turns everyday laptops and older PCs (Linux & Windows; macOS layer code ready) into fast, voice-capable local AI assistants. It profiles your hardware, picks the safest model & context window, composes native C++/NPU runtimes, and ships a modern zero-CDN companion UI with **Mochi** and 9 other animated pixel-art mascots.

## Why N.A.D.I.A.?
- **Fast on modest hardware:** `2.1×–4.1×` faster decode than raw `llama.cpp` defaults across 13 GGUF models, plus Qualcomm Hexagon NPU support and **`~60 MB` idle hibernate (`Free RAM`)**.
- **Modern Cozy UI + `a2ui/v1`:** Offline zero-CDN workspace with **Simple** *(default, jargon-free)* and **Pro** modes, frosted `Ctrl+K` / `Alt+Space` **Floating Mochi Concierge**, and safe declarative interactive cards (zero raw HTML/JS execution).
- **Learns privately (`Ask First` default):** Two-tier adaptive memory (`UserCoreCard` + `SQLite FTS5` preferences/aliases), Hot/Cold **Web Knowledge Cache** (answers offline), and a bundled **Offline N.A.D.I.A. Handbook**. Zero hidden telemetry.
- **Headless `--serve-only` & 5-second pairing:** Run only LLM + tools on an old 4–8 GB laptop, offload UI/voice/OCR to phones or desktops (`X-NADIA-Client-Caps`), and pair via QR code.
- **All-in-one local toolkit:** Local Docs RAG (`SQLite FTS5`), `--mmproj` vision / transient OCR fallback, tiered voice (male/female voices), Persona Agents, MCP client/server, guided Docker Compose stacks, Calendar, Home Assistant, Recipes, Budget, FIM `/v1/completions`, `.nadia-pack`, and encrypted backups.
- **Six standalone Python layers:** Embed any layer independently without installing the full orchestrator.

## Screenshots (`v1.3.0` Modern Cozy UI)

| Modern Workspace (`Simple` Mode) | Live `a2ui/v1` Guided Setup Card |
| :---: | :---: |
| <img src="assets/ui_full_workspace.png" alt="N.A.D.I.A. v1.3.0 Modern Cozy Workspace" width="460" /> | <img src="assets/ui_a2ui_concierge.png" alt="N.A.D.I.A. a2ui/v1 Guided Setup Card" width="460" /> |
| *Single glowing Mochi hero, 3 starter cards, `Simple \| Pro` toggle, bento widgets & `Mochi's Memory`.* | *Interactive zero-script `a2ui/v1` cards right inside chat (`Open`, `Enabled ✓`, `Show QR`, `Manage`).* |

| Learned Memory, Transparency & Offline Cache | 5-Second Phone / Desktop QR Pairing |
| :---: | :---: |
| <img src="assets/ui_memory_and_cache.png" alt="Mochi's Learned Memory and Offline Web Cache" width="460" /> | <img src="assets/ui_pair_qr.png" alt="N.A.D.I.A. Phone Pairing QR Modal" width="460" /> |
| *`Ask First` default, Core Card, opt-in `.pill-toggle` controls, Hot/Cold web cache & FTS5 RAG.* | *Pair Android, iOS, or Desktop thin clients over LAN/Tailscale to Full or `--serve-only` hosts.* |

<p align="center">
  <img src="assets/mascots_showcase.png" alt="N.A.D.I.A. 10 Built-In Animated Pixel-Art Mascots" width="820" /><br/>
  <sub>10 built-in 28×28 animated pixel-art mascots, fitted accessories &amp; 7 themes — drop custom packs in <code>~/.nadia/mascots/</code>.</sub>
</p>

<details>
<summary><strong>Explore more panels, modals &amp; themes (12 screenshots)</strong></summary>

<br/>

| Calendar (`Month / Week / Day / Schedule`) | Tasks, Recipes &amp; Budget Hub |
| :---: | :---: |
| <img src="assets/ui_full_calendar.png" alt="Calendar View" width="460" /> | <img src="assets/ui_full_tasks.png" alt="Tasks, Recipes and Budget Hub" width="460" /> |
| *Local, ICS, Google OAuth &amp; CalDAV calendars with live write guardrails.* | *Lightweight checklists, structured recipes &amp; household expense ledger.* |

| Persona Agents | Self-Hosted Services (Docker) |
| :---: | :---: |
| <img src="assets/ui_agents.png" alt="Persona Agents View" width="460" /> | <img src="assets/ui_docker_services.png" alt="Docker Services Monitor and Catalog" width="460" /> |
| *~1–2 KB JSON persona manifests sharing one local LLM with `@agent-id`.* | *Loopback-safe Compose drafts, container monitor &amp; exposure guides.* |

| Floating Mochi Concierge (`Ctrl+K` / `Alt+Space`) | Hot / Cold Tools (`Pro` Mode) |
| :---: | :---: |
| <img src="assets/ui_full_quickchat.png" alt="Floating Mochi Concierge Popover" width="460" /> | <img src="assets/ui_full_tools.png" alt="Hot and Cold Tools Panel" width="460" /> |
| *Quick Ask popover with `Setup`, `QR`, `Full Chat`, and voice input.* | *66 guardrailed tools split between always-ready HOT and lazy COLD.* |

| Models Cookbook (`Pro` Mode) | Settings → Integrations |
| :---: | :---: |
| <img src="assets/ui_models.png" alt="Models Cookbook Panel" width="460" /> | <img src="assets/ui_full_integrations.png" alt="Settings Integrations Modal" width="460" /> |
| *Hardware-aware catalog filtering, sorting, context sizing &amp; hot-swap.* | *Connected services, LAN scan, calendars, Google OAuth &amp; opt-in cloud APIs.* |

| Customize Companion | Mobile Chat (`390×844`) &amp; Themes |
| :---: | :---: |
| <img src="assets/ui_full_customize.png" alt="Customize Companion Modal" width="460" /> | <img src="assets/ui_mobile_chat.png" alt="Mobile Responsive Workspace" width="180" /> <img src="assets/accessories_showcase.png" alt="Mascot Accessories Showcase" width="135" /> <img src="assets/themes_showcase.png" alt="UI Theme Palettes Showcase" width="135" /> |
| *Live mascot stage, animation previews, palette swatches &amp; accessories.* | *Dock auto-hides on small screens, plus fitted accessories &amp; 7 color themes.* |

</details>

## Quickstart

```bash
pip install -e ".[dev]"

# 1. Guided interactive setup (hardware check, model, context, mascot, learning mode)
nadia setup --interactive

# 2. Serve locally with the Modern Cozy UI
nadia serve gemma-4-e2b --web-search-mode auto --host 127.0.0.1 --port 8080
nadia ui open --url http://127.0.0.1:8080

# 3. Or run headless Serve-Only mode on an old 4–8 GB laptop & pair your phone
nadia serve gemma-4-e2b --serve-only --host 0.0.0.0 --port 8080 --node-name "Living Room Laptop"
nadia pair
```

More everyday commands: `nadia probe`, `nadia models list`, `nadia docs add <file>`, `nadia memory list`, `nadia agents list`, `nadia docker catalog`, `nadia mcp serve`, `nadia apps status`, `nadia apps sync`, `nadia apps validate`, `nadia doctor`, `nadia backup export out.nbak`, `nadia eval`.

## Measured Performance (`v1.4.0` — Snapdragon X Plus, `15.6 GiB` RAM)

Representative snapshot from the **14-model sweep** ([full table](docs/benchmarks/v140_all_models.md) · [`v1.4.0` JSON](docs/benchmarks/results/snapdragon_x_plus_v140_all_models.json)):

| Model | Auto Ctx / KV | Raw `llama.cpp` *(v1.3 ref)* | Headless | Lite UI | Full UI | vs. Raw *(H)* | QA |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `128K / q4_0` | `33.13` | **`76.31`** | **`85.86`** | **`82.52`** | `+130.3%` | `4/5` |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | **`64.79`** | **`62.22`** | **`61.99`** | — | **`5/5`** |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.27` | **`52.45`** | **`48.33`** | **`50.39`** | `+125.4%` | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.20` | **`44.39`** | **`41.88`** | **`41.97`** | `+131.2%` | `4/5` |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `34.68` | **`93.20`** | **`77.14`** | **`77.37`** | `+168.7%` | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `7.26` | **`13.99`** | **`7.60`** | **`19.36`** | `+92.7%` | **`5/5`** |

*`14/14` models OK, **`67/70` (`95.7%`) live QA** (tied all-time record!). `qwen3-30b-a3b-q2` saw end-of-sweep page-cache pressure after `26B` (`v1.2.0` standalone re-check: `30.34 tok/s`). **`--serve-only` vs. Full UI** ([JSON](docs/benchmarks/results/snapdragon_x_plus_v120_serve_only_compare.json)): lower gateway RSS on `14/14` models (`-3.27 MB` med / `-16.47 MB` max), parity decode (`+0.15%` med `tok/s` Δ), plus frees **`~774 MB`** local browser RAM when UI runs remotely.*

## Six Modular Layer Packages

| Layer | Repository | Role |
| :--- | :--- | :--- |
| Layer 1 | [nadia-profiler](https://github.com/betosalvestrini/nadia-profiler) | Hardware probe, RAM-tier budget governor, battery/thermal sensors |
| Layer 2 | [nadia-router](https://github.com/betosalvestrini/nadia-router) | Capability-aware CPU/iGPU/dGPU/NPU dispatcher |
| Layer 3 | [nadia-compute](https://github.com/betosalvestrini/nadia-compute) | `llama.cpp`/`ik_llama`, QNN NPU, BitNet, `--mmproj` adapters |
| Layer 4 | [nadia-memory](https://github.com/betosalvestrini/nadia-memory) | `mmap`, MoE residency, `NKV1`/`NKV2`/`NKV3` (`zstd`) KV store |
| Layer 5 | [nadia-vision](https://github.com/betosalvestrini/nadia-vision) | Zero-residency PNG optical archive & transient OCR (`winrt`/`onnx-ppocr`) |
| Layer 6 | [nadia-voice](https://github.com/betosalvestrini/nadia-voice) | Tiered VAD/STT/TTS, male/female voices, wake word & barge-in |

## Roadmap Snapshot
- **Shipped (`v1.4.0`):** Phases **1–5, 7, Pre-8, 8–19** (adaptive learning, `a2ui/v1`, Hot/Cold web cache, offline handbook, `--serve-only` & QR pairing, Modern Cozy UI, fixed-preset responsive grid widgets & mobile layout polish, plus Phase 19 thin-client bridge, CORS, `/nadia/client/bootstrap`, Tauri v2 Desktop & Capacitor Android-First scaffolds + `nadia apps`). *(Native `.exe`/`.AppImage`/`.apk` compilation requires Rust/Node/Android SDK on build host.)* Phase 6 & macOS layers implemented (`HW validation pending`).
- **Planned:** **20** One-Click Rescue Installers · **21** Full Multi-Mode QA Guide · **22** Frontier-Grade Small Models & Context-Drift Research · **23 (23.1–23.5)** Opt-In Pre-Built Agents & Matching Pixel-Art Mascots.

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
| Agent-to-UI Protocol | [A2UI](https://a2ui.org/) *(inspired N.A.D.I.A.'s safe declarative `a2ui/v1` interactive card protocol with zero raw HTML/JS execution)* |

### Dynamic Optical Recall (OCR) & Voice Interaction (VAD / STT / TTS)

| Role | Upstream Repositories |
| :--- | :--- |
| On-Disk OCR Recall | [Indra OCR](https://github.com/datalab-to/indra), [Myna OCR](https://github.com/BevinV/myna-ocr), [franken_ocr](https://github.com/Dicklesworthstone/franken_ocr), [RapidOCR](https://github.com/RapidAI/RapidOCR), [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR) |
| Voice Activity Detection | [silero-vad](https://github.com/snakers4/silero-vad) |
| Speech-to-Text (STT) | [whisper.cpp](https://github.com/ggml-org/whisper.cpp), [Faster Whisper](https://github.com/SYSTRAN/faster-whisper), [Moonshine](https://github.com/moonshine-ai/moonshine), [tstt](https://github.com/spelabs-ai/tstt), [VibeVoice](https://github.com/microsoft/VibeVoice) |
| Text-to-Speech (TTS) & Suites | [Chotu-TTS](https://github.com/zhu-j-faceonlive/Chotu-TTS), [Paradee](https://github.com/sahilmahendrakar/paradee), [Piper TTS](https://github.com/OHF-Voice/piper1-gpl), [Pocket TTS](https://github.com/kyutai-labs/pocket-tts), [speech.cpp](https://github.com/nyosegawa/speech.cpp), [Pipecat](https://github.com/pipecat-ai/pipecat) |

## Documentation & License
- **[SETUP.md](docs/SETUP.md)** · **[BENCHMARKS.md](docs/BENCHMARKS.md)** · **[PERFORMANCE_ARCHITECTURE.md](docs/PERFORMANCE_ARCHITECTURE.md)** · **[ROADMAP.md](docs/ROADMAP.md)** · **[PHASES_16_TO_20_PLAN.md](docs/PHASES_16_TO_20_PLAN.md)** · **[AGENTS.md](AGENTS.md)** · **[QUALITY.md](docs/benchmarks/QUALITY.md)** · **[Archive](docs/archive/README.md)**
- MIT License — see [LICENSE](LICENSE).
