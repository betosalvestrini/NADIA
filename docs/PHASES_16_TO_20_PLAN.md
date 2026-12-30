# N.A.D.I.A. Phases 16–20 Plan (`v1.1.0 → v1.5.0`)

> **Completed Blueprint:** Phases 16–23 are shipped (`v1.2.0 → v1.7.0`). For current status (`v1.9.0`) and open physical-hardware items, see **[ROADMAP.md](ROADMAP.md)**, **[HONEST_EVALUATION_REPORT.md](HONEST_EVALUATION_REPORT.md)**, and **[docs/README.md](README.md)**.

Approved roadmap expanding N.A.D.I.A. into a **self-learning, serve-only-capable, modern, cross-device, one-click installable local AI companion** designed to rescue old `4–16 GB` hardware from e-waste while keeping runtime overhead near zero.

## Locked Decisions & Non-Negotiable Principles

| Decision | Choice |
| :--- | :--- |
| **Execution Order** | **Phase 16 → Phase 17 → Phase 18 → Phase 19 → Phase 20** |
| **Adaptive Learning Default** | **`ask` ("Ask First")** by default; selectable during initial setup AND in Settings to **`ask \| auto \| off`** |
| **Desktop App (Phase 19A)** | **Tauri v2** (Rust + OS WebView2/WebKitGTK, `~35–60 MB` RAM, tray + global `Ctrl+Space` floating Mochi window, zero bundled Chromium) |
| **Mobile App (Phase 19B)** | **Capacitor + shared Modern Cozy UI + native Android plugins** (Android-first `~8–12 MB` APK, iOS-ready, 100% mascot/theme/UX parity across devices) |
| **Zero Hidden Telemetry** | **Strict transparency invariant**: zero cloud telemetry ever. Optional local feedback capture, adaptive Hot/Cold tool promotion, and idle consolidation all default to **`False`**, are asked explicitly during initial setup with plain-English disclosure, and can be toggled or cleared anytime in Settings. |
| **Interactive Agent UI** | **N.A.D.I.A. A2UI Protocol (`a2ui/v1`)** — declarative JSON flat-surface spec inspired by Google's A2UI (strict allowlist: `card`, `column`, `row`, `text`, `badge`, `button`, `choice_group`, `toggle`, `text_input`, `key_value`, `divider`, `progress`; **zero raw HTML/JS execution**), rendered identically on Web, Tauri Desktop, Floating Mochi Window, and Capacitor Android/iOS via `POST /nadia/ui/a2ui/action`. |

---

## Phase Overview

### Phase 16 — Adaptive Personalization, Hot/Cold Web Cache & Offline Handbook (`v1.1.0`)
- **16A. Adaptive User Memory & Corrections (`src/nadia/memory_learn/`):**
  - **Core User Card (`<= 500 chars`):** stable profile kept inside the *invariant* static system prompt prefix so `llama-server` preserves its KV prefix cache (`-41% to -62%` Turn-2 TTFT).
  - **Episodic Fact, Preference & Procedure Store (`SQLite FTS5`):** `0 MB` idle RAM, hard cap `500` active memories per profile with TTL expiry & hit/recency decay; top 2–3 snippets inject right before the last user message.
  - **Deterministic Correction Rules (`< 1 ms`):** entity aliases, tool defaults, and formatting rules applied before tool routing/LLM inference.
  - **Opt-In Local Feedback & Adaptive Tool Promotion:** strictly `False` by default, local-only (`local_feedback.jsonl` + usage counters).
  - **Opt-In Idle Sleep Consolidation:** gated by `allow_idle_consolidation=True` AND `nadia-profiler` `read_power_thermal()` (AC power + `< 75 °C`).
- **16B. Hot & Cold Online Knowledge Cache (`src/nadia/tools/web_knowledge_cache.py`):**
  - **Hot:** in-memory `OrderedDict` LRU (`32` entries, `< 1 MB`).
  - **Cold:** persistent `SQLite FTS5` (`web_knowledge.sqlite3`, `0 MB` idle RAM, `20 MiB` cap) with freshness TTLs (`volatile`: `15 min`, `semi_fresh`: `7 days`, `evergreen`: `90 days`) and automatic **offline fallback**.
- **16C. Built-In Offline N.A.D.I.A. Handbook (`src/nadia/knowledge/`):**
  - Bundled Markdown handbook indexed into version-hashed `SQLite FTS5` (`0 MB` idle RAM) so Mochi explains every feature, setup flow, and troubleshooting step **100% offline** (`ask_nadia_handbook`).

### Phase 17 — True `Serve-Only` Appliance Mode & QR Pairing (`v1.2.0`)
- `nadia serve <model> --serve-only`: skips UI routes, widget polling, and sidecar preloads so `100%` of RAM goes to the model + tools.
- `X-NADIA-Client-Caps` negotiation (`stt=device,tts=device,ui=remote,ocr=device`).
- 5-second QR pairing (`/nadia/pair/qr`, `nadia pair`) + lightweight `_nadia._tcp.local.` mDNS LAN discovery beacon + `GET /nadia/node/info`.

