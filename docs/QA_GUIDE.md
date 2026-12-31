# N.A.D.I.A. Multi-Mode QA Guide & Manual Verification Playbook (`v1.9.1`)

Step-by-step manual and real-world verification scripts with pass/fail checklists for every deployment mode and feature in **N.A.D.I.A.** Always run manual QA against an **isolated temporary `NADIA_STATE_DIR`** so personal calendars, memories, and chats stay untouched.

> Related docs: [SETUP.md](SETUP.md) · [BENCHMARKS.md](BENCHMARKS.md) · [ROADMAP.md](ROADMAP.md) · [PHASES_16_TO_20_PLAN.md](PHASES_16_TO_20_PLAN.md) · [installers/README.md](../installers/README.md) · [apps/desktop/README.md](../apps/desktop/README.md) · [apps/mobile/README.md](../apps/mobile/README.md)

---

## Section 0 — Safe Isolated Environment & Pre-Flight Checks

### Windows PowerShell 5.1 (never use `&&` or `||`; chain with `;`)
```powershell
$tmp = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ("nadia_qa_" + [guid]::NewGuid().ToString("N").Substring(0,8)))
$env:NADIA_STATE_DIR = $tmp.FullName
$env:NADIA_HOME = $tmp.FullName
$env:PYTHONUTF8 = "1"

nadia probe
nadia doctor
nadia apps validate
nadia installer validate
ruff check src tests
pytest -v
```

### Linux / macOS *(macOS HW verification pending)*
```bash
export NADIA_STATE_DIR="$(mktemp -d)"
export NADIA_HOME="$NADIA_STATE_DIR"

nadia probe
nadia doctor
nadia apps validate
nadia installer validate
ruff check src tests
pytest -v
```

### Pre-Flight Checklist
- [ ] `nadia probe` reports expected CPU, RAM tier, storage class, and GPU/NPU accelerators.
- [ ] `nadia doctor` returns an honest diagnostic table without uncaught exceptions.
- [ ] `nadia apps validate` reports `PASS` (`15` checks).
- [ ] `nadia installer validate` reports `PASS` (`8` checks).
- [ ] `ruff check src tests` returns `All checks passed!`.
- [ ] `pytest -v` passes `100%` of automated tests.

---

## Section 1 — All 8 Deployment Modes

### Mode 1: All-in-One Desktop (`Simple` & `Pro` Modes + `?welcome=1`)
```bash
nadia serve gemma-4-e2b --host 127.0.0.1 --port 8080
```
- [ ] Open `http://127.0.0.1:8080/ui?welcome=1`: **Visual First-Run Setup Wizard** renders detected RAM, recommended model, 3 role cards, `Ask First | Auto | Off`, and 4 opt-in privacy toggles (`Offline Web Cache` on, the other 3 off).
- [ ] Finish setup and confirm `GET /nadia/ui/onboarding/plan` returns `onboarding_completed: true`.
- [ ] In **Simple** mode (default): verify technical jargon (`Tools`, `Models`, `OCR`, `Optical`, `Ctx`, `Archive`, raw Compose `<pre>`) is hidden.
- [ ] Toggle `#segUiMode` to **Pro**: verify `Tools`, `Models`, `OCR`, `Optical`, `Ctx`, `Archive`, and technical Docker/Agent controls appear immediately.
- [ ] Open `?customize=1`: verify live pixel-art mascot renders crisply in the preview stage, animation state buttons cycle smoothly, and theme swatches apply cleanly.

### Mode 2: Lite `4 GB` UI (`?ui=lite`)
```bash
nadia serve llama-3.2-1b-q4 --host 127.0.0.1 --port 8080
```
- [ ] Open `http://127.0.0.1:8080/ui?ui=lite`: verify heavy tabs (`Calendar`, `Tasks & Notes`, `Models`, `Memory`) and floating mascot buddy are hidden to conserve RAM.
- [ ] Confirm polling slows to `15s` (vs. `5s` in Full UI) and chat streaming stays responsive.
- [ ] Confirm `nadia installer rescue-plan` recommends `llama-3.2-1b-q4` and `lite` tier on a `4gb` host profile.

