---
name: nadia-smart-home-and-household
description: Control Home Assistant safely, scan LAN for self-hosted services, manage structured recipes (with scaling & shopping list sync), track household budgets/expenses, and use opt-in cloud frontier LLM APIs.
---

# N.A.D.I.A. — Smart Home, Household Operations & Cloud Providers (Phase 5)

## 1. Home Assistant (Guardrailed Smart Home)
- Set `HA_URL` and `HA_TOKEN` env vars (or paste the token into the inline API key field on the **Home Assistant** card under **Settings → Integrations → Connected Services** using the `homeassistant` blueprint; stored in the `0600` local vault).
- Read tools (`ha_list_entities`, `ha_get_state`) are always safe and read-only. `ha_list_entities` accepts category aliases (`"lights"`, `"tv"`, `"sensors"`, `"switches"`) and reports category counts.
- Write tools (`ha_call_service`, `ha_execute_actions`, `ha_control_by_name`) are blocked unless **Enable** + **Writes On** are active on the Home Assistant connector card (or `--allow-side-effects` is passed).
- Sensitive domains (`lock`, `alarm_control_panel`, `cover`) always return `[CONFIRMATION REQUIRED]` until the user explicitly confirms.
- **Natural-language routing (`ha_execute_actions`):**
  - Filters to controllable domains (`light`, `switch`, `fan`, `media_player`, `climate`, `scene`, `script`, `cover`, `lock`, `input_boolean`) before matching so `event.*`, `update.*`, `sensor.*`, etc. never appear as control candidates.
  - Separates device categories automatically (`lights`/`lamps` → `light`, `tv`/`speaker`/`media` → `media_player`, `sensors`/`temp`/`motion` → `sensor`/`binary_sensor`, `switches`/`plugs` → `switch`, `ac`/`thermostat` → `climate`, `locks` → `lock`, `blinds`/`garage` → `cover`).
  - Supports **multi-action commands** (`"turn it off and turn on the living room light"`), split phrasing (`"turn it off"`), **pronoun resolution** from prior turns, **bulk `"all"` control** (`"turn on all the lights in living room"`), **ambiguity clarification prompts** on close/tied matches, and **LLM-assisted fuzzy matching** when no lexical match hits.
  - Gateway bypasses LLM paraphrasing on `ha_control_by_name` / `ha_execute_actions` so small local models cannot contradict executed actions.
- **Dashboard Widget & Modal:** Enabling **Widget On** on the Home Assistant card renders a `2×` card summarizing lights/TV/switches/sensors (`summarize_ha_entities`) with quick toggle rows and an **Expand** modal backed by `POST /nadia/ui/ha/action`.

## 2. LAN Self-Hosted Service Discovery
- CLI: `nadia connectors discover-lan` (or `--host 192.168.1.48`).
- UI: **Settings → Integrations → Add Service / Scan LAN → Scan LAN Services** (`GET /nadia/ui/discover-lan`).
- Tool: `discover_lan_services` — scans active ARP neighbors (`arp -a` / `/proc/net/arp`) with full `/24` subnet fallback.
- Built-in homelab blueprints: `homeassistant`, `jellyfin`, `pihole`, `paperless-ngx`, `nextcloud`, `sure`, `firefly-iii`, `mealie`, `n8n`.

## 3. Recipes Hub & Household Budgeting
- **Recipes** (`#viewTasks → Recipes`): `list_recipes`, `scale_recipe`, `add_recipe_to_shopping_list`.
- **Budget** (`#viewTasks → Budget`): `add_expense`, `budget_summary`, plus `import_receipt_text()` for OCR receipts from `nadia-vision`.
- API endpoints: `/nadia/ui/recipes`, `/nadia/ui/budget`.

## 4. Opt-In Cloud Frontier LLM API Providers (Local-First Default)
- Configure `openai`, `gemini`, `anthropic`, or `custom` under **Settings → Integrations → Cloud Frontier LLM Providers** (or env vars `OPENAI_API_KEY`, `GEMINI_API_KEY`, `ANTHROPIC_API_KEY`).
- Keys are stored locally in `0600` `~/.nadia/cloud_secrets.json` and never returned by any API.
- Route a single chat request to a cloud model by passing `"model": "cloud:openai/gpt-4o-mini"` (or `cloud:gemini/...`, `cloud:anthropic/...`) to `/v1/chat/completions`. Local inference remains the default.

## 5. High-End Hardware (`> 16 GB` RAM) & Context Scaling Benchmark
- `nadia-profiler` detects `16gb+`, `32gb`, and `64gb+` RAM tiers and discrete GPU VRAM (`nvidia-smi` / `AdapterRAM`).
- Run `nadia bench-ctx <model-id>` to empirically sweep `4K → 128K` (and scale context sizing up to `1M` / `1,048,576` tokens on capable hosts with 1M-native models), stopping automatically when `tok/s` drops `> 15%` or RSS approaches `80%` of RAM.
