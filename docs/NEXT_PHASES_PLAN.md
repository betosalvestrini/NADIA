# N.A.D.I.A. — Next Phases Implementation Plan

> **Historical Blueprint (`COMPLETED`):** All implementation phases below (6A–6C code, Pre-Phase 8, Phases 8–15) are complete. For current status (`v1.9.0`), see **[ROADMAP.md](ROADMAP.md)**, **[HONEST_EVALUATION_REPORT.md](HONEST_EVALUATION_REPORT.md)**, and **[docs/README.md](README.md)**.

This document provides a concrete, engineering-ready blueprint for Phases **6A–6C** *(software implemented; hardware acceptance pending)*, **Pre-Phase 8** *(released `v0.8.0`)*, and **Phases 8–15** *(implemented & verified in **`v1.0.0`** — see [ROADMAP.md](ROADMAP.md) and [v100_all_models.md](benchmarks/v100_all_models.md))*.

---

## Execution Order & Dependencies

```mermaid
flowchart LR
    V072["v0.7.2 (Released)<br/>Smart Home, UI & 46 Models"]
    P6["Phase 6A/6B/6C (Code Done)<br/>Pool, Cascadia, Forge<br/>(HW Validation Pending)"]
    MAC["macOS Layers (Code Done)<br/>Apple Silicon / Metal<br/>(HW Validation Pending)"]
    PRE8["Pre-Phase 8 (v0.8.0 Done)<br/>UI tok/s, KV Prefix Cache,<br/>Cleanup & v0.8.0 Align"]
    P8["Phase 8 (v1.0.0 Done)<br/>SQLite FTS5 RAG &<br/>--mmproj Vision Chat"]
    P9["Phase 9 (v1.0.0 Done)<br/>MCP Client & Server"]
    P10["Phase 10 (v1.0.0 Done)<br/>Persona Agents, Schedules,<br/>Agents Tab & Mobile PWA"]
    P11["Phase 11 (v1.0.0 Done)<br/>Guided Docker Setup,<br/>Monitor & Exposure Coach"]
    P12["Phase 12 (v1.0.0 Unit Done)<br/>Wake Word & Barge-In"]
    P13["Phase 13 (v1.0.0 Done)<br/>Multi-User, PII Redactor<br/>& Encrypted Backups"]
    P14["Phase 14 (v1.0.0 Done)<br/>NKV3 Hibernate, Governor,<br/>Doctor & Service Installer"]
    P15["Phase 15 (v1.0.0 Done)<br/>FIM Bridge, .nadia-pack<br/>& Local A/B Eval Lab"]

    V072 --> P6
    P6 --> MAC
    P6 --> PRE8
    PRE8 --> P8
    PRE8 --> P9
    PRE8 --> P10
    P10 --> P11
    P8 --> P12
    P10 --> P13
    P11 --> P14
    P13 --> P14
    P14 --> P15
```

---

## Phase 6A — Multi-Model Deployment on Big Machines (`32 GB / 64 GB+` RAM or High-VRAM / Multi-GPU)

**Goal:** Let workstations and homelab servers keep multiple local models warm simultaneously (e.g., a fast `2B–4B` chat/tool specialist alongside a `14B–32B` coding/reasoning model) with strict memory reservations and automatic task-based routing — **with zero overhead on `4–16 GB` hosts**.

### 1. Pool Manager (`src/nadia/deploy/pool.py`)
- Add `ModelSlot` (Pydantic): `slot_id`, `model_id`, `role` (`general|coding|reasoning|vision|custom`), `port` (`8081..8088`), `pid`, `backend`, `reserved_ram_gb`, `reserved_vram_gb`, `pinned: bool`, `ctx_tokens`, `kv_quant`, `last_used_at`, `status`.
- Add `ModelPoolManager`:
  - Uses `nadia-profiler` (`compute_memory_budget`) + `nadia-memory` reservations to enforce `sum(reserved_ram_gb) <= available_ram_gb * 0.80` and per-GPU VRAM ceilings.
  - **Eviction Policy:** never evicts `pinned=True` slots; when loading a new model would exceed budget, evicts the least-recently-used unpinned slot (graceful process shutdown + port release).
  - **Single-Slot Compatibility:** on `4–16 GB` hosts (or when only one slot is configured), runs the exact existing single-backend path with zero extra threads/memory.

