# AGENTS.md — N.A.D.I.A. Orchestrator

## Project Mission
**N.A.D.I.A.** (*Nano Assistant for Decentralized Intelligence and Autonomy*) is a hardware-aware local AI inference orchestrator and CLI for **4–16 GB RAM** systems (Linux and Windows supported first; **macOS planned later**). It profiles host hardware, recommends LLMs and multimodal OCR/voice sidecars, composes proven native runtimes, supports live web search, and exposes an OpenAI-compatible local gateway.

All six layers live in standalone GitHub repositories that can be **embedded individually in external Python projects** without installing the `NADIA` orchestrator:

| Layer / Service | Package / Repo | Standalone Deps | Role |
| :--- | :--- | :--- | :--- |
| Layer 1 / Service 0 | `nadia-profiler` | `pydantic`, `psutil` | Host hardware probe, RAM-tier budget governor, OS tuning audit |
| Layer 2 / Service 2 | `nadia-router` | `pydantic`, `nadia-profiler` | Capability-aware CPU/iGPU/dGPU/NPU dispatcher (honest fallbacks) |
| Layer 3 / Services 1 & 3 | `nadia-compute` | `pydantic`, `httpx`, `nadia-profiler` (`[qnn]` optional) | Native backend adapters (`ik_llama`, `qnn`, `bitnet`, `openset`, `beebit`) & prebuilt installer |
| Layer 4 / Service 4 | `nadia-memory` | `pydantic`, `nadia-profiler` (`[zstd]` optional) | Storage-aware `mmap`/`mlock`/MoE residency, `ClassLruTracker`, `NKV1`/`NKV2`/`NKV3` KV store |
| Layer 5 / Service 5 | `nadia-vision` | `pydantic` (`[ocr]` optional: `pillow`, `winrt-*`) | Zero-residency `OpticalMemoryIndex`, PNG archiver, transient OCR subprocess, Gate 5 |
| Layer 6 / Service 6 | `nadia-voice` | `pydantic` (`[audio]`, `[kokoro]` optional) | Hardware-tiered VAD/STT/TTS (`moonshine-tiny`/`piper-lessac` 4 GB, `whisper-base`/`piper-kristin-medium` 8 GB, `parakeet-tdt-0.6b-v3`/`kokoro-onnx` 16 GB), mic cleanup, Gate 6 |
| Orchestrator / Services 7–9 | `NADIA` (`nadia-ai`) | FastAPI, Typer, Rich, HF Hub + 6 layers | Modular CLI (`cli.py`, `cli_models.py`, `cli_ops.py`, `cli_vision.py`, `cli_voice.py`, `cli_tools.py`, `cli_ui.py`), gateway (`server/app.py`, `server/chat_proxy.py`, `server/routes_sessions.py`, `server/routes_multimodal.py`, `server/routes_ui.py`), Companion UI (`ui/mascots.py`, `ui/packs/`, `ui/static/`), guardrailed tools, shared benchmarks (`benchmarks/_common.py`) |

