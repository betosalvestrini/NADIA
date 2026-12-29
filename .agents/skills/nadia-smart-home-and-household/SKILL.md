---
name: nadia-smart-home-and-household
description: Control Home Assistant safely, scan LAN for self-hosted services, manage structured recipes (with scaling & shopping list sync), track household budgets/expenses, and use opt-in cloud frontier LLM APIs.
---

# N.A.D.I.A. — Smart Home, Household Operations & Cloud Providers (Phase 5)

## 1. Home Assistant (Guardrailed Smart Home)
- Set `HA_URL` and `HA_TOKEN` env vars (or store the token in the `0600` local vault via **Settings → Integrations → Connected Services** using the `homeassistant` blueprint).
- Read tools (`ha_list_entities`, `ha_get_state`) are always safe and read-only.
- Write tool (`ha_call_service`) is blocked unless `--allow-side-effects` is enabled.
- Sensitive domains (`lock`, `alarm_control_panel`, `cover`) always return `[CONFIRMATION REQUIRED]` until the user explicitly confirms.

## 2. LAN Self-Hosted Service Discovery
- CLI: `nadia connectors discover-lan` (or `--host 192.168.1.48`).
- UI: **Settings → Integrations → Scan LAN Services** (`GET /nadia/ui/discover-lan`).
- Tool: `discover_lan_services`.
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
- Run `nadia bench-ctx <model-id>` to empirically sweep `4K → 8K → 16K → 32K → 64K` and stop automatically when `tok/s` drops `> 15%` or RSS approaches `80%` of RAM.