### 2. Task-Aware Multi-Model Router (`src/nadia/server/multi_model_router.py` + `nadia-router`)
- Support `"model": "auto"` (and optional `"task": "coding|reasoning|chat|tools"`) on `POST /v1/chat/completions`:
  - Deterministic lightweight classifier (zero extra LLM call) routes tool/HA/calendar/short everyday prompts → fast `general` slot (`2B–4B`), code-edit/refactor/debug prompts → `coding` slot (`14B–24B`), and multi-step math/analysis → `reasoning` slot.
  - Graceful fallback to the default `general` slot whenever a specialist slot is unloaded or busy.
  - Optional `X-NADIA-Slot-Model` response header so the UI and callers can see which model answered.

### 3. Gateway Endpoints, CLI & UI Controls
- **Gateway Endpoints:**
  - `GET /nadia/models/pool` — list active slots, roles, ports, reserved vs. live RSS/VRAM, and remaining budget.
  - `POST /nadia/models/pool/load` — load a model into a slot (`model_id`, `role`, `pinned`).
  - `POST /nadia/models/pool/pin` — toggle `pinned` status on a live slot.
  - `DELETE /nadia/models/pool/{slot_id}` — unload a slot and reclaim RAM/VRAM.
  - Extend `GET /nadia/telemetry` with `"pool": [...]` when `len(slots) > 1`.
- **CLI:**
  - `nadia serve --pool gemma-4-e2b:general,qwen3-14b-q4:coding`
  - `nadia pool status | load <model> --role <role> [--pin] | unload <slot-id>`
- **UI (Settings → Models, gated on `>= 24 GB` RAM or `>= 12 GB` VRAM):**
  - Show a compact **Active Model Slots** bar above the model list with live RAM/VRAM budget bar, role pills (`General`, `Coding`, `Reasoning`), `Pin/Unpin`, and `Unload` buttons.
  - Add a `Load in Slot` button beside `Switch` on compatible models.

### 4. Tests & Validation Gate
- Unit tests (`tests/test_model_pool.py`): budget admission, LRU eviction preserving `pinned` slots, port allocation/release, task routing + fallback, and single-slot zero-overhead invariant on `4–16 GB` profiles.
- **Acceptance Gate:** On a `>= 32 GB` RAM or `>= 12 GB` VRAM host, run two concurrent models (`general` + `coding`), route a chat prompt and a coding prompt via `"model": "auto"` with zero OOMs, and verify unloading reclaims RSS cleanly.

---

## Phase 6B — `Cascadia` LAN Peer-Pooling (Clusters of `4–8 GB` Legacy Nodes)

**Goal:** Pool idle `4–8 GB` laptops/mini-PCs on the same home LAN so smaller nodes can offload heavy prompts or split larger models safely over the local network.

### 1. Package Layout (`src/nadia/cluster/`)
- `schema.py` — `PeerNode`, `PeerCapability`, `PeerTaskRequest`, `ClusterConfig`.
- `registry.py` — `PeerRegistry` reusing `src/nadia/tools/lan_discovery.py` with **explicit opt-in LAN allowlists** (disabled by default; never auto-joins unknown networks).
- `auth.py` — `0600` pre-shared peer token (`~/.nadia/cluster_secret.json`) or optional mTLS certificates; constant-time token comparison (`hmac.compare_digest`).
- `coordinator.py` — `PeerCoordinator` managing health heartbeats, latency scoring, and circuit-breaker fallback.

### 2. Two Operating Modes
1. **Mode 1 — Task-Level Remote Offload (Lowest Complexity, Ship First):**
   - Thin `4 GB` node forwards heavy requests (e.g., `14B–32B` coding or long-context summarization) to an authorized LAN peer running `nadia peer serve`.
   - Automatic transparent fallback to the local `1B–3B` model if the peer disconnects or times out.
2. **Mode 2 — Distributed Layer Splitting (Opt-In):**
   - Wraps `llama-server --rpc <peer_ip:port>` (or OpenVINO pipeline-parallel backend where available) so two or more nodes split a single model that exceeds any individual machine's RAM.