## Common Commands
```powershell
# Editable dev install (Windows PowerShell; activate .venv first)
pip install -e ".[dev]"

# Lint & tests
ruff check src tests
pytest -v

# Everyday CLI workflow
nadia probe
nadia models list
nadia sidecars stack
nadia backend install ik_llama --prebuilt --gpu-backend opencl-adreno
nadia search "Snapdragon X Plus NPU TOPS"
nadia run qwen2.5-1.5b-qnn --web-search --prompt "What is the Snapdragon X Plus NPU rated in TOPS?"
nadia run llama-3.2-3b-q4 --spec-type ngram-mod --kv-quant q4_0 --prompt "Refactor this function..."
nadia run bitnet-b1.58-2b4t-tq2 --prompt "Explain memory bandwidth."
nadia serve olmoe-1b-7b-q4 --repack off --host 127.0.0.1 --port 8080
nadia serve qwen3-30b-a3b-q2 --offload moe-hybrid --host 127.0.0.1 --port 8080
nadia sessions list
nadia sessions delete <session-id>
nadia bench llama-3.2-3b-q4 --url http://127.0.0.1:8080 --duration-min 1
nadia quality llama-3.2-3b-q4 --url http://127.0.0.1:8080 --min-pass-rate 0.65
nadia vision archive --session demo --turns "The secret port is 54321."
nadia vision recall "secret port" --run-ocr
nadia voice setup --tier 16gb   # or omit --tier to auto-detect (4gb defaults preserved)
nadia voice chat --url http://127.0.0.1:8080 --model qwen3.5-2b-mtp-q4
nadia voice speak "Hello from NADIA." --out hello.wav --play
nadia voice turn hello.wav --url http://127.0.0.1:8080 --out reply.wav --play
nadia tools list
nadia tools exec list_files --args '{"folder":"Downloads"}'
nadia tools audit --limit 20
nadia tools lifecycle
nadia tools unload
nadia golden qwen3.5-2b-mtp-q4 --url http://127.0.0.1:8080
nadia ui open --url http://127.0.0.1:8080
nadia ui mascot list
nadia ui mascot init my-fox --mode pixel_grid
nadia ui mascot validate ~/.nadia/mascots/my-fox/mascot.json
nadia connectors templates
nadia connectors discover sure --base-url http://192.168.1.48:3002 --allow-lan --save-draft
nadia connectors list
nadia connectors validate sure
nadia connectors test sure
nadia connectors enable sure
nadia connectors discover-lan
nadia bench-ctx gemma-4-e2b
nadia voice voices
nadia pool status
nadia peer status
nadia forge recipes
nadia docs add <file>
nadia docs list
nadia docs search "<query>"
nadia docs stats
nadia mcp list
nadia mcp serve
nadia agents list
nadia agents catalog
nadia agents install cooking-expert
nadia schedule list
nadia docker catalog
nadia docker expose homeassistant
nadia profiles list
nadia backup export <out.nbak>
nadia doctor
nadia service generate
nadia pack init <name>
nadia ide-config
nadia eval <model-a> <model-b>
nadia memory list
nadia memory web-cache
nadia memory handbook "<query>"
nadia serve gemma-4-e2b --serve-only --host 0.0.0.0 --port 8080 --node-name "Living Room Laptop"
nadia pair
nadia apps status
nadia apps sync
nadia apps validate
nadia installer status
nadia installer validate
nadia installer rescue-plan
nadia frontier status
nadia frontier golden-v3
nadia frontier cross-check "<claim>"
```