### Mode 3: Full `8–16 GB` UI (Desktop `1280×800` & Mobile `390×844`)
- [ ] Desktop `1280×800`: verify fixed-preset widget grid (`1×1`, `2×1`, `2×2`) renders cleanly with **zero `.widget-resize-handle` drag grips**, zero blank gaps, and crisp `Weather 2×2` / `Calendar 2×1` / `Tasks 2×1` preset toggles in Settings → Widgets (`Reset Grid` button present).
- [ ] Desktop `1280×800`: verify floating Notes & Tasks edit modal still retains its modal corner resize handle.
- [ ] Mobile `390×844`: verify `#companionDock` is **hidden by default** (`.collapsed`), topbar shows `[☰] [Title]` + `[Pair Phone]` + `[Mochi dock icon]` with **zero horizontal overflow**, hero is compact, composer is single-row with horizontally scrollable tool chips + pinned Mic/Send.
- [ ] Mobile `390×844`: tap the Mochi dock icon to open `#companionDock`, verify widgets fit inside `390px`, then tap `Hide` to close cleanly.

### Mode 4: `--serve-only` Headless Appliance
```bash
nadia serve gemma-4-e2b --serve-only --host 0.0.0.0 --port 8080 --node-name "Rescue Node"
nadia pair
```
- [ ] Confirm `GET /ui` returns HTTP **`404`** (UI routes omitted in `--serve-only` mode).
- [ ] Confirm `GET /health`, `GET /nadia/node/info`, `GET /nadia/pair/qr`, `GET /nadia/pair/qr?format=svg`, and `GET /nadia/client/bootstrap` return HTTP `200`.
- [ ] Confirm `POST /nadia/pair/verify` with header `X-NADIA-Client-Caps: ui=remote,stt=device,tts=device,ocr=device` echoes `client_caps_ack` accurately.
- [ ] Confirm terminal QR code renders cleanly via `nadia pair`.
- [ ] Confirm unauthenticated requests to `/v1/models` on a non-loopback bind return HTTP `401` unless Bearer token / `X-NADIA-Token` is provided.

### Mode 5: Tauri v2 Desktop App (`apps/desktop/`)
- [ ] Run `nadia apps status`, `nadia apps sync`, and `nadia apps validate` (`15/15` pass).
- [ ] Confirm `apps/desktop/src-tauri/tauri.conf.json` defines both `main` (`1180×780`) and `quick-mochi` (`420×520`, frameless, always-on-top, `?quickmochi=1`).
- [ ] *(On build host with Node.js 18+ & Rust/Cargo)* Build with `npm install` + `npm run build` in `apps/desktop/`. Verify system tray menu (`Open N.A.D.I.A.`, `Quick Ask`, `Local / Remote Host`, `Hibernate`, `Quit`) and global `Ctrl+Space` toggling `quick-mochi`.
- [ ] Test pairing Desktop client to a `--serve-only` host via Settings → Integrations → **Host Connection**.

### Mode 6: Capacitor Android-First / iOS Companion App (`apps/mobile/`) & PWA
- [ ] **Zero-compile PWA check (today):** Open `http://<lan-ip>:8080/ui` on phone browser, verify manifest/service worker load and **Add to Home Screen** opens cleanly.
- [ ] Run `nadia apps validate` verifying `apps/mobile/capacitor.config.json`, `apps/mobile/www/mobile_shell.js` (zero `.innerHTML`), and Android Home Screen widget XML/Kotlin files.
- [ ] *(On build host with Node.js 18+ & Android SDK / Xcode)* Build & install APK (`npx cap add android`, `npx cap sync android`). Verify QR pairing banner, bottom tab bar (`Chat | Tasks | Memory | Host`), on-device STT/TTS offload, and 1-tap Home Screen widget deep links (`Ask Mochi`, `Voice`, `Smart Home`).