### 3. CLI & Security Invariants
- `nadia peer serve --host <lan-ip> --port 8095` (prints one-time pairing token)
- `nadia peer join <peer-url> --token <token>`
- `nadia peer status`
- Permanently block link-local/metadata ranges (`169.254.0.0/16`, `fe80::/10`, `0.0.0.0`), cap request/response sizes, never leak tokens to logs or prompts.

### 4. Tests & Validation Gate
- Two-node loopback tests verifying pairing, token rejection (`401`), task offload, circuit-breaker local fallback on peer kill, and zero idle memory impact when clustering is disabled.
- **Acceptance Gate:** Pool two physical `4–8 GB` LAN nodes to run a model larger than a single node's free RAM with graceful fallback on disconnect.

---

## Phase 6C — Optional `Model Forge` CLI Pipeline

**Goal:** Give power users a safe, reproducible workflow for creating importance-matrix (`imatrix`) and mixed-bit quantizations tailored to their hardware and domain, verified automatically before adoption.

### 1. Package Layout (`src/nadia/forge/`)
- `imatrix.py` — builds calibration corpora from opt-in text files and runs `llama-imatrix` (`--estimate-imatrix` + domain regex mixes).
- `quantize.py` — wraps `llama-quantize` with validated mixed-bit recipes (e.g., `IQ2_XS`, `Q4_K_M` keeping attention/embeddings at higher precision).
- `qat_hooks.py` — optional external plugin hooks for `BitDistiller` / `EfficientQAT` (never pulls heavy training deps into core `NADIA`).
- `verify.py` — mandatory post-quantization regression gate running `nadia quality` + `nadia golden` before promoting an output `.gguf` into `~/.nadia/models/`.

### 2. CLI
- `nadia forge imatrix --model <base.gguf> --corpus <dir> --out <imatrix.dat>`
- `nadia forge quantize --model <base.gguf> --recipe iq2_xs_safe --imatrix <imatrix.dat> --out <out.gguf>`
- `nadia forge verify <out.gguf> --min-quality 0.75`

### 3. Validation Gate
- Verify a custom `imatrix`-quantized checkpoint beats default uniform quantization on `nadia quality` / `nadia golden` with zero repetition-loop collapse.

---

## Open Validation Gates from Phases 1–4

### 1. Phase 1 Physical `4 GB` Linux 30-Minute Soak (`ACCEPTANCE_PASSED` Pending)
- **Hardware Needed:** Physical `4 GB` RAM Linux host (x86_64 or ARM64).
- **Pre-flight:**
  ```bash
  nadia tune --check   # verify vm.swappiness=10 and ulimit -l unlimited
  ```
- **Run:**
  ```bash
  nadia serve llama-3.2-3b-q4 --host 127.0.0.1 --port 8080 --kv-quant q4_0 --repack off
  nadia bench llama-3.2-3b-q4 --url http://127.0.0.1:8080 --duration-min 30
  ```
- **Pass Criteria:** Sustained `>= 6 tok/s`, zero OOM kills, zero swap stalls, clean thermal headroom.

### 2. Phase 2 General-Prose Speculation (`>= 2.5–4.24×`)
- `ngram-mod` already achieves **`1.53–1.55×`** on `3B` code editing and **`1.75×` peak** on `8B` code.
- Remaining path: integrate native C++ `SubTernary` unified memory-arena backend or evaluate `EAGLE-3` on discrete GPU hardware once available.

### 3. Phase 4 Gate 6B (`16 GB` `kokoro-onnx` `< 1.0 s` Median LLM→Audio — **Latency & RT PASSED**)
- **Updated measured result (post-Track-0, 5 turns, `qwen3.5-2b-mtp-q4`):** **`llm_to_audio = 759.5 ms` median (`736.2 ms` best, `840.7 ms` max)**, **`e2e = 899.5 ms` median**, `stt_rtf = 0.031` (`32.3×` RT), `tts_rtf = 0.206` (`4.9×` RT), `1.00` overlap median *(down from `1,644.6 ms` median!)*.
- **Completed optimizations:** tighter first-clause trigger (`26` chars / `12` char clause), ORT thread pinning (`intra_op=4..6`, `inter_op=1`, `ORT_SEQUENTIAL`, `ORT_ENABLE_ALL`), optional silent warmup, and bounded producer-queue overlapped `synthesize_stream()`.
- **Note:** Peak combined RSS was `5.84 GiB` vs. `5.03 GB` free-RAM snapshot budget during that run; re-run on a fresh boot with `>= 8 GB` free RAM to record all-green memory budget too.