## Critical Engineering Invariants & Pitfalls
1. **Honest Metrics Only**: Always label formula projections as `Est tok/s*` (bandwidth / active weights). Never present estimates as measured benchmarks.
2. **Qualcomm Hexagon NPU (`qnn`) Plugin EP**: `onnxruntime-qnn >= 2.9` + `onnxruntime-genai >= 0.20` require calling `og.register_execution_provider_library("QNNExecutionProvider", path_to_onnxruntime_providers_qnn_dll)` (NOT `QnnHtp.dll`).
3. **Windows Adreno GPU**: Use `--gpu-backend opencl-adreno` (`ggml-org/llama.cpp b13721`). Keep Vulkan opt-in on Windows Adreno drivers because `llama-bench` Vulkan hung during shader init.
4. **Tight-RAM Defaults**: `llama-server` uses `-np 1` (single slot instead of 4), `-fa on`, `-ctk q8_0 -ctv q8_0`, default CPU threads capped to `<= 6` (measured Snapdragon X Plus sweet spot), and `--no-repack` when `disk_gb > 1.25 and disk_gb * 2.0 > available_ram_gb`.
5. **Mixed & GPU Binary Selection**: Use `--offload mixed --gpu-layers N` (or `--offload igpu|dgpu|moe-hybrid`). `BackendManager` automatically selects GPU subdirs (`ik_llama_opencl_adreno`) when `prefer_gpu=True` and CPU subdirs otherwise.
6. **OpenCL Adreno MoE Invariant**: On `ggml-org/llama.cpp b13721`, passing `--moe-cache-mib` to `ik_llama_opencl_adreno` crashes inside `ggml-opencl/repack.cpp` (`line 190`/`2092`). `IkLlamaAdapter` omits `--moe-cache-mib` on OpenCL binaries while keeping `--cpu-moe` and `-ngl`; `planner.py` also caps default `gpu_layers=8` for `> 6 GiB` MoE models and selects `-ctk f16 -ctv f16` for smaller OpenCL MoEs. CPU `mmap` (`--offload cpu`) remains faster on unified-RAM Snapdragon X Plus.
7. **Phase 2–3 Gateway Endpoints & Optional `zstd`**: Use `GET/POST/DELETE /nadia/sessions` (`codec=lossless|kvtc`, `compression=auto|zstd|zlib`) and `GET /nadia/moe-telemetry`. Install `nadia-memory[zstd]` for optional fast lossless `NKV3` `.nkv` saves (falls back to `NKV1` `zlib` automatically).
8. **QNN Model Cache, Sliding Windows & Legacy Export Guard**: `qnn.py` caches loaded `(model, tokenizer, max_ctx, window_size)` handles in-process (warm load `0.0s`), auto-detects Llama-3/Phi-3/ChatML templates, supports multi-turn `messages`, pads `max_length` for sliding-window context binaries, and raises a clear `ValueError` (returned as HTTP `422` by the gateway) on legacy `past_key_%d_in` Qualcomm AI Hub exports (`llama-3.2-3b-qnn`).
9. **Thinking Toggle (`Gemma 4` + `Qwen3.5`)**: Send **both** `"think": false` and `chat_template_kwargs: {"enable_thinking": false}` when `supports_thinking_toggle and thinking_disabled` — otherwise `Gemma 4 E2B/E4B` narrate reasoning inside `content` and drop from `4/4` to `1/4–2/4` on tool calling.
10. **SSE Tool-Call Proxy (`StreamConsumed`)**: Never call `resp.aiter_lines()` twice or switch to `aiter_bytes()` inside `_stream_proxy()`; use a single `aiter_lines()` iterator with a `passthrough` flag.
11. **Guardrailed Tools & Default Auto Search**: `nadia serve` enables default assistant prompt, guardrailed tools (`~/.nadia/tool_audit.jsonl`, `Desktop`/`Documents`/`Downloads` sandbox, SSRF protection, `--allow-side-effects` opt-in), and `web_search_mode="auto"` for `<= 4B` models. `nadia quality` explicitly passes `web_search=False, assistant_tools=False, use_default_prompt=False`.
12. **Windows PDH Counters**: `psutil.swap_memory()` can raise `RuntimeError` inside restricted environments. Always guard it with `try/except (RuntimeError, OSError)`.
13. **Windows Loopback Tests**: `fastapi.testclient.TestClient` can hang on `anyio` `socketpair()` inside sandboxes. Prefer in-process Starlette `Request` coroutine tests.
14. **Catalog Accuracy**: `gemma-4-e4b` is `dense` with Per-Layer Embeddings (PLE), NOT sparse MoE.
15. **Never Commit Artifacts**: Do not commit `.gguf`, `.onnx`, `.bin`, `.venv/`, or `~/.nadia/`.
16. **ZERO GitHub Actions Workflows**: Never add `.github/workflows/*.yml` files in any repo (CI costs real money).
17. **PowerShell 5.1**: Avoid `&&` and `||`; chain commands with `;` and check `$LASTEXITCODE`.
18. **Platform Scope**: Linux and Windows are supported first; keep macOS clearly marked as a planned milestone.
19. **Release & Performance-Impact Benchmark Sweep Rule**: On **every new release** AND **after any change that could impact performance** (inference backends, gateway/SSE proxy, prompt assembly, KV/memory, or UI polling/rendering), run `python benchmarks/run_v05_tiered_ui_context.py --release <ver> --out docs/benchmarks/results/snapdragon_x_plus_<ver>_all_models.json` and update `README.md`, `docs/BENCHMARKS.md`, and `docs/benchmarks/results/` with the fresh measured numbers.
20. **GitHub Release Publishing Rule**: On **every release** across `NADIA` and the 6 standalone layer repos, **always publish a GitHub Release** via `gh release create <tag> --title "<title>" --notes "<notes>"` (not just `git push --tags`) so releases appear under GitHub Releases.
21. **UI Screenshot Refresh Rule**: Whenever you make a visible UI change (layout, panels, modals, Simple/Pro views, widgets, themes, or mascots), refresh the affected screenshots in `assets/` (and update `README.md` if new panels/modes are added) against an isolated temp `NADIA_STATE_DIR` with zero personal data. **Always prefer the built-in webview browser** for UI checks and screenshots rather than assuming an external Google Chrome installation/profile (users may use other browsers such as Vivaldi).

