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

More everyday commands: `nadia probe`, `nadia models list`, `nadia docs add <file>`, `nadia memory list`, `nadia agents list`, `nadia docker catalog`, `nadia mcp serve`, `nadia doctor`, `nadia backup export out.nbak`, `nadia eval`.

## Measured Performance (`v1.3.0` — Snapdragon X Plus, `15.6 GiB` RAM)

Representative snapshot from the **14-model sweep** ([full table](docs/benchmarks/v130_all_models.md) · [`v1.3.0` JSON](docs/benchmarks/results/snapdragon_x_plus_v130_all_models.json)):

| Model | Auto Ctx / KV | Raw `llama.cpp` | Headless | Lite UI | Full UI | vs. Raw *(H)* | QA |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `128K / q4_0` | `33.13` | **`71.11`** | **`76.83`** | **`79.73`** | `+114.6%` | `4/5` |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | **`63.93`** | **`61.89`** | **`61.67`** | — | `4/5` |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.27` | **`49.09`** | **`46.22`** | **`47.07`** | `+111.0%` | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.20` | **`43.24`** | **`40.61`** | **`39.85`** | `+125.2%` | **`5/5`** |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `34.68` | **`80.53`** | **`73.15`** | **`70.06`** | `+132.2%` | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `7.26` | **`29.68`** | **`27.77`** | **`22.21`** | `+308.8%` | **`5/5`** |

*`14/14` models OK, `64/70` (`91.4%`) QA (`v1.2.0` record: `67/70` = `95.7%`). **`--serve-only` vs. Full UI** ([JSON](docs/benchmarks/results/snapdragon_x_plus_v120_serve_only_compare.json)): lower gateway RSS on `14/14` models (`-3.27 MB` med / `-16.47 MB` max), parity decode (`+0.15%` med `tok/s` Δ), plus frees **`~774 MB`** local browser RAM when UI runs remotely.*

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
- **Shipped (`v1.3.0`):** Phases **1–5, 7, Pre-8, 8–18** (adaptive learning, `a2ui/v1`, Hot/Cold web cache, offline handbook, `--serve-only` & QR pairing, Modern Cozy UI). Phase 6 & macOS layers implemented (`HW validation pending`).
- **Planned:** **19** Tauri v2 Desktop & Capacitor Android-First App · **20** One-Click Rescue Installers · **21** Full Multi-Mode QA Guide · **22** Frontier-Grade Small Models & Context-Drift Research · **23 (23.1–23.5)** Opt-In Pre-Built Agents & Matching Pixel-Art Mascots.

## Documentation & License
- **[SETUP.md](docs/SETUP.md)** · **[BENCHMARKS.md](docs/BENCHMARKS.md)** · **[PERFORMANCE_ARCHITECTURE.md](docs/PERFORMANCE_ARCHITECTURE.md)** · **[ROADMAP.md](docs/ROADMAP.md)** · **[PHASES_16_TO_20_PLAN.md](docs/PHASES_16_TO_20_PLAN.md)** · **[AGENTS.md](AGENTS.md)** · **[QUALITY.md](docs/benchmarks/QUALITY.md)** · **[Archive](docs/archive/README.md)**
- MIT License — see [LICENSE](LICENSE).