---

## Future Platform Milestone — macOS Support (Apple Silicon / Metal / Accelerate)

| Layer | Planned Work |
| :--- | :--- |
| **`nadia-profiler`** | Detect unified memory & GPU core count via `sysctl` / `system_profiler`, classify Metal & Apple Neural Engine (`ANE`) accelerators, skip Linux-only `vm.swappiness` checks. |
| **`nadia-compute`** | Add Metal prebuilt asset detection & `-ngl 99` defaults in `IkLlamaAdapter`; enable Apple Accelerate flags in `BitNetAdapter`; add clear `no-op` / fallback for QNN. |
| **`nadia-memory`** | Respect unified-memory `mmap` defaults (`--no-repack` heuristics tuned for Apple unified bandwidth). |
| **`nadia-vision`** | Add optional native Apple Vision framework (`VNRecognizeTextRequest`) OCR worker alongside cross-platform `onnx-ppocr`. |
| **`nadia-voice`** | Verify CoreAudio `sounddevice` input/output, silence auto-send, and `kokoro-onnx` / `parakeet` latency on Apple Silicon. |

---

## Pre-Phase 8 — UI `tok/s` Optimization, Small-Model Polish & Repo Cleanup

**Goal:** Recover UI vs. Headless `tok/s` and multi-turn TTFT with **zero extra dependencies or RAM**, fix two small-model edge cases, and clean/modularize the repo before adding Phases 8–15 surfaces.

- **Polling & disk-I/O reduction (`src/nadia/ui/static/app.js`, `src/nadia/server/routes_ui.py`):** skip `pollWidgets()` while `state.busy === true`, fold `/nadia/telemetry` fields into `/nadia/ui/widgets` (1 request instead of 2), and cache `ui_prefs.json` + personal state by `mtime_ns`.
- **Mascot bandwidth relief (`src/nadia/ui/static/mascot.js`):** skip hidden mirrors (`offsetParent === null`) and replace the permanent 60 Hz `requestAnimationFrame` loop with paced `setTimeout` (`3–4 FPS`, accelerating only during live TTS lip-sync).
- **Streaming DOM coalescing (`app.js`):** batch SSE token appends and `scrollTop` updates once per `requestAnimationFrame` instead of forcing a synchronous layout reflow on every token.
- **Zero-copy SSE passthrough (`src/nadia/server/chat_proxy.py`):** forward raw byte chunks (`aiter_bytes()`) once non-`<tool_call` output starts; bypass `<tool_call>` interception when a deterministic tool already ran or intent analysis sees pure chat/Q&A.
- **Invariant system prompt prefix (`src/nadia/tools/assistant_prompt.py`):** keep the system prompt invariant across turns and inject per-turn COLD tool hints/recipe rules right before the last user turn so `llama-server` retains its KV prefix cache.
- **Edge-case fixes:** add a reasoning-token budget guard (`deepseek-r1-1.5b-q4`) and harden QNN SSE streaming (`qwen2.5-1.5b-qnn` `incomplete chunked read`).
- **Archive & split:** move historical reports to `docs/archive/phases/`, resolved reviews to `docs/archive/reviews/`, superseded JSON logs to `docs/benchmarks/results/archive/`, and one-off milestone scripts to `benchmarks/archive/`; split `app.js` (`ui_widgets.js`, `ui_household.js`, `ui_settings.js`) and `routes_ui.py` (`routes_ui_household.py`, `routes_ui_connectors.py`) — zero bundlers, zero CDNs; align `v0.8.0` versions across all 7 repos.

---

## Phase 8 — Zero-Bloat Local Document RAG & Native Vision Chat (`--mmproj`)