## Repository Docs & Skills
- [docs/SETUP.md](docs/SETUP.md) — Full installation, runtime setup, standalone layer adoption, and troubleshooting
- [docs/QA_GUIDE.md](docs/QA_GUIDE.md) — Step-by-step multi-mode manual QA guide & hardware sign-off checklists (verified by `tests/test_phase21_qa_guide.py`)
- [docs/BENCHMARKS.md](docs/BENCHMARKS.md) — Reproducible real-world benchmarks vs. raw `llama.cpp` and `onnxruntime-genai`
- [docs/HONEST_EVALUATION_REPORT.md](docs/HONEST_EVALUATION_REPORT.md) — Phase 24 independent honest evaluation, A1–A7 ablations, explicit trade-offs & limitations (`tests/test_phase24_honest_audit_integrity.py`)
- [docs/PERFORMANCE_ARCHITECTURE.md](docs/PERFORMANCE_ARCHITECTURE.md) — Deep dive into where all N.A.D.I.A. speed and memory gains come from (and honest trade-offs)
- [docs/benchmarks/GOLDEN_DATASET.md](docs/benchmarks/GOLDEN_DATASET.md) — 20-case Golden Assistant Dataset & Hot/Cold tool calling (`81.5%` smaller prompt, `7` models `20/20`!)
- [docs/ROADMAP.md](docs/ROADMAP.md) — Phased roadmap covering Phases 1–7, Pre-Phase 8 polish, Phases 8–15 (incl. Independent Persona Agents & Guided Docker Services), and macOS
- [docs/NEXT_PHASES_PLAN.md](docs/NEXT_PHASES_PLAN.md) — Detailed engineering blueprint for Phases 6A/6B/6C, Pre-Phase 8 UI `tok/s` & cleanup, Phases 8–15 (Persona Agents + creation skill + Agents tab, Guided Docker Launcher + Monitor + Exposure Advisor), open gates & macOS
- [docs/reviews/README.md](docs/reviews/README.md) — External architecture & code review tracker
- Workspace skills under `.agents/skills/`:
  - `nadia-deploy-and-run` — Probe, select model/backend, install, run/serve with optional web search
  - `nadia-benchmark-and-compare` — Apples-to-apples measured benchmarking against other local tools
  - `nadia-embed-layers` — Embed individual N.A.D.I.A. layers into external Python apps
  - `nadia-troubleshoot-edge` — Fix tight-RAM stalls, QNN EP registration, Adreno Vulkan hangs, and Windows PDH issues
  - `nadia-daily-assistant` — Use COLD daily skills (`morning_briefing`, `manage_checklist`, `save_recipe`, smart edit/merge, `nadia-vision` auto-compact)
  - `nadia-calendar-connector` — Manage `local`/`ics`/`google`/`caldav` calendars with writable OAuth/CalDAV & duplicate merge
  - `nadia-integrations-setup` — Honest step-by-step setup for Google OAuth, CalDAV, `.ics`, voice, OCR & tools
  - `nadia-custom-tools-and-widgets` — Create safe custom tools (`formula`/`http_get`/`text_template`) & smart dense grid widgets
  - `nadia-integrate-your-service` — 3-layer endpoint discovery & least-privilege self-hosted connector creation (`sure.am`, Firefly III, Mealie, n8n, OpenAPI)
  - `nadia-smart-home-and-household` — Home Assistant guardrails, LAN discovery, Recipes Hub, Budgeting, opt-in Cloud APIs & `nadia bench-ctx`
  - `nadia-local-docs-and-vision` — Zero-RAM SQLite FTS5 RAG (`nadia docs`) & native `--mmproj` vision chat with transient OCR fallback
  - `nadia-persona-agents` — Create/manage lightweight persona agents (`~1–2 KB` JSON manifests) from chat or the `Agents` UI tab
  - `nadia-docker-services` — Explain, draft (loopback/mem-capped), monitor & safely expose self-hosted Docker Compose services

