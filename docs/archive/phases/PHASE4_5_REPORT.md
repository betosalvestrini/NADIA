# N.A.D.I.A. — Phase 4.5 Report (Interactive Companion UI & Custom Mascot Packs)

**Date:** 2026-12-27  
**Validation Gate:** **`PASSED`** (`+6.14 MB` UI overhead vs `<= 80.0 MB` cap, `42.86 KB` offline bundle, all 6 animation states synced, live custom pack hot-load verified)  
**Test Suite:** **`73/73` passing** (`NADIA`, `+7` new Phase 4.5 tests) · **`0` lint errors** · **Zero GitHub Actions workflows**  
**Raw Data:** [snapdragon_x_plus_phase45_ui.json](benchmarks/results/snapdragon_x_plus_phase45_ui.json) · **Benchmark Script:** [benchmarks/run_phase45_ui.py](../benchmarks/run_phase45_ui.py)

---

## 1. Plain-English Summary

Phase 4.5 gives N.A.D.I.A. a cozy, zero-bloat **animated `28×28` pixel-art companion window** starring **Mochi** (default ginger Shiba Inu modeled after `assets/logo.jpg`) and **Latte** (white cream Shiba Inu) — served straight from the existing local gateway with **zero external CDNs, zero Node/Electron bloat, and zero paid cloud dependencies**:

- **Reacts live to what N.A.D.I.A. is doing:** `idle` (tail wag + friendly blink), `listening` (6 glowing cyan orbital dots matching the repo logo!), `thinking` (glancing + rising thought dots), `searching` (sparkling pixel magnifying glass when running tools, web search, or OCR), `speaking` (mouth & tail synced to real TTS audio RMS!), and `sleep` (snoozing with crisp 4×4 pixel `Z` after inactivity or RAM pressure).
- **100% customizable without touching core code:** Switch between **Mochi** (`pumpkin-spice-mochi` default orange/brown theme), **Latte** (dark `vanilla-latte` theme), or user-supplied mascot packs (`pixel_grid` JSON or `sprite_sheet` PNG/WebP/GIF), **6 themes**, **7 pixel accessory overlays** (including the iconic **`visor` — Cyber Visor (Logo)**, `scarf`, `glasses`, `headphones`, `crown`, `bandana`), persona name/flavor, and sleep timeout — saved atomically to `~/.nadia/ui_prefs.json`.
- **Dual Chat + Browser Voice:** Click **Talk** to record `16 kHz` mono PCM-16 WAV straight in the browser → Silero VAD → tier-matched STT, and toggle **Auto-Speak** for sentence-queued WAV replies animated in real-time sync with Web Audio RMS amplitude.
- **Tiny footprint:** The entire offline frontend (`index.html`, `style.css`, `mascot.js`, `voice.js`, `app.js`) totals **`42.86 KB`** and added only **`+6.14 MB`** to the live gateway RSS (`71.68 → 77.82 MB`).

---

## 2. Phase 4.5 Validation Gate Scorecard (`qwen3.5-2b-mtp-q4`, Snapdragon X Plus `15.60 GiB`)

| Check | Target | Measured | Verdict |
| :--- | :--- | ---: | :---: |
| Offline static bundle size (`5` files, `0` CDNs) | Compact | **`42.86 KB`** | **`PASS`** |
| Gateway RSS before UI requests | — | `71.68 MB` | — |
| Gateway RSS after `/ui`, static assets, APIs & SSE chat | — | `77.82 MB` | — |
| **UI overhead delta (`ui_overhead_mb`)** | **`<= 80.0 MB`** | **`+6.14 MB`** (`13×` under cap!) | **`PASS`** |
| Hot-load custom user mascot pack (no restart/code edits) | `true` | **`true`** (`bench-phase45-fox`, `2 → 3` packs) | **`PASS`** |
| Synced animation states verified | All `6` states | `idle`, `listening`, `thinking`, `searching`, `speaking`, `sleep` | **`PASS`** |
| Live SSE tool → `searching` → `speaking` sync | Live reply | `2,913 ms` (`"25 C is equal to 77.00 F."`) | **`PASS`** |
| Browser TTS endpoint (`/nadia/voice/speak`) | Valid WAV | **`kokoro_onnx`**, `140,332 B` `RIFF` WAV (`0.699` cold RTF) | **`PASS`** |
| **Overall Gate 4.5** | **All pass** | **`PASSED`** | **`PASS`** |

> **Honest memory note:** On `12–16 GB+` hosts (`total_ram_gb >= 11.5`), `/nadia/voice/speak` lazily caches `kokoro-onnx` in-process for snappy replies, lifting gateway RSS from `77.82 MB` → `307.2 MB` *only after* you request spoken audio. On `4–8 GB` hosts, voice routes automatically run zero-residency transient subprocesses so gateway memory stays around `~78 MB`.

---

## 3. Architecture & New Surface

