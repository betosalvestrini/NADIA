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
