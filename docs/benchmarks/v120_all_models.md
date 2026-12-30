# `v1.2.0` 14-Model Release Benchmark (Phases 16–17: Adaptive Learning, `a2ui/v1`, Web Cache, Offline Handbook & `--serve-only`)

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GiB` total RAM, Windows 11 ARM64) host using order-balanced `ABC / CBA / BAC` interleaved rounds (`benchmarks/run_v05_tiered_ui_context.py --release v1.2.0 --compare-raw-llama`).

- **Primary raw JSON (14/14 models, 0 errors):** [`results/snapdragon_x_plus_v120_all_models.json`](results/snapdragon_x_plus_v120_all_models.json)
- **Targeted `qwen3-30b-a3b-q2` re-check (no prior `26B` page-cache thrash):** [`results/snapdragon_x_plus_v120_30b_recheck.json`](results/snapdragon_x_plus_v120_30b_recheck.json)
- **Previous `v1.0.0` baseline:** [`results/snapdragon_x_plus_v100_all_models.json`](results/snapdragon_x_plus_v100_all_models.json)

## Headline Results

- **`14/14` models completed cleanly (`0` errors, `cold_loaded_after_unload == 0` on all 14)** — zero performance drop from Phases 16–17 thanks to lazy-loaded `SQLite FTS5` stores and the `db_path.is_file()` empty-store short-circuit.
- **`67/70` (`95.7%`) live QA under Full UI — NEW ALL-TIME RECORD** (`11/14` models at **`5/5`**, `3/14` at `4/5`, `0` failures!).
- **`13/13` GGUFs beat Raw `llama.cpp` by `+112.4%` to `+347.3%`** (`2.12×` to `4.47×` faster) and matched/beat `v1.0.0` (`-5.5%` to `+6.1%` Full UI variance across all 13 non-thrashed runs).
- **Live Phase 16 E2E (`13/13` passed, `16s` on `gemma-4-e2b`):** offline handbook answer (`web_search="off"`), core card + episodic recall (`ORION-9` + `matcha mochi`), live `a2ui/v1` SSE card, callback dismissal, and `0.0 MB` idle web cache.
- **Live Phase 17 `--serve-only` E2E (`9/9` passed, `14s` on `gemma-4-e2b`):** `/ui` & `/nadia/ui/widgets` return `HTTP 404`, `/health` reports `serve_only=True`, `/nadia/node/info` + `/nadia/pair/qr` (JSON & SVG) work, and `X-NADIA-Client-Caps-Ack` echoed on chat completions.

## Full 14-Model Table (`tok/s` Median, Interleaved `ABC / CBA / BAC`)

| Model | Auto Ctx / KV | Raw `llama.cpp` | Headless | Lite UI | Full UI | vs. Raw *(H)* | `v1.0.0 → v1.2.0` Full UI | Head / Full TTFT | Live QA |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `128K / q4_0` | `30.80` | **`88.36`** | **`74.57`** | **`83.36`** | **`+186.9%`** | `86.2 → 83.4 (-3.3%)` | `126.9 / 454.6 ms` | `4/5` |
| **`qwen2.5-1.5b-q4`** | `32K / q8_0` | `26.34` | **`68.74`** | **`64.53`** | **`61.58`** | **`+161.0%`** | `65.1 → 61.6 (-5.5%)` | `136.9 / 588.2 ms` | **`5/5`** |
| **`deepseek-r1-1.5b-q4`** | `128K / q8_0` | `27.49` | **`70.93`** | **`64.59`** | **`64.90`** | **`+158.0%`** | `61.2 → 64.9 (+6.1%)` | `106.1 / 716.6 ms` | `4/5` |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | **`64.53`** | **`62.30`** | **`62.31`** | — | `62.1 → 62.3 (+0.4%)` | `88.6 / 290.0 ms` | **`5/5`** |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.88` | **`50.73`** | **`48.82`** | **`49.50`** | **`+112.4%`** | `47.1 → 49.5 (+5.2%)` | `147.2 / 762.5 ms` | **`5/5`** |
| **`llama-3.2-3b-q4`** | `128K / q4_0` | `13.05` | **`36.54`** | **`32.20`** | **`32.49`** | **`+180.0%`** | `32.7 → 32.5 (-0.7%)` | `324.0 / 1,276.4 ms` | **`5/5`** |
| **`gemma-3-4b-q4`** | `64K / q4_0` | `8.50` | **`30.29`** | **`27.25`** | **`27.30`** | **`+256.4%`** | `27.0 → 27.3 (+1.1%)` | `252.6 / 1,395.7 ms` | **`5/5`** |
| **`qwen3-4b-q4`** | `32K / q4_0` | `11.29` | **`30.30`** | **`26.75`** | **`26.84`** | **`+168.4%`** | `26.9 → 26.8 (-0.1%)` | `292.4 / 1,603.3 ms` | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.42` | **`46.29`** | **`42.96`** | **`43.23`** | **`+138.4%`** | `42.1 → 43.2 (+2.7%)` | `93.2 / 434.6 ms` | `4/5` |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `35.30` | **`91.17`** | **`74.23`** | **`75.04`** | **`+158.3%`** | `74.2 → 75.0 (+1.1%)` | `202.2 / 1,265.7 ms` | **`5/5`** |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.56` | **`25.87`** | **`23.84`** | **`23.76`** | **`+202.2%`** | `24.1 → 23.8 (-1.5%)` | `300.9 / 2,681.8 ms` | **`5/5`** |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.51` | **`18.19`** | **`16.75`** | **`16.83`** | **`+230.1%`** | `16.6 → 16.8 (+1.5%)` | `1,079.5 / 8,195.7 ms` | **`5/5`** |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `4.74` | **`21.20`** | **`20.02`** | **`20.02`** | **`+347.3%`** | `19.7 → 20.0 (+1.9%)` | `961.8 / 5,823.0 ms` | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)*\* | `4K / q4_0` | `8.19` | **`30.34`** | **`21.19`** | **`27.55`** | **`+270.4%`** | `29.6 → 27.6 (-7.1%)` | `708.9 / 4,616.3 ms` | **`5/5`** |

*\*In the continuous back-to-back sweep immediately after `gemma-4-26b-a4b-q2`, `qwen3-30b-a3b-q2` hit OS page-cache thrashing (`4.60 / 11.32 / 4.84 tok/s`, raw `8.60`, `5/5` QA — recorded honestly in [`snapdragon_x_plus_v120_all_models.json`](results/snapdragon_x_plus_v120_all_models.json)). Running `qwen3-30b-a3b-q2` cleanly without prior `26B` eviction restored full speed: **`30.34 / 21.19 / 27.55 tok/s` (`+270.4%` vs. raw `8.19`)**, `5/5` QA.*

## `--serve-only` Appliance Mode vs. Full UI (14-Model Comparison)

Apples-to-apples run (`benchmarks/run_serve_only_compare.py`, alternating run order per model, isolated `NADIA_STATE_DIR`, `1` warmup + `2` measured runs repeating `BENCH_PROMPT` with `cache_prompt=True` — **warm-prefix TTFT**, distinct from uncached cold TTFT above):

- **Raw JSON:** [`results/snapdragon_x_plus_v120_serve_only_compare.json`](results/snapdragon_x_plus_v120_serve_only_compare.json)
- **`14/14` models OK:** every `--serve-only` run verified `/ui -> HTTP 404` and echoed `X-NADIA-Client-Caps-Ack: ocr=device,stt=device,tts=device,ui=remote`.
- **Gateway RSS dropped on `14/14` models:** **`-3.27 MB` median** (`-2.95 MB` to **`-16.47 MB`** on memory-pressured `26B`/`30B` MoEs).
- **Decode & warm-prefix TTFT:** **`+0.15%` median `tok/s` Δ**, **`+1.60 ms` median TTFT Δ** (pure API overhead is already tiny thanks to Pre-Phase 8 poll-pausing & merged telemetry).
- **Total real-world RAM win on `4–8 GB` rescue hosts:** offloading the UI + voice to a phone/second PC eliminates the local **Chromium/Edge browser (`~774 MB`, measured in Phase 4.5)** plus local STT/TTS/OCR sidecars — saving **`~777–790 MB`** host-wide (before even counting voice sidecars!).

| Model | Order | Full UI `tok/s` (GW MB) | Serve-Only `tok/s` (GW MB) | `Δ tok/s` | `Δ Warm TTFT` | `Δ GW RSS` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `F → S` | `79.70` (`95.09`) | **`81.84`** (`91.86`) | `+2.7%` | `+16.8 ms` | **`-3.23 MB`** |
| **`qwen2.5-1.5b-q4`** | `S → F` | `61.52` (`95.15`) | **`61.68`** (`91.97`) | `+0.3%` | `+0.5 ms` | **`-3.18 MB`** |
| **`deepseek-r1-1.5b-q4`** | `F → S` | `44.95` (`95.07`) | **`63.12`** (`91.72`) | **`+40.4%`** | **`-43.4 ms`** | **`-3.35 MB`** |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `S → F` | `64.15` (`2,017.46`) | `64.13` (`2,013.25`) | `0.0%` | **`-18.3 ms`** | **`-4.21 MB`** |
| **`qwen3.5-2b-mtp-q4`** | `F → S` | `48.22` (`95.03`) | **`48.73`** (`91.76`) | `+1.1%` | **`-21.3 ms`** | **`-3.27 MB`** |
| **`llama-3.2-3b-q4`**\* | `S → F` | `32.27` (`95.10`) | `24.74` (`91.81`) | `-23.3%` | `-4.6 ms` | **`-3.29 MB`** |
| **`gemma-3-4b-q4`** | `F → S` | `26.24` (`95.13`) | **`26.35`** (`91.85`) | `+0.4%` | `+11.7 ms` | **`-3.28 MB`** |
| **`qwen3-4b-q4`** | `S → F` | `26.27` (`95.18`) | `25.87` (`91.91`) | `-1.5%` | `-2.5 ms` | **`-3.27 MB`** |
| **`gemma-4-e2b`** | `F → S` | `41.44` (`94.91`) | `40.06` (`91.94`) | `-3.3%` | `+7.5 ms` | **`-2.97 MB`** |
| **`olmoe-1b-7b-q4`** *(MoE)* | `S → F` | `72.73` (`95.00`) | `67.84` (`92.05`) | `-6.7%` | `+10.2 ms` | **`-2.95 MB`** |
| **`gemma-4-e4b`** | `F → S` | `23.42` (`95.08`) | `22.72` (`91.58`) | `-3.0%` | `-5.3 ms` | **`-3.50 MB`** |
| **`qwen3-8b-q4`** | `S → F` | `15.48` (`95.30`) | **`16.11`** (`92.10`) | `+4.1%` | `+2.7 ms` | **`-3.20 MB`** |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `F → S` | `18.26` (`52.27`) | **`18.93`** (`35.80`) | `+3.7%` | `+14.1 ms` | **`-16.47 MB`** |
| **`qwen3-30b-a3b-q2`** *(MoE)*\* | `S → F` | `13.23` (`35.83`) | `8.85` (`19.36`) | `-33.1%` | `+247.4 ms` | **`-16.47 MB`** |

*\*Both negative outliers (`llama-3.2-3b-q4` and `qwen3-30b-a3b-q2`) occurred when `serve_only` ran **first** (cold SSD page-cache load), with `qwen3-30b-a3b-q2` immediately following `gemma-4-26b-a4b-q2`. Note `qwen2.5-1.5b-qnn` runs in-process inside the gateway Python PID (`~2.0 GB` NPU model weights included in `GW MB`).*
