# `v1.0.0` 14-Model Release Benchmark (Phases 8–15 + Zero-Overhead Verification)

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GiB` total RAM, Windows 11 ARM64) host using order-balanced `ABC / CBA / BAC` interleaved rounds (`benchmarks/run_v05_tiered_ui_context.py --release v1.0.0 --compare-raw-llama`).

- **Primary raw JSON (14/14 models, 0 errors):** [`results/snapdragon_x_plus_v100_all_models.json`](results/snapdragon_x_plus_v100_all_models.json)
- **Previous `v0.8.0` release JSON:** [`results/snapdragon_x_plus_v080_all_models.json`](results/snapdragon_x_plus_v080_all_models.json) · [`results/snapdragon_x_plus_v080_fix_recheck.json`](results/snapdragon_x_plus_v080_fix_recheck.json)
- **Ollama `0.40.26` reference (`4K` default):** [`results/snapdragon_x_plus_v080_full_comparison.json`](results/snapdragon_x_plus_v080_full_comparison.json)

## Headline Results

- **`14/14` models completed cleanly (`0` errors, `cold_loaded_after_unload == 0` on all 14)** — zero idle overhead added by Phases 8–15 (`SQLite FTS5` RAG, MCP, Persona Agents, Docker Ops, Privacy, Appliance, FIM/Packs/Eval).
- **Full UI `tok/s` beat `v0.8.0` on `11/14` models (`+1.1%` to `+10.1%`)** — led by `olmoe-1b-7b-q4` (**`92.31 / 71.04 / 74.24 tok/s`**), `llama-3.2-1b-q4` (**`86.01 / 67.53 / 86.17 tok/s`**), and `qwen3-4b-q4` (**`30.55 / 26.22 / 26.88 tok/s`**); remaining 3 stayed within `-2.8%`.
- **Full UI TTFT improved by `-32.0%` to `-54.6%` vs. `v0.8.0`** on 11 of 14 models (e.g., `olmoe-1b-7b-q4` `2,081.8 → 944.1 ms`, `gemma-4-e2b` `678.9 → 440.7 ms`, `gemma-4-26b-a4b-q2` `11,144.7 → 6,317.8 ms`).
- **`13/13` GGUFs beat Raw `llama.cpp` by `+106.2%` to `+879.0%`** (`2.06×` to `9.79×` faster; note `qwen3-30b-a3b-q2` raw `llama.cpp` paged cold from disk at `3.04 tok/s` vs. `6.37` in `v0.8.0`, against which `29.76` is `+367.2%`) and saved up to **`-3.559 GiB` peak RSS** on compact/mid-tier models.
- **`13/13` GGUFs beat Ollama `0.40.26` ref** in Headless (`+32.7%` to `+79.9%`).
- **Live QA under Full UI: `64/70` (`91.4%`)** — **`56/56` (`100%`)** on `unit_math`, `weather`, `save_note`, and `coding` across all 14 models; all `6` misses were `ssrf_block` where models answered with code/text rather than invoking `fetch_url`. *(Deterministic SSRF blocking in `fetch_url` remains enforced whenever the tool is called.)*

## Full 14-Model Table (`tok/s` Median, Interleaved `ABC / CBA / BAC`)

| Model | Auto Ctx / KV | Raw `llama.cpp` | Ollama `0.40.26` *(ref)* | Headless | Lite UI | Full UI | vs. Raw *(H)* | `v0.8.0 → v1.0.0` Full UI | Head / Full TTFT | RSS Δ vs. Raw | Live QA |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `128K / q4_0` | `32.24` | `54.03` | **`86.01`** | **`67.53`** | **`86.17`** | **`+166.8%`** | `81.8 → 86.2 (+5.4%)` | `122.8 / 456.0 ms` | `-3.193 GiB` | `4/5` |
| **`qwen2.5-1.5b-q4`** | `32K / q8_0` | `26.66` | `42.90` | **`68.77`** | **`61.52`** | **`65.13`** | **`+157.9%`** | `62.3 → 65.1 (+4.6%)` | `135.1 / 596.5 ms` | `-0.637 GiB` | **`5/5`** |
| **`deepseek-r1-1.5b-q4`** | `128K / q8_0` | `26.96` | `49.65` | **`66.41`** | **`63.00`** | **`61.19`** | **`+146.3%`** | `60.3 → 61.2 (+1.5%)` | `113.2 / 595.3 ms` | `-1.964 GiB` | `4/5` |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | — | **`64.30`** | **`62.07`** | **`62.07`** | — | `62.4 → 62.1 (-0.5%)` | `80.9 / 299.4 ms` | — | `4/5` |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.98` | `37.25` | **`49.44`** | **`50.10`** | **`47.06`** | **`+106.2%`** | `48.0 → 47.1 (-2.0%)` | `159.4 / 754.1 ms` | `-3.559 GiB` | **`5/5`** |
| **`llama-3.2-3b-q4`** | `128K / q4_0` | `13.39` | `25.52` | **`36.62`** | **`32.58`** | **`32.73`** | **`+173.5%`** | `30.8 → 32.7 (+6.4%)` | `318.6 / 1,270.6 ms` | `-0.198 GiB` | `4/5` |
| **`gemma-3-4b-q4`** | `64K / q4_0` | `8.50` | `20.47` | **`30.11`** | **`26.91`** | **`26.99`** | **`+254.2%`** | `25.2 → 27.0 (+7.2%)` | `251.1 / 1,402.2 ms` | `-3.146 GiB` | `4/5` |
| **`qwen3-4b-q4`** | `32K / q4_0` | `11.29` | `20.34` | **`30.55`** | **`26.22`** | **`26.88`** | **`+170.6%`** | `25.0 → 26.9 (+7.6%)` | `285.5 / 1,599.7 ms` | `-2.407 GiB` | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.48` | `28.70` | **`44.02`** | **`41.81`** | **`42.09`** | **`+126.0%`** | `43.3 → 42.1 (-2.8%)` | `85.4 / 440.7 ms` | `-1.157 GiB` | **`5/5`** |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `35.25` | `56.73` | **`92.31`** | **`71.04`** | **`74.24`** | **`+161.9%`** | `67.4 → 74.2 (+10.1%)` | `150.0 / 944.1 ms` | `-0.207 GiB` | **`5/5`** |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.59` | `15.46` | **`26.14`** | **`24.07`** | **`24.12`** | **`+204.3%`** | `23.1 → 24.1 (+4.2%)` | `299.1 / 2,689.4 ms` | `-3.065 GiB` | **`5/5`** |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.51` | `11.36` | **`18.01`** | **`16.73`** | **`16.58`** | **`+226.9%`** | `16.0 → 16.6 (+3.6%)` | `1,081.7 / 8,310.6 ms` | `-1.432 GiB` | `4/5` |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `5.01` | `13.46` | **`21.33`** | **`19.92`** | **`19.65`** | **`+325.8%`** | `18.5 → 19.7 (+6.3%)` | `888.3 / 6,317.8 ms` | `+6.944 GiB` | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `3.04` | `16.54` | **`29.76`** | **`28.75`** | **`29.64`** | **`+879.0%`** | `29.3 → 29.6 (+1.1%)` | `662.9 / 4,443.7 ms` | `+8.991 GiB` | **`5/5`** |

## Live `v1.0.0` End-to-End Feature Verification (`gemma-4-e2b`, Isolated State)

`55/55` live checks passed (`0` failures, `14 s` total) against `nadia serve gemma-4-e2b`:
- **Static & PWA assets (`HTTP 200`):** `/ui`, `/ui/manifest.json`, `/ui/sw.js`, `app.js`, `mascot.js`, `voice.js`, `ui_weather.js`, `ui_agents_docker.js`, `style.css` + HTML markers (`viewAgents`, `viewDocker`, `btnHibernate`, `btnDocRag`, `attachChips`).
- **Phase 8 RAG & Vision OCR:** upload/search/live chat cited `54892` via `0.0 MB` RAM SQLite FTS5; PNG `image_url` OCR fallback read `MOCHI-8421` cleanly (`vision_ready=False`).
- **Phase 9 MCP:** `/nadia/ui/mcp` list/save/delete verified.
- **Phase 10 Persona Agents & Schedules:** list (`3` starters), create, clone, toggle, schedule add/list/delete, live chat with `X-NADIA-Agent: e2e-bot`, and `@dev-research` handoff (`X-NADIA-Agent: dev-research`, `X-NADIA-Agent-Handoff: 1`).
- **Phase 11 Docker Ops:** catalog (`10` blueprints), safe loopback Compose draft, 4-option exposure guide, container probe, and `confirmation_required: true` write guard.
- **Phase 13 Privacy:** household profiles CRUD + outbound PII/secret redactor (`Email [REDACTED_EMAIL] key [REDACTED_API_KEY]`).
- **Phase 14 Appliance:** `/nadia/doctor` (`status=ok`, `10` checks), `/nadia/governor`, `/nadia/hibernate/status`.
- **Phase 15 FIM:** live `POST /v1/completions` response.
- **Household & Voice:** `/nadia/ui/tasks`, `/nadia/ui/calendar/events`, `/nadia/ui/recipes`, `/nadia/ui/budget`, `/nadia/ui/connectors`, `/nadia/voice/voices`.