### Mode 7: Multi-Model Pool (`>= 32 GB` Host)
```bash
nadia pool status
```
- [ ] Confirm `GET /nadia/models/pool` returns slot telemetry without errors.
- [ ] *(On `>= 32 GB` host)* Load two models via `POST /nadia/models/pool/load`, pin one via `POST /nadia/models/pool/pin`, verify concurrent routing, and unload cleanly.

### Mode 8: Cascadia LAN Peer-Pooling
```bash
nadia peer status
```
- [ ] Confirm `GET /nadia/cluster/status` and `GET /nadia/peer/info` return honest status.
- [ ] *(On 2+ LAN hosts)* Join a peer via `POST /nadia/cluster/join`, verify chat offload via `POST /nadia/peer/chat`, then disconnect peer and verify circuit-breaker falls back cleanly to local execution.

---

## Section 2 — Core Inference, Streaming, Tools & Benchmarks

- [ ] Multi-turn chat preserves context cleanly across 5+ turns via `POST /v1/chat/completions` (SSE streaming).
- [ ] Verify thinking toggle on `gemma-4-e2b` / `qwen3.5-2b-mtp-q4`: no leaked reasoning monologue inside normal replies.
- [ ] Run `nadia tools list`, `nadia tools exec list_files --args '{"folder":"Downloads"}'`, `nadia tools audit --limit 20`, `nadia tools lifecycle`, and `nadia tools unload` (`cold_loaded == 0` afterward).
- [ ] Verify SSRF and filesystem sandbox blocks reject `http://169.254.169.254/` and paths outside `Desktop`/`Documents`/`Downloads`.
- [ ] Run `nadia quality gemma-4-e2b --url http://127.0.0.1:8080 --min-pass-rate 0.65` and confirm pass rate meets target with zero loops.
- [ ] Run `nadia golden gemma-4-e2b --url http://127.0.0.1:8080` and confirm tool-calling accuracy.
- [ ] Run `nadia bench-ctx gemma-4-e2b` and verify `q4_0` KV scaling holds without OOM.
- [ ] *(On every release & performance-impacting change)* Run `python benchmarks/run_v05_tiered_ui_context.py --release <ver> --out docs/benchmarks/results/snapdragon_x_plus_<ver>_all_models.json` and check zero unexplained regressions.

---

## Section 3 — Local Docs RAG, Vision & Voice

- [ ] **Local Docs RAG (FTS5, `0 MB` idle RAM):**
  - Run `nadia docs add <sample.md>`, `nadia docs list`, `nadia docs search "<keyword>"`, and `nadia docs stats`.
  - Toggle `Docs` in UI chat composer, ask a question answered only in `<sample.md>`, and verify cited grounding.
  - Delete test doc via `DELETE /nadia/ui/docs/{doc_id}` and confirm removal.
- [ ] **Optical Archive & Transient OCR:**
  - Run `nadia vision archive --session qa-demo --turns "The secret port is 54321."`
  - Run `nadia vision recall "secret port" --run-ocr` and confirm exact recall + `0 MB` idle RAM after OCR subprocess exits.
- [ ] **Vision (`--mmproj`) / OCR Fallback:**
  - Attach an image in UI chat; verify native `--mmproj` path when loaded or clean transient OCR fallback when text-only.
- [ ] **Voice (`4 / 8 / 16 GB` Tiers, Male/Female Voices):**
  - Run `nadia voice voices` and confirm male & female presets list accurately.
  - In `?customize=1`, switch Female ↔ Male voice and adjust speed slider; click **Test Voice**.
  - Run `nadia voice speak "Hello from N.A.D.I.A." --out qa_hello.wav` and confirm playable WAV output.
  - Verify mic silence auto-send timer triggers properly and Stop button halts audio immediately (barge-in check).

---

## Section 4 — Assistants / Persona Agents, Schedules, MCP & Home Apps (Docker)

