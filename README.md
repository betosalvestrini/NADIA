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
- **All-in-one local toolkit:** Local Docs RAG (`SQLite FTS5`), `--mmproj` vision / transient OCR fallback, tiered voice (male/female voices), Autonomous Persona Agents (background tasks, live `30s` scheduler, rendered Markdown reports & on-demand PDF export), 5-Step Guided Setup Wizard (`llm_only` vs `with_services` RAM reserve + live Context & Anti-Hallucination shootout), separate Server/Client OS packages, **Qwen 4 / Qwen 3.8 / Gemma 4 / LFM3 / Granite 4.2 / Ministral 3 / gpt-oss / GLM-4.7-Flash** model catalog, MCP client/server, guided Docker Compose stacks, Calendar, Home Assistant, Recipes, Budget, FIM `/v1/completions`, `.nadia-pack`, and encrypted backups.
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
  <sub>10 core animated 28×28 pixel-art mascots, fitted accessories &amp; 7 themes — drop custom packs in <code>~/.nadia/mascots/</code>.</sub>
</p>

<p align="center">
  <img src="assets/specialist_mascots_showcase.png" alt="N.A.D.I.A. Phase 23 — 17 On-Demand Specialist Pixel-Art Mascots" width="820" /><br/>
  <sub>17 opt-in Phase 23 specialist agents &amp; bespoke 28×28 pixel-art mascots (<code>0 MB</code> idle until enabled in the Agents tab or chat).</sub>
</p>

<details>
<summary><strong>Explore more panels, modals &amp; themes (13 screenshots)</strong></summary>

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

| First-Run 5-Step Guided Setup Wizard (`?welcome=1`) | Mobile Chat (`390×844`) &amp; Themes |
| :---: | :---: |
| <img src="assets/setup_step1_workload.png" alt="Step 1: Workload and RAM Reserve" width="225" /> <img src="assets/setup_step2_agents.png" alt="Step 2: Suggested Specialist Agents" width="225" /> | <img src="assets/ui_mobile_chat.png" alt="Mobile Responsive Workspace" width="180" /> <img src="assets/accessories_showcase.png" alt="Mascot Accessories Showcase" width="135" /> <img src="assets/themes_showcase.png" alt="UI Theme Palettes Showcase" width="135" /> |
| *5-step wizard: Workload RAM reserve, pre-selected specialists, live context/hallucination shootout, run mode, and mascot/theme/model picker.* | *Dock auto-hides on small screens, plus fitted accessories &amp; 7 color themes.* |

| Setup Steps 3–5: Benchmarks, Run Mode &amp; Model Picker |
| :---: |
| <img src="assets/setup_step3_benchmarks.png" alt="Step 3: Live Context and Anti-Hallucination Shootout" width="290" /> <img src="assets/setup_step4_run_mode.png" alt="Step 4: Run Mode Selector" width="290" /> <img src="assets/setup_step5_model_look.png" alt="Step 5: Model, Mascot and Theme" width="290" /> |
| *Live hardware shootout crowns the `★ Recommended` model alongside 5 run modes (`Full Simple`, `Full Pro`, `Lite`, `Serve-Only`, `Headless`).* |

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

More everyday commands: `nadia probe`, `nadia models list`, `nadia docs add <file>`, `nadia memory list`, `nadia agents catalog`, `nadia agents install cooking-expert`, `nadia docker catalog`, `nadia mcp serve`, `nadia frontier status`, `nadia frontier golden-v3`, `nadia apps status`, `nadia installer status`, `nadia installer rescue-plan`, `nadia doctor`, `nadia backup export out.nbak`, `nadia eval`.

## Measured Performance (`v2.0.0` — Snapdragon X Plus, `15.6 GiB` RAM)

Fresh sweep across the **`6/6` locally retained runnable models** after Tier-B disk cleanup ([`v2.0.0` JSON](docs/benchmarks/results/snapdragon_x_plus_v200_all_models.json) · [`v2.0.0` Phase 27 Setup Shootout](docs/benchmarks/results/snapdragon_x_plus_phase27_setup_shootout.json) · [`v1.9.3` 13-model archive](docs/benchmarks/results/snapdragon_x_plus_v193_all_models.json)):

| Model | Auto Ctx / KV | Headless | Lite UI | Full UI | QA | Cold After Unload |
| :--- | :---: | ---: | ---: | ---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `16K / q4_0` | **`54.27`** | **`60.85`** | **`55.98`** | `4/5` | `0` |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | **`60.88`** | **`56.36`** | **`56.74`** | `4/5` | `0` |
| **`qwen3.5-2b-mtp-q4`** | `4K / q4_0` | **`16.53`** | **`17.03`** | **`16.91`** | **`5/5`** | `0` |
| **`gemma-4-e2b`** | `16K / q4_0` | **`45.09`** | **`40.75`** | **`42.07`** | **`5/5`** | `0` |
| **`gemma-4-e4b`** | `8K / q4_0` | **`25.04`** | **`22.30`** | **`22.49`** | **`5/5`** | `0` |
| **`ajax-9b-q4`** *(LoRA + MTP)* | `4K / q4_0` | **`12.14`** | **`13.33`** | **`13.68`** | **`5/5`** | `0` |