### Phase 18 — Modern Cozy UI Overhaul & Non-Technical UX (`v1.3.0`)
- Warm dark espresso + pumpkin-spice amber bento design system (preserving all 10 mascots & 7 themes, pure vanilla zero-CDN HTML/CSS/JS).
- **`Simple` (default) vs. `Pro`** segmented toggle hiding technical jargon (`ik_llama`, `Ctx`, `OCR`, raw audit, MCP JSON) until `Pro` is enabled.
- Inline conversational **`nadia_actions`** setup cards inside chat bubbles and upgraded Floating Mochi Helper.

### Phase 19 — Lightweight Native Desktop App & Android-First Mobile Companion (`v1.4.0` — *Scaffolds, Bridge, CORS, Bootstrap & Sync Implemented; Native Builds Pending Toolchain*)
- **19A. Tauri v2 Desktop App (`apps/desktop/`):** system tray, global `Ctrl+Space` floating Mochi Quick-Ask window, OS notifications, dual local/remote Serve-Only switcher.
- **19B. Capacitor Android-First Companion (`apps/mobile/`):** QR pairing, on-device SpeechRecognizer/TTS offload, Smart Home/Tasks bottom nav, Offline Cache toggle, and Android Home Screen widget (iOS-ready).
- **Shared Bridge & Validation (`src/nadia/apps/`, `nadia apps status|sync|validate`, `ui_client_bridge.js`, `GET /nadia/client/bootstrap`):** DOM-safe text rendering, `CORSMiddleware`, and `15/15` automated workspace checks. *(Native `.exe`/`.AppImage`/`.apk` compilation requires Rust, Node.js, and Android SDK on the build host.)*

### Phase 20 — One-Click Non-Technical Installers & Old-Hardware Rescue (`v1.5.0` — *Wizard, Scripts, CLI & Direct Docker Run Implemented; Binary Builds Pending Toolchain*)
- Zero-CLI visual first-run wizard (`#onboardingModal`, `?welcome=1`, `GET /nadia/ui/onboarding/plan`, `POST /nadia/ui/onboarding/complete`).
- Windows `install-windows.ps1` (PS 5.1 safe) + `nadia_setup.iss` (`NadiaSetup.exe` Inno Setup 6 spec).
- Linux `install-appliance.sh` (`systemd`, `vm.swappiness=10`, pairing QR on boot) + `build-appimage.sh` + `build-deb.sh` + `nadia installer status|validate|rescue-plan`.
- Direct confirmation-gated **`Run App` / `Deploy (Up)` / `Down`** buttons on Docker catalog cards (`auto_draft=True`).

### Phase 21 — Comprehensive Multi-Mode QA Guide & Manual Verification Playbook (*Implemented — [`docs/QA_GUIDE.md`](QA_GUIDE.md)*)
- Create `docs/QA_GUIDE.md` with step-by-step manual/real-world test scripts and pass/fail checklists covering:
  - **Every deployment mode:** All-in-One Desktop, Lite 4 GB UI, Full 8–16 GB UI, `--serve-only` Headless Appliance, Tauri v2 Desktop App (tray + `Ctrl+Space` floating Mochi), Android/iOS Companion App, Multi-Model Pool (`>= 32 GB`), and Cascadia LAN Peer-Pooling.
  - **Every feature:** Chat, Hot/Cold Tools, FTS5 RAG, Vision (`--mmproj` & OCR fallback), Voice (4/8/16 GB tiers, wake word, barge-in), Persona Agents & `@handoff`, Schedules, MCP Client/Server, Docker Ops & Safe Exposure Guide, Calendar/HA/Recipes/Budget/Connectors, Adaptive Memory (`Ask First`/`Auto`/`Off`, Core Card, aliases & transparency toggles), `a2ui/v1` interactive cards, Hot/Cold Web Cache (online + disconnected offline test), Offline Handbook, QR Pairing & `X-NADIA-Client-Caps`, Privacy/Profiles/PII Redactor/Encrypted Backup, Hibernate/Governor/Doctor, FIM/Packs/Eval, and One-Click Installers.