- **Local Document Index (`src/nadia/rag/`):** stdlib `sqlite3` FTS5 + BM25 index over dropped/watched PDFs, Markdown, TXT, and CSVs (`0` permanent embedding-model RAM), returning exact file/page citations; scanned PDFs invoke transient `nadia-vision` OCR on demand.
- **Vision Chat (`--mmproj`):** wire image paste/upload in UI + `/v1/chat/completions` image parts to `llama-server --mmproj` for supported catalog VLMs (`gemma-4-e2b`, `gemma-4-e4b`, `qwen-vl`).
- **Validation Gate:** Query local docs with page citations and zero resident vector-DB RAM; answer an image prompt via `--mmproj` within the host memory ceiling.

---

## Phase 9 — First-Class MCP (Model Context Protocol) Client & Server

- **MCP Client (`src/nadia/mcp/client.py`):** mount external stdio/SSE MCP servers as **COLD lazy-loaded tools**, inheriting Hot/Cold prompt savings, `[CONFIRMATION REQUIRED]` write guardrails, and `tool_audit.jsonl`.
- **MCP Server (`src/nadia/mcp/server.py`, `nadia mcp serve`):** expose N.A.D.I.A.'s local routed LLM, optical memory, Home Assistant, and household tools to VS Code, Cursor, Claude Desktop, and Antigravity.
- **Validation Gate:** Connect one external MCP server with `0` idle prompt bloat + write gating; invoke a N.A.D.I.A. tool from an external MCP client.

---

## Phase 10 — Always-Available Companion & Independent Persona Agents

**Goal:** Add **independent, least-privilege persona agents** (creatable via chat skill **and** a dedicated `Agents` UI tab) plus proactive schedules, mobile LAN PWA, and tray/hotkey quick-ask — all sharing **one resident `llama-server`** on `4–16 GB` hosts.

### 1. Package Layout (`src/nadia/agents/`)
- `schema.py` — `AgentManifest` (Pydantic, stored as `~1–2 KB` JSON in `~/.nadia/agents/<agent-id>.json`): `id`, `name`, `description`, `mascot_id`, `theme_id`, `accessory`, `voice_id`, `voice_gender`, `voice_speed`, `system_prompt` (static prefix-cached), `preferred_slot` (optional Phase 6A role), `allowed_tools: list[str]`, `allowed_connectors: list[str]`, `allow_writes: bool`, `optical_namespace` (`agent:<id>`), `enable_nkv_snapshot: bool`, `schedules: list[AgentSchedule]`, `enabled: bool`.
- `store.py` — atomic CRUD via `nadia.state_io`, schema validation, safe cloning/deletion, and built-in starter templates (e.g., *Home Concierge*, *Dev / Researcher*, *Study Coach*).
- `runtime.py` — applies per-agent static system prompt, isolated chat history & `agent:<id>` optical memory namespace, scoped tool/connector allowlists, optional `NKV3` snapshot save/restore on agent switch, and bounded `@mention` handoffs (`max_hops=1`, logged in `tool_audit.jsonl`).
- `scheduler.py` — lightweight stdlib `asyncio` scheduler executing recurring `AgentSchedule` triggers (morning briefing, evening Home Assistant check, weekly budget digest) strictly within the agent's allowlist.

### 2. LLM Chat-Driven Agent Creation Skill
- Add COLD tools in `src/nadia/tools/agent_creator_tools.py`: `list_agent_personas`, `create_agent_persona`, `update_agent_persona`, `delete_agent_persona` (write/delete requires user confirmation before persisting or elevating `allow_writes`).
- Add workspace skill `.agents/skills/nadia-persona-agents/SKILL.md` guiding local LLMs to interview the user concisely (purpose, tone, mascot/voice, allowed tools, schedules), validate minimal least-privilege scopes, and preview the manifest before saving.

### 3. API, CLI & Dedicated `Agents` UI Tab
- **Endpoints (`src/nadia/server/routes_agents.py`):**
  - `GET / POST /nadia/ui/agents` — list & create persona agents.
  - `GET / PUT / DELETE /nadia/ui/agents/{id}` — inspect, edit, or remove an agent.
  - `POST /nadia/ui/agents/{id}/clone` & `/toggle` — duplicate or enable/disable an agent.
  - `GET / POST / DELETE /nadia/ui/schedules` — manage proactive local routines.
  - Support `"nadia_agent": "<id>"` on `POST /v1/chat/completions`.