*`6/6` locally retained models OK, **`28/30` (`93.3%`) live QA**, `cold_loaded_after_unload == 0` across all 6. Earlier **`v1.9.3`** 13-model sweep: `13/13` OK, `59/65` (`90.8%`) live QA, `llama-3.2-1b-q4` `80.07 tok/s`, `olmoe-1b-7b-q4` `86.66 tok/s`, `gemma-4-26b-a4b-q2` `20.82 tok/s`.*

### Linux x86_64 (`v1.9.2` — AMD Ryzen 5 8600G, AVX-512, `13.25 GiB` RAM, Fedora 45)

Controlled **exact-timing 5-mode comparison** across **11/14 GGUFs** ([`run_linux_exact_compare.py`](benchmarks/run_linux_exact_compare.py) · [`v1.9.2` exact JSON](docs/benchmarks/results/linux_ryzen5_8600g_v192_exact_all_modes.json) · [Phase 25 proof JSON](docs/benchmarks/results/linux_ryzen5_8600g_phase25_proof.json)):

| Model | Raw `llama.cpp` *(RSS)* | Headless *(RSS)* | Serve-Only | Lite UI | Full UI | vs. Raw *(H)* |
| :--- | :---: | :---: | ---: | ---: | ---: | :---: |
| **`llama-3.2-1b-q4`** | `46.05` (`5.29 GiB`) | **`45.45`** (`2.49 GiB`) | `43.09` | `43.20` | `43.10` | `-1.3%` |
| **`qwen2.5-1.5b-q4`** | `37.05` (`2.53 GiB`) | **`37.25`** (`2.26 GiB`) | `36.28` | `34.75` | `36.33` | **`+0.5%`** |
| **`deepseek-r1-1.5b-q4`**† | `36.42` (`4.82 GiB`) | **`36.81`** (`3.60 GiB`) | `36.11` | `36.50` | `36.45` | **`+1.1%`** |
| **`qwen3.5-2b-mtp-q4`**† | `26.52` (`5.00 GiB`) | **`26.68`** (`2.12 GiB`) | `26.41` | `26.41` | `26.37` | **`+0.6%`** |
| **`llama-3.2-3b-q4`** | *timeout* | **`18.28`** (`7.09 GiB`) | `17.38` | `17.44` | `17.46` | *No stall* |
| **`gemma-3-4b-q4`** | `14.55` (`6.49 GiB`) | **`14.43`** (`4.33 GiB`) | `14.04` | `14.00` | `14.01` | `-0.8%` |
| **`qwen3-4b-q4`**† | `14.84` (`9.18 GiB`) | **`14.77`** (`5.40 GiB`) | `13.82` | `13.79` | `13.83` | `-0.5%` |
| **`gemma-4-e2b`**† | `23.02` (`3.67 GiB`) | **`23.14`** (`2.80 GiB`) | `21.75` | `21.79` | `21.80` | **`+0.5%`** *(RSS `-34.7%` vs `v1.9.1`)* |
| **`olmoe-1b-7b-q4`** *(MoE)* | `48.52` (`6.83 GiB`) | **`47.98`** (`7.42 GiB`) | `45.36` | `45.72` | `44.89` | `-1.1%` |
| **`gemma-4-e4b`**† | `11.54` (`7.23 GiB`) | **`11.89`** (`3.10 GiB`) | `11.61` | `11.63` | `11.65` | **`+3.0%`** *(RSS `-54.5%` vs `v1.9.1`)* |
| **`qwen3-8b-q4`**† | `8.03` (`9.27 GiB`) | **`8.16`** (`4.78 GiB`) | `7.90` | `7.90` | `7.91` | **`+1.6%`** |

*Exact `llama-server` `timings.predicted_per_second` (`1` warmup + `2` measured runs, `11/11` runnable GGUFs OK, `0` errors; `3` skipped: `qwen2.5-1.5b-qnn` NPU-only, `gemma-4-26b-a4b-q2` & `qwen3-30b-a3b-q2` exceed RAM budget with Docker running; Ollama not installed on host). †Raw `llama-server` passed `--reasoning-budget 0` for fair apples-to-apples speed comparison (without it, raw emitted `0` visible `content` chars and spent all 80 tokens on hidden `reasoning_content`). **`Serve-Only` / `Lite UI` / `Full UI` are within `±0.25 tok/s` of each other**, while N.A.D.I.A. cuts RSS **`-36.8%` to `-57.6%`** on dense `1B–8B` models and validates `-t 6` on Zen 4 AVX-512 (SMT `-t 12` dropped `1B` by `-6.9%` and `OLMoE` by `-21.0%` vs `-t 6`).*