### Simple & Pro Assistants / Persona Agents
- [ ] **Simple (`Your Assistants`):** Verify 4 starter chips (`Meal Planner`, `Study Buddy`, `Daily Organizer`, `Tech Explainer`), create a helper with **Create Helper**, confirm `(@agent-id)`, tool counts, and `Clone` are hidden, then switch to chat via **Use in Chat**.
- [ ] **Pro (`Persona Agents`):** Switch to **Pro** mode, verify technical ID/tools/system prompt fields, `Clone`, `Disable`/`Enable`, and `Delete` controls work cleanly.
- [ ] Verify `@agent-id` prefix routes chat to that persona and `nadia agents list` / `nadia schedule list` match UI state.

### MCP Client & Server
- [ ] Run `nadia mcp list` and confirm clean empty or configured server table.
- [ ] Add/test an MCP server via `POST /nadia/ui/mcp` and `POST /nadia/ui/mcp/{server_id}/test`.
- [ ] Confirm `nadia mcp serve` starts cleanly over stdio (stop with `Ctrl+C`).

### Simple & Pro Home Apps / Docker Services
- [ ] **Simple (`Home Apps`):** Verify plain-English **App Runner Status** banner, **Walk Me Through Setup**, green `FITS THIS PC ✓` badges, **`Run App`**, **`Explain & Guide Me`**, and **`Prepare Setup File`** (renders numbered checklist without dumping raw YAML).
- [ ] **Offline Docker check:** Clicking **`Run App`** while Docker is offline opens the friendly 3-step start guide instead of throwing a raw error.
- [ ] **Pro (`Self-Hosted Services (Docker)`):** Verify `Deploy (Up)`, `Down`, `Draft Compose`, `Exposure Guide`, `Logs`, and `<pre>` console render unclipped.
- [ ] Verify `POST /nadia/ui/docker/action` with `confirm=false` **always** returns `confirmation_required: true` with zero side effects.
- [ ] Verify drafted Compose files under `~/.nadia/stacks/<id>/docker-compose.yml` bind to `127.0.0.1` by default and pass safety validation.
- [ ] *(When Docker daemon is running)* Test **`Run App`** / **`Deploy (Up)`** 2-step inline confirm → container starts → **`Stop` / `Down`** removes stack cleanly.

---

## Section 5 — Household Workspace & Integrations

- [ ] **Calendar (`Month / Week / Day / Schedule`):** Create, view, edit, and delete a local event. Confirm `Allow Connected Calendar Writes` defaults to **Off** and prevents unintended writes to connected Google/CalDAV calendars.
- [ ] **Home Assistant:** *(If HA available)* Verify categorized device widget (`light`, `media_player`, `sensor`, `switch`, `climate`, `lock`, `cover`), `POST /nadia/ui/ha/action` toggle, multi-action natural-language command, and confirmation gate for locks/alarms.
- [ ] **Recipes Hub:** Create a recipe, scale servings (`POST /nadia/ui/recipes/{recipe_id}/scale`), and sync ingredients to shopping list (`POST /nadia/ui/recipes/{recipe_id}/to-shopping`).
- [ ] **Budget Ledger:** Add an expense, verify monthly category summary (`GET /nadia/ui/budget/summary`), and delete the test entry.
- [ ] **Self-Hosted Connectors:** Run `nadia connectors templates`, `nadia connectors list`, and (with a local mock/test service) `nadia connectors discover`, `validate`, `test`, and `enable` (verify secrets are scrubbed from responses/logs).
- [ ] **Opt-In Cloud APIs:** Confirm default state is strictly local-first (zero cloud API keys configured).

---

## Section 6 — Adaptive Memory, `a2ui/v1`, Offline Web Cache & Offline Handbook

- [ ] **Adaptive Memory (`Ask First` default):**
  - Open **Memory** tab, confirm mode defaults to `Ask First`, Core Card enforces `<= 500 chars`, and all 3 optional toggles (`Local Feedback`, `Adaptive Tool Promotion`, `Idle Cleanup on AC`) default to **Off**.
  - Add a preference (`Remember`), verify it persists across reload, then delete it (`DELETE /nadia/ui/learned-memory/{memory_id}`).
  - Add a deterministic correction rule (`POST /nadia/ui/correction-rules`), confirm it appears cleanly, and delete it.