- **CLI:** `nadia agents list | create | show <id> | run <id> | delete <id>` and `nadia schedule list | add | remove`.
- **UI:** new dedicated **`Agents`** navigation tab (create/edit/clone form, mascot & voice preview, visual least-privilege tool/connector scope toggles, schedule editor, enable/disable) + compact **left-rail quick agent switcher** updating mascot, theme accent, voice, and scoped history instantly.

### 4. Always-Available Surfaces
- **Mobile LAN PWA:** offline `manifest.json` + responsive chat/voice view reusing `src/nadia/server/auth.py` Bearer/cookie auth over LAN/Tailscale.
- **Desktop Tray + Global Hotkey (`Ctrl+Space`):** optional lightweight Quick Ask popup + one-click model sleep/wake (avoids keeping a `300–700 MB` browser window open on `4–8 GB` hosts).
- **Opt-In Messaging Bridges:** optional Telegram / Matrix relay enforcing the same LAN auth and tool guardrails.

### 5. Validation Gate
- Create an agent via chat using `create_agent_persona`, inspect/edit/switch it in the `Agents` tab with isolated mascot/voice/history, verify denied out-of-scope tool calls and `max_hops=1` `@mention` handoff, and execute one scheduled routine with zero extra LLM RAM on `4–16 GB` hosts.

---

## Phase 11 — Guided Self-Hosted Docker Service Launcher, Monitor & Safe Network Exposure Assistant

**Goal:** Help everyday users understand, safely deploy, monitor, and connect self-hosted Docker services alongside N.A.D.I.A., including plain-English guidance on manual setup steps and safe LAN/remote exposure.