## Household Workspace UI Endpoints (`v2.0.0`)
- `GET /ui` — Offline zero-CDN workspace (`Auto | Lite | Full` RAM-tiered UI; supports `?settings=<tab>` for the two-pane Settings modal and `?customize=1` for the two-pane Customize Companion modal with live mascot stage & color swatches)
- `GET / POST /nadia/ui/prefs` — Persists mascot, theme, widgets, `widget_sizes`, `auto_sort_widgets`, `ui_tier`, `voice_silence_s`, `auto_compact_pct`, `allow_calendar_writes`
- `GET /nadia/ui/widgets` — Live RAM/CPU/Model/Location/Weather (5-day forecast)/Calendar/Tasks/Tools + Context Window telemetry + categorized Home Assistant (`summarize_ha_entities`) & generic read-only `connector_widgets`
- `POST /nadia/ui/ha/action` — Direct Home Assistant widget/modal control (`turn_on`/`turn_off`/`toggle`) respecting connector `enabled`/`allow_writes` flags and invalidating cached widget state
- `GET /nadia/ui/models` — Hardware-aware model list (filters by host RAM tier/NPU rather than temporarily low free RAM; includes `total_params_b`, `active_params_b`, `max_context`, `tasks`, and `best_for` tooltip metadata for UI search, sort, and task filtering)
- `GET / POST / PUT / DELETE /nadia/ui/tasks` — Local tasks, reminders, shopping lists & notes (with floating editable/draggable/resizable modal)
- `GET / POST / DELETE /nadia/ui/calendar/events` — Multi-provider calendar events (`Month`/`Week`/`Day`/`Schedule`)
- `POST /nadia/ui/calendars/permission` — Live `Allow Connected Calendar Writes` toggle (`google` / `caldav`)
- `POST /nadia/ui/calendars/google/oauth-url` & `/exchange` — In-browser Google OAuth read+write wizard
- `POST /nadia/ui/context/optimize` — Optimal KV/context sizing advisor (auto-compacts via `nadia-vision` at `82%`)
- `POST /nadia/ui/tools/custom` & `/generate` — Safe custom tool creation & local-AI draft generation
- `GET / POST / DELETE /nadia/ui/connectors` — Phase 7 self-hosted service connector CRUD (`/discover`, `/import-openapi`, `/{id}/test`, `/{id}/toggle`, `/{id}/secret`, `/{id}/widget`)
- `GET /nadia/ui/discover-lan` — Bounded ARP-aware full `/24` LAN discovery for self-hosted services
- Natural-language Home Assistant control (`ha_execute_actions`, `ha_control_by_name`) filters to controllable domains before matching, separates categories (`light`, `media_player`, `sensor`/`binary_sensor`, `switch`, `fan`, `climate`, `lock`, `cover`, `scene`, `script`), supports multi-action commands with pronoun resolution, bulk `"all"` control, ambiguity clarification prompts, and LLM-assisted fuzzy matching
- `GET / POST / DELETE /nadia/ui/recipes` — Recipes Hub (`/{id}/scale`, `/{id}/to-shopping`)
- `GET / POST / DELETE /nadia/ui/budget` — Household expense ledger (`/summary`)
- `GET / POST / DELETE /nadia/ui/cloud-providers` — Opt-in Cloud Frontier LLM API providers (`cloud:<provider>/<model>`)
- `GET / POST / DELETE /nadia/ui/docs` — Phase 8 SQLite FTS5 Local Document RAG (`/upload`, `/search`) & transient OCR fallback / `--mmproj` vision chat
- `GET / POST / DELETE /nadia/ui/mcp` — Phase 9 MCP server registry (`/{id}/test`)
- `GET / POST / PUT / DELETE /nadia/ui/agents` & `/nadia/ui/schedules` — Phase 10 persona agents (`/{id}/clone`, `/{id}/toggle`), `X-NADIA-Agent`/`X-NADIA-Agent-Handoff` headers & PWA (`/ui/manifest.json`, `/ui/sw.js`)
- `GET / POST /nadia/ui/docker/*` — Phase 11 Docker catalog, container monitor (`/containers`), loopback Compose draft (`/draft`), confirmation-gated `/action`, and `/exposure-guide`
- `GET / POST / DELETE /nadia/ui/profiles` & `POST /nadia/ui/privacy/redact-preview` — Phase 13 household member profiles & outbound PII/secret redactor
- `POST /nadia/hibernate`, `/nadia/wake`, `GET /nadia/hibernate/status`, `/nadia/governor`, `/nadia/doctor` — Phase 14 edge appliance controls
- `POST /v1/completions` — Phase 15 OpenAI-compatible FIM autocomplete bridge
- `GET / POST / PUT / DELETE /nadia/ui/learned-memory`, `/nadia/ui/core-card`, `/nadia/ui/correction-rules`, `/nadia/ui/feedback`, `/nadia/ui/web-cache`, `/nadia/ui/handbook/search`, `POST /nadia/ui/a2ui/action` — Phase 16 adaptive learning (`ask`/`auto`/`off`, zero hidden telemetry), `a2ui/v1` declarative cards, Hot/Cold web cache & offline handbook
- `GET /nadia/node/info`, `GET /nadia/pair/qr` (`?format=json|svg`), `POST /nadia/pair/verify` — Phase 17 `--serve-only` appliance mode, `X-NADIA-Client-Caps` offload & 5-second QR pairing
- `GET /nadia/client/bootstrap` — Phase 19 thin-client single-round-trip bootstrap for Tauri v2 Desktop & Capacitor Mobile (plus fixed preset grid widgets `1×1`/`2×1`/`2×2` and responsive small-screen dock hiding)
- `GET /nadia/ui/onboarding/plan` & `POST /nadia/ui/onboarding/complete` — Phase 20 zero-CLI visual first-run setup wizard (`?welcome=1`) & old-hardware rescue planner; direct Docker `POST /nadia/ui/docker/action` supports `auto_draft=True` for `Run App` / `Deploy (Up)`
- `GET /nadia/frontier/status`, `POST /nadia/frontier/cross-check`, & `X-NADIA-Context-Guard` — Phase 22 frontier small-model toolkit: unconditional hard-ceiling hierarchical context guard (progressive working-turn shrinking, `220`-char word-boundary anchors, BM25 single-turn doc compression), GBNF grammars (`grammar_mode=tool_call|json|a2ui`), opt-in 2-pass reflection (`verify_pass` / `X-NADIA-Verify: 1`), multi-source citation cross-checker (`cross_check_claim` COLD tool), and Golden v3 (`36/36`)
- `GET /nadia/ui/agents/catalog` & `POST /nadia/ui/agents/catalog/{agent_id}/install` — Phase 23 opt-in catalog of 17 specialist persona agents (`0 MB` idle, lazy `28×28` 6-state pixel-art mascots under `src/nadia/ui/packs/specialists/*.json`, `?include_specialists=1` on `/nadia/ui/mascots`, COLD tools `list_prebuilt_agents`/`install_prebuilt_agent`)
- `GET /nadia/ui/agents/tasks`, `POST /nadia/ui/agents/tasks`, `GET/DELETE /nadia/ui/agents/tasks/{id}`, `POST /nadia/ui/agents/tasks/{id}/cancel`, `GET /nadia/ui/agents/artifacts*`, `GET /nadia/ui/agents/artifacts/{id}/pdf`, `POST /nadia/ui/schedules/{agent_id}/{schedule_id}/{run,toggle}` — Phase 26 autonomous background agent tasks (`max_concurrent=1`), live `30s` scheduler loop, durable Markdown research reports/artifacts (`~/.nadia/agent_artifacts/`) with strictly on-demand PDF export, chat Persona Selector, always-fresh 0-context persona switching, and strict `ToolPolicy.allowed_tools` enforcement
- `GET /nadia/ui/onboarding/plan`, `POST /nadia/ui/onboarding/run-benchmarks`, `GET /nadia/ui/onboarding/benchmarks`, `POST /nadia/ui/onboarding/complete` — Phase 27 5-step guided initial setup wizard (`llm_only` vs `with_services` RAM reserve, suggested specialists *Docky*/*Aegis*/*Ping*/*Lumen*/*Byte*/*Scout*, live Context & Anti-Hallucination shootout `src/nadia/bench/setup_eval.py`, 5 run modes `full_simple|full_pro|lite|serve|headless`, `★ Recommended` model + mascot/theme pickers) & separate `NadiaServer`/`NadiaClient` packages (`installers/windows/`, `installers/linux/`, `installers/macos/`)