- [ ] **Live `a2ui/v1` Interactive Cards:**
  - Send `"Help me set up N.A.D.I.A."` in main chat **and** via Floating Mochi Concierge (`Ctrl+K` / `Alt+Space` → `Setup`).
  - Confirm the interactive `a2ui/v1` card stays visible **after streaming completes** (not overwritten by final text render), and clicking `Show QR` opens the safe `<img>` QR pairing modal.
- [ ] **Hot/Cold Web Knowledge Cache (Online → Offline Test):**
  - With internet connected, ask a factual web question (triggers live search and caches in `web_knowledge.sqlite3`).
  - Run `nadia memory web-cache` and verify the cached entry appears.
  - **Disconnect network / disable Wi-Fi**, ask the same question again, and confirm instant offline answer served from cache!
  - Click `Clear Cache` in Memory tab (or `DELETE /nadia/ui/web-cache`) and confirm empty cache.
- [ ] **Offline N.A.D.I.A. Handbook:**
  - Run `nadia memory handbook "serve-only"` and confirm instant offline explanation (`0 MB` idle RAM).

---

## Section 7 — Privacy, Appliance Mode, Ecosystem & Phase 20 Installers

- [ ] **Household Profiles:** Run `nadia profiles list`, create a test profile via `POST /nadia/ui/profiles`, activate it, verify isolation, and delete it.
- [ ] **PII / Secret Redactor:** Test `POST /nadia/ui/privacy/redact-preview` with a fake email, phone number, and `sk-...` API key; confirm all sensitive spans are redacted.
- [ ] **Encrypted `.nbak` Backup:** Export `nadia backup export qa_test.nbak`, verify encrypted archive created, and clean up temp file.
- [ ] **Hibernate (`Free RAM`) & Thermal Governor:**
  - Click **Free RAM** in topbar (or `POST /nadia/hibernate`), confirm `GET /nadia/hibernate/status` reports hibernated state (`~60 MB` idle target), then wake cleanly via `POST /nadia/wake`.
  - Check `GET /nadia/governor` returns valid sensor/policy snapshot.
- [ ] **Service Generator:** Run `nadia service generate systemd`, `windows`, and `docker` and confirm valid non-destructive templates.
- [ ] **IDE FIM, `.nadia-pack` & Eval:**
  - Confirm `nadia ide-config` outputs valid IDE configuration.
  - Test `POST /v1/completions` returns OpenAI-compatible FIM completion.
  - Run `nadia pack init qa-pack` in a temp folder and verify manifest validates with zero code execution.
- [ ] **Phase 20 Installers (Dry-Run Safe):**
  - Windows PowerShell: `powershell -ExecutionPolicy Bypass -File installers\windows\install-windows.ps1 -DryRun -RescueServeOnly`
  - Linux bash: `bash installers/linux/install-appliance.sh --dry-run --apply-sysctl`
  - CLI: `nadia installer status`, `nadia installer validate`, `nadia installer rescue-plan`.
- [ ] **Phase 22 Frontier Small Models & Context-Drift Guard:**
  - CLI: `nadia frontier status` and `nadia frontier golden-v3 --json` (`36/36` pass).
  - Gateway: `GET /nadia/frontier/status` and `POST /nadia/frontier/cross-check` return deterministic verdicts.
  - Live overflow proof: run `benchmarks/run_context_overflow_test.py` and confirm raw `llama-server` HTTP `400` vs. N.A.D.I.A. HTTP `200` with `X-NADIA-Context-Guard` header and Turn-1 / `ORION-9942` recall.