### 1. Package Layout (`src/nadia/docker_ops/`)
- `catalog.py` — curated lightweight service blueprints (Sure, Mealie, Home Assistant, Paperless-ngx, Firefly III, Jellyfin, Pi-hole, Nextcloud, n8n, Vaultwarden) with plain-English purpose descriptions, minimum RAM/disk estimates, default ports, required volumes/env vars, manual post-install steps (e.g., admin account, API token), and Phase 7 connector template links.
- `compose.py` — safe Compose generator writing `~/.nadia/stacks/<service>/docker-compose.yml` with pinned image tags, explicit memory caps (`mem_limit`), loopback `127.0.0.1` port bindings by default, no `--privileged`, and no host-root (`/`, `C:\`) mounts.
- `monitor.py` — thin Docker CLI/engine probe checking Docker/Compose availability and returning running/stopped containers, health badges, CPU/RAM usage, bound ports, and bounded log tails (`timeout` guarded, zero permanently running daemon/agent).
- `exposure.py` — deterministic **Safe Network Exposure Advisor** explaining trade-offs across: (a) loopback-only (`127.0.0.1`), (b) LAN IP + host firewall, (c) HTTPS reverse proxy (Caddy/Traefik), and (d) zero-port-forward VPN tunnels (Tailscale/WireGuard), flagging unencrypted public HTTP admin exposure.

### 2. Guardrailed COLD Tools & Workspace Skill
- COLD tools (`src/nadia/tools/docker_tools.py`):
  - `docker_list_catalog` / `docker_explain_service` — plain-English explanation of what a service does, RAM/disk compatibility via `nadia-profiler`, and manual user setup checklist.
  - `docker_draft_compose` — generates & validates a safe Compose draft under `~/.nadia/stacks/<service>/` (never executes yet).
  - `docker_manage_service` — `up` / `down` / `restart` / `stop` / `logs` (**`[CONFIRMATION REQUIRED]`** before state-changing container ops, logged in `tool_audit.jsonl`).
  - `docker_list_containers` — live read-only status snapshot.
  - `docker_network_exposure_guide` — tailored safe exposure steps (LAN vs. Caddy/Traefik vs. Tailscale/WireGuard).
- Workspace skill: `.agents/skills/nadia-docker-services/SKILL.md` instructing the LLM to explain services clearly, check RAM headroom before recommending heavy stacks, walk the user step-by-step through any manual UI/API-key steps, and hand off to Phase 7 (`discover_and_draft_connector`) once running.

### 3. API, CLI & Lightweight Docker Monitor UI
- **Endpoints (`src/nadia/server/routes_docker.py`):**
  - `GET /nadia/ui/docker/catalog` & `GET /nadia/ui/docker/containers` (polling paused while `state.busy`).
  - `GET /nadia/ui/docker/containers/{id}/logs` (bounded tail, secret-scrubbed).
  - `POST /nadia/ui/docker/draft` & `POST /nadia/ui/docker/action` (`start|stop|restart|up|down`, confirmation-gated + audited).
  - `GET /nadia/ui/docker/exposure-guide?service=<id>`.
- **CLI:** `nadia docker catalog | explain <service> | draft <service> | status | up <service> | stop <service> | logs <service> | expose <service>`.
- **UI:** compact **Docker Services Monitor widget** on the dashboard grid + expandable drawer/tab showing container status, CPU/RAM, ports, health, Start/Stop/Restart/Logs controls, **Exposure Guide** modal, and one-click **"Connect to N.A.D.I.A."** button triggering Phase 7 connector discovery.

### 4. Validation Gate
- Draft and start a lightweight service stack with loopback default, RAM cap, and confirmation gate; verify status/logs in the UI monitor; confirm plain-English manual setup + safe LAN/Tailscale guidance; and connect it to N.A.D.I.A. via Phase 7 connector discovery.

---

## Phases 12–15 — Voice Wake Word, Household Safety, Appliance Mode & Ecosystem

- **Phase 12 — Wake Word & Barge-In Voice Mode:** optional `~10–15 MB` ONNX wake-word listener (`openWakeWord`) feeding Gate 6A/6B with live TTS barge-in cancellation (`<= 20 MB` idle RAM).
- **Phase 13 — Multi-User Profiles, Outbound PII Redactor & Encrypted Backups:** Admin/Member/Kid-safe profiles isolating private chats/notes/agents while sharing household data; zero-ML pattern redactor before `web_search` / `cloud:` calls (with UI badge); `nadia backup export|restore` encrypted archive.
- **Phase 14 — Edge Appliance Mode & Packaging:** idle auto-hibernate (`NKV3 zstd` save + unload `llama-server` to `~50–70 MB` RAM, transparent warm restore), battery/thermal governor (`nadia-profiler`), `nadia doctor`, OS service installer (`systemd`/Windows/`launchd`), slim Docker Compose + `uv tool`/`pipx`, and air-gapped `nadia bundle export`.
- **Phase 15 — Developer FIM Bridge, `.nadia-pack` Sharing & Local A/B Eval Lab:** `/v1/completions` FIM presets (VS Code/Continue/Zed), schema-validated zero-code-exec `.nadia-pack` bundles (Mascot + Theme + Agent + Connector + Safe Tools), and `nadia eval` side-by-side model/prompt comparison.

---

## Phases 16–23 — Adaptive Learning, Serve-Only, Modern UI, Native Apps, Installers, QA Guide, Small-Model Research & Pre-Built Agents

See **[PHASES_16_TO_20_PLAN.md](PHASES_16_TO_20_PLAN.md)** for the approved design, locked stack choices (`Tauri v2` + `Capacitor`, `Ask First` default, **Zero Hidden Telemetry** invariant, `a2ui/v1` declarative cards, Phase 21 `docs/QA_GUIDE.md`, Phase 22 small-model & context-drift research, Phase 23.1–23.5 opt-in pre-built agents with custom mascots), and execution order (`16 → 17 → 18 → 19 → 20 → 21 → 22 → 23`).

---

## Standing Release & Quality Checklist

Before tagging any future release:
1. Run `ruff check src tests benchmarks scripts` (`0` errors).
2. Run full `pytest -q` (`100%` pass; record exact count).
3. Run the standing per-release benchmark (`AGENTS.md #16`):
   `python benchmarks/run_v05_tiered_ui_context.py --release <ver> --out docs/benchmarks/results/snapdragon_x_plus_<ver>_all_models.json`
4. Update `README.md`, `docs/BENCHMARKS.md`, `docs/ROADMAP.md`, and `AGENTS.md` with the real measured numbers.
5. Verify **zero `.github/` workflows** exist in any repo.