- **Mascot & Prefs Engine:** [`src/nadia/ui/mascots.py`](../src/nadia/ui/mascots.py), built-in `28×28` packs [`shiba-default.json`](../src/nadia/ui/packs/shiba-default.json) (**Mochi**) & [`shiba-latte.json`](../src/nadia/ui/packs/shiba-latte.json) (**Latte**).
- **Offline Frontend (`42.86 KB`):** `src/nadia/ui/static/{index.html, style.css, mascot.js, voice.js, app.js}`.
- **Gateway Routes:** [`src/nadia/server/routes_ui.py`](../src/nadia/server/routes_ui.py)
  - `GET /` (redirect → `/ui`), `GET /ui`, `GET /ui/static/{filename}`
  - `GET /nadia/ui/mascots`, `GET /nadia/ui/mascots/{id}`, `GET /nadia/ui/mascots/{id}/asset/{file}` (sandboxed against `..` traversal & disallowed extensions!)
  - `GET /nadia/ui/themes`, `GET/POST /nadia/ui/prefs`
  - `POST /nadia/voice/transcribe-bytes`, `POST /nadia/voice/speak`
  - Opt-in `nadia_ui_events: true` on `POST /v1/chat/completions` (`stream: true`) emits `nadia_state` + `nadia_meta` events while leaving standard OpenAI streaming clients untouched.
- **CLI Commands:** [`src/nadia/cli_ui.py`](../src/nadia/cli_ui.py)
  ```powershell
  nadia serve qwen3.5-2b-mtp-q4 --port 8080     # Prints: Companion UI: http://127.0.0.1:8080/ui
  nadia ui open --url http://127.0.0.1:8080     # Opens slim Edge/Chrome --app window (or browser)
  nadia ui mascot list                          # Lists built-in + ~/.nadia/mascots/* packs
  nadia ui mascot init my-fox --mode pixel_grid # Scaffolds a custom pack (or sprite_sheet)
  nadia ui mascot validate ~/.nadia/mascots/my-fox/mascot.json
  ```

## 4. Custom Mascot Pack Format

Create `~/.nadia/mascots/<your-id>/mascot.json` (or run `nadia ui mascot init <your-id>`):
- **`pixel_grid` mode:** `width`/`height` (`8–64`), `palette` (1-char symbol → hex/`transparent`), `fps` per state, and `frames` for all 6 required states (`idle`, `listening`, `thinking`, `searching`, `speaking`, `sleep`).
- **`sprite_sheet` mode:** Single `.png`/`.webp`/`.gif` inside the pack folder + `frame_width`, `frame_height`, and `states.{state}.{row, frames, fps}`.
- Custom packs are discovered dynamically on `GET /nadia/ui/mascots` — **zero server restart and zero core code edits required**.

## 5. With UI vs. Without UI Performance Impact (`8` Models, `1B → 30.5B` + Hexagon NPU)

Full per-model tables & Q&A breakdown: [docs/benchmarks/phase45_ui.md](benchmarks/phase45_ui.md) · Raw JSON: [snapdragon_x_plus_phase45_ui_impact.json](benchmarks/results/snapdragon_x_plus_phase45_ui_impact.json).

- **Gateway UI overhead is virtually zero:** Across all 8 models (`llama-3.2-1b-q4`, `qwen2.5-1.5b-qnn`, `qwen3.5-2b-mtp-q4`, `llama-3.2-3b-q4`, `gemma-4-e2b`, `olmoe-1b-7b-q4`, `qwen3-8b-q4`, `qwen3-30b-a3b-q2`), median throughput delta was **`-2.05%`** (`30B-A3B`: **`27.45` vs `27.46 tok/s`, `+0.0%`**; `qnn`: **`-1.8%`**; `3B`: **`-2.3%`**), median TTFT delta was **`-2.9 ms`**, and median/max gateway RSS delta was **`+0.00 MB` / `+5.12 MB`**.
- **Interactive UI Q&A (`4` real questions × `8` models):** **`31/32` (`96.9%`) passed**, with **`7/8` models scoring `4/4`** and all models emitting live `searching`/`speaking` state transitions (`weather_tool`, `knowledge`, `coding` all **`8/8`**; `gemma-4-e2b` missed `unit_tool` text despite running `calculate`).
- **Honest browser memory trade-off:** While N.A.D.I.A.'s server-side UI adds only `0–5 MB`, launching a **separate** headless Chromium (Edge `159`) process tree takes **`774.0 MB` across `15` processes** (`~69.5 MB` for the UI tab renderer itself). On **`4 GB` machines**, reuse an existing browser tab (or `nadia voice chat`) instead of spawning a second Chromium instance!

## 6. What's Next
- **Phase 5 — Decentralization & Model Forge:** LAN peer pooling across 4–8 GB nodes + optional offline `imatrix`/QAT recipes.
- **Future Platform:** macOS (Apple Silicon / Metal).