### Phase 22 — Research & Engineering: Frontier-Grade Small Models & Overcoming Context Drift (`v1.6.0` — *Implemented & Live-Verified*)
- **Goal:** Research & apply practical scaffolding/tools so `1B–4B` local models deliver a **ChatGPT/Claude/Gemini-like day-to-day user experience** without adding permanent RAM overhead *(obviously not matching frontier cloud models' raw IQ or world knowledge)*.
- **Overcoming Small Context Windows & Context Drift:**
  - **Hierarchical Rolling Memory:** `Working Buffer` (recent turns) + `Pinned Anchor Facts` (active goal, constraints, file paths) + `Episode Summaries` + `nadia-vision` Optical PNG Archive so `4K–8K` contexts never lose earlier requirements.
  - **Drift-Guard & Attention-Sink Anchoring:** pair `NKV2`/`KVT2` sink-token retention with compact constraint re-anchoring right before the user turn (preserving `llama-server`'s KV prefix cache).
  - **Extractive Sub-Context Pre-Filtering:** BM25 sentence windowing and JSON field projection before prompt assembly so small models only see relevant evidence.
- **Approaching Frontier Quality in a Small Footprint:**
  - **Grammar-Constrained Decoding (`GBNF` / JSON Schema):** guarantee 100% syntactically valid `<tool_call>`, JSON, and `a2ui/v1` outputs on `1B–3B` models.
  - **Opt-In 2-Pass Self-Verification / Reflection Loop:** fast critique-and-fix pass strictly for coding, math, and multi-step reasoning.
  - **Deterministic Multi-Source Citation & Cross-Check Engine:** scores agreement, contradictions, and missing primary sources across independent hits (also powering Phase 23.3's Journalist & Fact-Check agent).
  - **Task-Matched 1–2 Shot Micro-Exemplars + Opt-In `imatrix` Calibration (`Model Forge`, Phase 6C) + Golden Dataset v3 (`30–50` multi-turn drift & reasoning tests).**

### Phase 23 — On-Demand Pre-Built Persona Agents & Matching `28×28` Pixel-Art Mascots (`v1.7.0`)
- **Strict Zero-Bloat Guarantee:** Every pre-built agent is **OFF / unloaded by default (`0 MB` idle RAM)** and enabled **only** when the user asks in chat or toggles it on in the **Agents** tab. Each ships as a `~1–2 KB` declarative manifest paired with its own bespoke `28×28` 6-state pixel-art mascot matching N.A.D.I.A.'s exact sprite style.
- **Phase 23.1 — N.A.D.I.A. Core & Platform Specialists (Shiba Family):**
  - **N.A.D.I.A. Developer Expert** *(connectors, custom tools, widgets, `.nadia-pack`)* → Cyber/Cobalt Shiba Inu (`shiba-dev`)
  - **N.A.D.I.A. Support Expert** *(offline handbook, `nadia doctor`, setup concierge, tuning)* → Cream/Mint Helper Shiba Inu (`shiba-support`)
- **Phase 23.2 — DevOps, Containers & Infrastructure Specialists:**
  - **Docker Expert** → Blue Pixel Whale (`whale-docker`)
  - **Podman Expert** *(rootless containers & quadlets)* → Rootless Pixel Mole (`mole-podman`)
  - **Kubernetes Expert** → Pixel Octopus (`octopus-k8s`)
  - **Networking Expert** *(DNS, VLANs, firewalls, reverse proxies, Tailscale/WireGuard)* → Pixel Carrier Pigeon (`pigeon-net`)
- **Phase 23.3 — Research & Verification Specialists:**
  - **Research Expert** *(deep synthesis across local docs + Hot/Cold web cache)* → Detective Pixel Fox (`fox-research`)
  - **Journalist & Fact-Check Expert** *(cross-checks news across multiple independent sources; flags contradictions, missing primary sources, or misleading/false claims with citations)* → Press Pixel Raven (`raven-press`)
- **Phase 23.4 — Learning & Teaching Specialists (Owl Family):**
  - **Coding Teacher** *(step-by-step exercises, Socratic hints, code reviews)* → Barn Owl with Code Glasses (`owl-code`)
  - **Tech Teacher** *(plain-English tech explanations for non-technical users, zero jargon)* → Snowy White Owl (`owl-tech`)
  - **Teaching Assistant** *(study plans, `a2ui/v1` interactive quizzes, flashcards)* → Baby Tawny Owlet (`owl-ta`)
- **Phase 23.5 — Everyday Life, Cooking & Helpful Household Specialists:**
  - **Cooking & Meal-Planning Expert** *(dietary restrictions, allergies, weight/macro goals, likes/dislikes stored in Phase 16A memory, recipe scaling & shopping-list sync)* → Chef Red Panda (`redpanda-chef`)
  - **Cook Researcher (Side Agent)** *(bounded `@cook-researcher` handoff agent for substitutions, techniques & nutrition via Hot/Cold Web Cache)* → Sous-Chef Pixel Mouse (`mouse-souschef`)
  - **Home Finance & Budget Coach** *(private local Budget ledger analysis & savings goals)* → Pixel Hedgehog (`hedgehog-budget`)
  - **Smart Home Automation Architect** *(Home Assistant routines & energy schedules)* → Pixel Firefly (`firefly-home`)
  - **Privacy & Security Auditor** *(Docker exposure, LAN/Tailscale hygiene, PII redaction & backups)* → Shield Pixel Tortoise (`tortoise-shield`)
  - **Writing & Everyday Editor** *(emails, resumes, translations, tone polish offline)* → Quill Pixel Crane (`crane-writer`)
