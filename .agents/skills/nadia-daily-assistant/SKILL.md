---
name: nadia-daily-assistant
description: Use N.A.D.I.A.'s COLD lazy-loaded day-to-day assistant skills (daily briefing, checklists, timezone conversion, bill splitting, cross-store personal memory search) with zero permanent RAM overhead.
---

# N.A.D.I.A. Day-to-Day Assistant Skills

Use this skill when interacting with or extending N.A.D.I.A.'s everyday personal assistant features without bloating small-model prompts.

## Built-in COLD Tools (Lazy-Loaded, Auto-Evicted)
All skills load only when matched by keywords or called directly via `nadia tools exec` / `POST /v1/chat/completions`:
- `morning_briefing(location)` — Combines today's date, live weather + umbrella advice, calendar events, active reminders, and pending checklists.
- `manage_checklist(action, list_name, item)` — Manages named checklists (`todo`, `shopping`, `packing`); supports comma/`and` multi-item additions, `list`, `check`, `remove`, and `clear_done`.
- `convert_timezone(time_str, from_tz, to_tz)` — Offline city/IANA conversion with built-in Windows-safe UTC-offset fallbacks.
- `split_bill(total, people, tip_percent, currency)` — Exact bill/tip/per-person math.
- `save_recipe(title, ingredients, instructions)` — Saves structured recipes with complete ingredients and step-by-step instructions to local notes (searchable & editable in the draggable/resizable floating Notes modal).
- `update_note`, `update_reminder`, `manage_checklist("edit")` — Intelligent fuzzy editing and merging without extra confirmation; **only delete operations require explicit confirmation**.
- `search_personal_memory(query)` — Fast case-insensitive search across notes, reminders, checklists, and local calendar events.

## Voice & Context Automation (`v0.5.0`)
- **Mic silence auto-send**: Click the mic icon beside Send; audio stops and sends automatically after `voice_silence_s` seconds of silence (default `5s`, configurable in **Settings → Widgets**).
- **Context Window Meter & Auto-Compact**: Live token bar above composer (`POST /nadia/ui/context/optimize`) automatically archives older turns into `nadia-vision` PNG pages at `auto_compact_pct` (default `82%`).

## Quick Commands
```powershell
nadia tools lifecycle
nadia tools run "Give me my daily briefing for Madrid"
nadia tools run "Add oat milk and espresso beans to my shopping list"
nadia tools run "Split $120 between 4 people with a 15% tip"
nadia tools run "What is 3:00 PM New York time in Madrid?"
nadia tools unload
```

## State Isolation
Set `NADIA_STATE_DIR` to isolate `assistant_state.json`, `calendar_local.json`, and `calendars.json` during testing or multi-profile runs without touching `~/.nadia/models`.
