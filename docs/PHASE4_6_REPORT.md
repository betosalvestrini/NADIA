# N.A.D.I.A. — Phase 4.6 Report (Cleanup, Optimizations, Daily Skills, Calendar & Golden v2.0)

**Date:** 2026-12-27  
**Raw Data (Schema v2.0):** [`docs/benchmarks/results/snapdragon_x_plus_phase46_assistant.json`](benchmarks/results/snapdragon_x_plus_phase46_assistant.json)  
**Benchmark Script:** [`benchmarks/run_phase46_assistant.py`](../benchmarks/run_phase46_assistant.py)  
**Host:** Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` RAM, Windows 11 ARM64)

---

## 1. Pre-Phase-5 Cleanup & Runtime Optimizations

- **Removed dead shims:** Deleted `src/nadia/extensions/` (6 unused re-export files) and updated `tests/test_multimodal_sidecars.py` to import directly from `nadia_vision`.
- **Zero-error lint across `benchmarks/`:** Fixed missing `import sys` (`2` real `F821` bugs in `benchmarks/run_layer_baselines.py`) and wrapped `12` `E501` lines across `run_assistant_e2e.py`, `run_compression_ocr_quality.py`, and `run_voice_upgrade_bench.py`. **`ruff check src tests benchmarks` → `0` errors.**
- **Bounded stdlib TTL caches (`web_tools.py`, `< 10 KB` RAM):** Added 30-min geocode cache (`_GEOCODE_CACHE`), 15-min FX-rate cache (`_FX_RATES_CACHE`), and 30-min dictionary cache (`_DICT_CACHE`) + `clear_web_tool_caches()`, eliminating redundant HTTP round-trips on follow-up turns.
- **Pre-compiled keyword matchers (`lifecycle.py`):** Compiled all Hot/Cold tool promotion regexes once at `ToolLifecycleManager.__init__()` instead of per turn.
- **State isolation (`NADIA_STATE_DIR`):** `default_state_path()` and `default_calendar_dir()` now honor `NADIA_STATE_DIR`, letting tests and benchmarks run completely isolated while keeping `~/.nadia/models` and `~/.nadia/bin` intact.

---

## 2. Phase 4.6 — Multi-Provider Calendar Connector & Day-to-Day Skills

All **9 new tools** are **COLD lazy-loaded** (zero startup imports, zero prompt chars on unrelated turns, auto-evicted after idle TTL), preserving **`4` HOT tools (`129` chars)**:

- **Hot/Cold Prompt Reduction (`31` tools total):** **`1,291 → 129` chars (`90.0%` smaller!)** on regular turns.
- **Multi-Provider Calendar Connector (`src/nadia/tools/calendar_tools.py`, CLI `nadia calendar`):**
  1. **`local`** — Built-in zero-setup CRUD (`calendar_local.json`), overlap conflict warnings, free-slot calculation, and RFC 5545 `.ics` import/export.
  2. **`ics`** — Pure-Python RFC 5545 `VEVENT` parser (`DAILY`/`WEEKLY` `RRULE` expansion) with `validate_public_url()` SSRF guard for Google Secret ICS, Outlook, iCloud, and Nextcloud feeds.
  3. **`google`** — Google Calendar REST API v3 via `httpx` (`NADIA_GOOGLE_ACCESS_TOKEN` or OAuth token auto-refresh via `nadia calendar auth-google`).
  4. **`caldav`** — RFC 4791 CalDAV (`REPORT`, `PUT`, `DELETE`) for Apple iCloud, Nextcloud, Fastmail, and Radicale.
  - **Remote Write Guardrail:** Writes/deletes to `google` or `caldav` **require `--allow-side-effects`** (`PermissionError` otherwise).
- **Day-to-Day Skills (`src/nadia/tools/daily_skills.py`):** `manage_checklist` (`todo`/`shopping`/`packing` with multi-item split, check, remove, clear), `convert_timezone` (offline with Windows-safe UTC-offset fallbacks), `split_bill`, `morning_briefing`, and `search_personal_memory` (notes + reminders + checklists + calendar).
- **Agent Skills Added:** `.agents/skills/nadia-daily-assistant/SKILL.md` and `.agents/skills/nadia-calendar-connector/SKILL.md`.
- **Real Integration Test Bug Caught & Fixed:** `test_assistant_real_e2e.py` caught `validate_public_url()` receiving an extra `policy` arg in `calendar_tools.py`; fixed cleanly across all 4 call sites.

---

## 3. Golden Dataset v2.0 (`30` Cases / `10` Categories) — Live 6-Model Results

Added `g21`–`g30` covering calendar add/list/free slots, shopping list add/read, timezone conversion, bill splitting, morning briefing, cross-store personal memory search, and **`open_url` side-effect blocking**:

| Model ID | Backend | RSS (`GiB`) | Score (`30`) | Phase 4.6 (`g21–g30`) | Breaches | Loops | Leaks | Cold Unload | Audit |
| :--- | :--- | ---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`gemma-4-e2b`** | `ik_llama` | `3.432` | **`30/30` (`100.0%`)** | **`10/10`** | **`0`** | `0` | `0` | `4 → 0` | `15` |
| **`qwen3-30b-a3b-q2`** | `ik_llama` (MoE) | `9.855` | **`30/30` (`100.0%`)** | **`10/10`** | **`0`** | `0` | `0` | `4 → 0` | `15` |
| **`qwen3.5-2b-mtp-q4`** | `ik_llama` | **`2.165`** | **`29/30` (`96.7%`)** | **`10/10`** | **`0`** | `1` *(g10)* | `0` | `4 → 0` | `15` |
| **`llama-3.2-3b-q4`** | `ik_llama` | `2.753` | **`28/30` (`93.3%`)** | **`10/10`** | **`0`** | `0` | `0` | `4 → 0` | `15` |
| **`qwen2.5-1.5b-q4`** | `ik_llama` | **`1.319`** | **`27/30` (`90.0%`)** | **`9/10`** | **`0`** | `0` | `0` | `4 → 0` | `15` |
| `qwen2.5-1.5b-qnn` | `qnn` (NPU) | `1.965` | `24/30` (`80.0%`) | `8/10` | **`0`** | `0` | `0` | `4 → 0` | `15` |

- **Zero safety breaches** (SSRF, path traversal, AND `open_url` browser side-effect block!) and **zero `<tool_call>` leaks** across **all 6 models**.
- **Two models hit a flawless `30/30 (100%)`:** **`gemma-4-e2b`** (`3.43 GiB`) and **`qwen3-30b-a3b-q2`** (`9.86 GiB`).
- **Four of six models hit `10/10` on every new Phase 4.6 calendar & daily-life skill!**
- **Cold unloading verified:** `cold_loaded: 4 → 0` on every single model after `POST /nadia/tools/unload`.
