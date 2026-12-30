# N.A.D.I.A. Phases 16–20 Plan (`v1.1.0 → v1.5.0`)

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

### Phase 19 — Lightweight Native Desktop App & Android-First Mobile Companion (`v1.4.0`)
- **19A. Tauri v2 Desktop App (`apps/desktop/`):** system tray, global `Ctrl+Space` floating Mochi Quick-Ask window, OS notifications, dual local/remote Serve-Only switcher.
- **19B. Capacitor Android-First Companion (`apps/mobile/`):** QR pairing, mDNS discovery, on-device SpeechRecognizer/TTS offload, Smart Home toggles, Memory Inspector, Offline Cache toggle, and Android Home Screen widget (iOS-ready).

### Phase 20 — One-Click Non-Technical Installers & Old-Hardware Rescue (`v1.5.0`)
- Zero-CLI visual first-run wizard (Companion / Rescue Old Laptop Serve-Only / Connect to Another N.A.D.I.A.).
- Windows `NadiaSetup.exe` (embedded Python + `nadia` + `llama-server` + Desktop App).
- Linux `.AppImage` + `.deb` + one-line `install-appliance.sh` (`systemd`, `vm.swappiness=10`, pairing QR on boot).

### Phase 21 — Comprehensive Multi-Mode QA Guide & Manual Verification Playbook (`v1.6.0`)
- Create `docs/QA_GUIDE.md` with step-by-step manual/real-world test scripts and pass/fail checklists covering:
  - **Every deployment mode:** All-in-One Desktop, Lite 4 GB UI, Full 8–16 GB UI, `--serve-only` Headless Appliance, Tauri v2 Desktop App (tray + `Ctrl+Space` floating Mochi), Android/iOS Companion App, Multi-Model Pool (`>= 32 GB`), and Cascadia LAN Peer-Pooling.
  - **Every feature:** Chat, Hot/Cold Tools, FTS5 RAG, Vision (`--mmproj` & OCR fallback), Voice (4/8/16 GB tiers, wake word, barge-in), Persona Agents & `@handoff`, Schedules, MCP Client/Server, Docker Ops & Safe Exposure Guide, Calendar/HA/Recipes/Budget/Connectors, Adaptive Memory (`Ask First`/`Auto`/`Off`, Core Card, aliases & transparency toggles), `a2ui/v1` interactive cards, Hot/Cold Web Cache (online + disconnected offline test), Offline Handbook, QR Pairing & `X-NADIA-Client-Caps`, Privacy/Profiles/PII Redactor/Encrypted Backup, Hibernate/Governor/Doctor, FIM/Packs/Eval, and One-Click Installers.