- [ ] **Phase 23 On-Demand Specialist Agents & Mascots (`0 MB` idle):**
  - CLI: `nadia agents catalog` (lists 17 specialists across `23.1–23.5`, none auto-seeded) and `nadia agents install cooking-expert` (also installs `cook-researcher`).
  - Gateway: `GET /nadia/ui/agents/catalog` and `POST /nadia/ui/agents/catalog/{agent_id}/install` work cleanly.
  - UI: open `#viewAgents`, confirm crisp `56×56` pixel mascot canvases render, click `Enable (+Side)` on `Cooking & Meal Planner`, then `Use in Chat` and verify mascot swaps to `redpanda-chef`.
- [ ] **Phase 24 Independent Honest Evaluation & Audit:**
  - Read [HONEST_EVALUATION_REPORT.md](HONEST_EVALUATION_REPORT.md) and confirm A1–A7 trade-offs match target hardware expectations.
  - Re-run subsets anytime via `benchmarks/run_honest_ablation_audit.py --sections a2,a3,a5` against an isolated temp state directory.
- [ ] **Dynamic COLD Tool Selection, Local-Query Search Gating, Model Downloads & Memory QA:**
  - Settings → Models: non-downloaded Hugging Face models show a **Download** button backed by `POST /nadia/ui/models/download` (manual-only entries show `Manual`); after download, button switches to **Switch**.
  - Dynamic COLD loading: in a fresh chat, ask `"Which apps are currently up inside docker on this box?"` and `"How much RAM and CPU is this box using right now?"`; confirm `tool_audit.jsonl` records `docker_list_containers` and `get_device_status` (`temp: "cold"`, `ok: true`) with no unrelated Wikipedia snippets.
  - Learned memory: send `"I prefer metric units please remember this"` and confirm it stores `Prefers metric units` (never bare `[fact] this`).
  - Automated checks: `pytest tests/test_hot_cold_and_golden.py tests/test_phase16_learning_a2ui_and_cache.py tests/test_phase21_qa_guide.py` passes cleanly.

---

## Section 8 — Hardware Sign-Off Matrix & Issue Template

Record real-world test results per machine before release sign-off:

| Platform / RAM Tier | Model Tested | Deployment Mode | `tok/s` / TTFT | Peak RSS | QA Pass / Fail | Tester / Date |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: |
| Windows ARM64 · `16 GB` | `gemma-4-e2b` | Full UI + `--serve-only` | `44.81 tok/s` (`v1.7.0`) | — | ☐ Pass / ☐ Fail | — |
| Windows x64 · `8 GB` | `qwen3.5-2b-mtp-q4` | Companion | — | — | ☐ Pass / ☐ Fail | — |
| Linux x64 · `13.25 GB` | `11/14` GGUFs (`olmoe-1b-7b-q4` → `qwen3-8b-q4`) | All-in-One LAN (`0.0.0.0:18080`) | `70.52` / `31.45` / `11.69 tok/s` (`31–143 ms` TTFT) | `2.12–7.35 GiB` | ☑ Pass | `fracesco` / `2026-12-31` |
| Linux x64 · `4 GB` | `llama-3.2-1b-q4` | Lite UI / `--serve-only` | — | — | ☐ Pass / ☐ Fail | — |
| Android Phone | paired via QR | Capacitor / PWA | — | — | ☐ Pass / ☐ Fail | — |
| iOS Phone | paired via QR | Capacitor / PWA | — | — | ☐ Pass / ☐ Fail | — |
| macOS Apple Silicon *(planned)* | — | Metal / Accelerate | — | — | ☐ Pending HW | — |
| Workstation · `32 GB+` | Multi-model | Pool + LAN Peer | — | — | ☐ Pending HW | — |

### Issue / Bug Report Template
```markdown
- **N.A.D.I.A. Version / Commit:** v1.9.1 / <sha>
- **OS / RAM / GPU / NPU:** (paste `nadia probe` summary)
- **Deployment Mode:** (All-in-One Simple/Pro | Lite | Serve-Only | Desktop | Mobile | Pool | Peer)
- **Model & Context:** (e.g. gemma-4-e2b @ 64K q4_0)
- **QA Section & Step:** (e.g. Section 4 — Home Apps `Run App`)
- **Expected vs. Actual:**
- **Console / Gateway Logs (scrub secrets first):**
```