**Phase 25 Linux edge optimizations (`nadia-profiler v0.5.3` + `nadia-compute v0.5.6`, [proof JSON](docs/benchmarks/results/linux_ryzen5_8600g_phase25_proof.json)):** `--lazy-mode on` + `-t 6 -tb 12` + `RLIMIT_MEMLOCK` guard cut `gemma-4-e2b` RSS **`4.279 → 2.807 GiB` (`-34.4%`)** at `19.99 → 19.98 tok/s` and `gemma-4-e4b` RSS **`4.047 → 3.119 GiB` (`-22.9%`)** at **`10.86 → 11.03 tok/s` (`+1.6%`)**, with zero failed `mlock` warnings and new `cpu governor` / `zram` audits in `nadia tune --check`.

#### AMD Radeon 760M Vulkan iGPU & AMD XDNA NPU (`--offload igpu` / `mixed`, [JSON](docs/benchmarks/results/linux_ryzen5_8600g_v191_cpu_vs_vulkan.json))
With `vulkan-loader` + `mesa-vulkan-drivers` and `nadia backend install ik_llama --prebuilt --gpu-backend vulkan` (`llama-b13858-bin-ubuntu-vulkan-x64.tar.gz`, **`Vulkan0: AMD Radeon 760M Graphics (RADV PHOENIX)`**), comparing against the **real pure-CPU AVX-512 binary** (`ik_llama/llama-server`, post-`nadia-compute v0.5.4`) confirms **pure CPU wins `11/11` prefill** (`gemma-4-e2b` **`87.28` vs `81.06 tok/s`**, `qwen3.5-2b-mtp-q4` **`76.10` vs `74.56 tok/s`**, `olmoe-1b-7b-q4` **`47.42` vs `33.30 tok/s`**) and **`10/11` decode** (`llama-3.2-1b-q4` `45.47` vs `43.72`, `qwen3-4b-q4` `14.75` vs `13.34`, `qwen3-8b-q4` `8.20` vs `7.49`, sparse MoE `olmoe-1b-7b-q4` **`48.56` vs `36.97 tok/s`, `+31.4%`**) — validating `nadia-router`'s default `auto → cpu` policy on shared-RAM APUs. Opt-in `--offload igpu` wins decode only on **`gemma-4-e2b` (`23.75` vs `22.71 tok/s`, `+4.6%`)**. *(Note: `linux_ryzen5_8600g_v191_cpu_vs_vulkan.json`'s own `cpu` column was recorded pre-`v0.5.4` using the Vulkan binary with `-ngl 0`; pure-CPU baselines above are from `linux_ryzen5_8600g_v191_post_vulkan_exact_all_modes.json`.)* **AMD XDNA NPU:** `nadia-profiler v0.5.2` distinguishes **XDNA 1 (`1022:1502`, Phoenix/8600G — detected honestly, unsupported by Linux FastFlowLM/Lemonade LLM runtimes, falls back to CPU)** from **XDNA 2 (`1022:17f0`, Strix/Krackan/Halo — `FastFlowLmAdapter` / `flm` implemented in `nadia-compute v0.5.5`, HW verification pending)**.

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
- **Shipped (`v1.9.3`):** Phases **1–5, 7, Pre-8, 8–25** + **Ajax 9B (`ajax-9b-q4`/`q8`) with companion `--lora` auto-download**, **hardware-gated `AjaxToolRouter`**, **chat-callable builder COLD tools** (`create_custom_tool`, `configure_dashboard_widget`, `create_connector_draft`) + **persona agent `<tool_call>` prompting**, **UI Connectors & Drafts auto-refresh**, and **`--load-mode none` + repack + auto `draft-mtp`** (**`ajax-9b-q4` `+50.0%` gateway speed / `-4.08 GiB` vs. mmap repack**). Companion releases: **`nadia-profiler v0.5.3`**, **`nadia-compute v0.5.8`**. Phase 6 & macOS layers implemented (`HW validation pending`).
- **Next:** Real-world community dogfooding, physical-HW acceptance runs (`4 GB` Linux 30-min soak, `>= 32 GB` pool, LAN peering, Apple Silicon), and native desktop/mobile/installer binaries (when build-host disk space is ready).

- **Documentation & Community:** **[docs/README.md](docs/README.md)** · **[Honest Evaluation Report](docs/HONEST_EVALUATION_REPORT.md)** · **[QA Guide](docs/QA_GUIDE.md)** · **[Contributing](CONTRIBUTING.md)** · **[Security](SECURITY.md)** · **[Code of Conduct](CODE_OF_CONDUCT.md)**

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
- **[SETUP.md](docs/SETUP.md)** · **[QA_GUIDE.md](docs/QA_GUIDE.md)** · **[BENCHMARKS.md](docs/BENCHMARKS.md)** · **[PERFORMANCE_ARCHITECTURE.md](docs/PERFORMANCE_ARCHITECTURE.md)** · **[ROADMAP.md](docs/ROADMAP.md)** · **[PHASES_16_TO_20_PLAN.md](docs/PHASES_16_TO_20_PLAN.md)** · **[AGENTS.md](AGENTS.md)** · **[QUALITY.md](docs/benchmarks/QUALITY.md)** · **[Archive](docs/archive/README.md)**
- MIT License — see [LICENSE](LICENSE).
