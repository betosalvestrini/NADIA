# `v1.3.0` 14-Model Release Benchmark (Phase 18 — Modern Cozy UI Overhaul & `a2ui/v1` Setup Concierge)

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GiB` total RAM, Windows 11 ARM64) host using order-balanced `ABC / CBA / BAC` interleaved rounds (`benchmarks/run_v05_tiered_ui_context.py --release v1.3.0 --compare-raw-llama`).

- **Primary raw JSON (14/14 models, 0 errors):** [`results/snapdragon_x_plus_v130_all_models.json`](results/snapdragon_x_plus_v130_all_models.json)
- **Previous `v1.2.0` sweep & `--serve-only` comparison:** [`v120_all_models.md`](v120_all_models.md)

## Headline Results

- **`14/14` models completed cleanly (`0` errors, `cold_loaded_after_unload == 0` on all 14)** — zero crashes, including `qwen3-30b-a3b-q2` running inside the continuous sweep at **`29.68 / 27.77 / 22.21 tok/s` (`+308.8%` vs. raw `7.26`, `5/5` QA)**.
- **`13/13` GGUFs beat Raw `llama.cpp` by `+111.0%` to `+308.8%`** (`2.11×` to `4.09×` faster).
- **Live QA under Full UI:** **`64/70` (`91.4%`)** (`8/14` at **`5/5`**, `6/14` at `4/5`, `0` failures).
- **Phase 18 Live E2E (`9/9` passed, `16s` on `gemma-4-e2b`):** `/ui`, `ui_modern_ux.js`, `a2ui_renderer.js`, `ui_memory_learn.js`, `/nadia/pair/qr?format=svg`, `ui_mode` toggle (`simple` ↔ `pro`), and live SSE `a2ui/v1` Setup Concierge card with `setup.show_qr`.
- **Honest Thermal Note:** Running back-to-back sweeps warmed the chassis slightly (`~2–5%` lower raw `llama.cpp` and Headless baselines vs. cold `v1.2.0`), while relative speedup over raw `llama.cpp` stayed firmly at `2.1×–4.1×`.

## Full 14-Model Table (`tok/s` Median, Interleaved `ABC / CBA / BAC`)

| Model | Auto Ctx / KV | Raw `llama.cpp` | Headless | Lite UI | Full UI | vs. Raw *(H)* | Head / Full TTFT | Live QA |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `128K / q4_0` | `33.13` | **`71.11`** | **`76.83`** | **`79.73`** | **`+114.6%`** | `132.4 / 467.8 ms` | `4/5` |
| **`qwen2.5-1.5b-q4`** | `32K / q8_0` | `26.79` | **`65.58`** | **`59.60`** | **`59.87`** | **`+144.8%`** | `165.4 / 616.7 ms` | **`5/5`** |
| **`deepseek-r1-1.5b-q4`** | `128K / q8_0` | `26.91` | **`64.64`** | **`60.13`** | **`60.85`** | **`+140.2%`** | `110.5 / 626.6 ms` | `4/5` |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | **`63.93`** | **`61.89`** | **`61.67`** | — | `101.2 / 300.5 ms` | `4/5` |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.27` | **`49.09`** | **`46.22`** | **`47.07`** | **`+111.0%`** | `149.3 / 760.4 ms` | **`5/5`** |
| **`llama-3.2-3b-q4`** | `128K / q4_0` | `13.73` | **`35.02`** | **`31.08`** | **`30.80`** | **`+155.1%`** | `331.2 / 1,295.5 ms` | `4/5` |
| **`gemma-3-4b-q4`** | `64K / q4_0` | `8.49` | **`28.31`** | **`25.70`** | **`25.84`** | **`+233.4%`** | `257.3 / 1,425.0 ms` | `4/5` |
| **`qwen3-4b-q4`** | `32K / q4_0` | `11.14` | **`28.86`** | **`25.22`** | **`25.26`** | **`+159.1%`** | `292.0 / 1,706.3 ms` | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.20` | **`43.24`** | **`40.61`** | **`39.85`** | **`+125.2%`** | `91.8 / 477.3 ms` | **`5/5`** |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `34.68` | **`80.53`** | **`73.15`** | **`70.06`** | **`+132.2%`** | `162.1 / 963.5 ms` | **`5/5`** |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.52` | **`24.56`** | **`22.73`** | **`22.83`** | **`+188.3%`** | `315.2 / 2,729.7 ms` | **`5/5`** |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.51` | **`17.12`** | **`15.93`** | **`15.97`** | **`+210.7%`** | `1,092.9 / 7,478.4 ms` | `4/5` |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `6.41` | **`18.70`** | **`17.56`** | **`18.81`** | **`+191.7%`** | `978.7 / 6,199.3 ms` | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `7.26` | **`29.68`** | **`27.77`** | **`22.21`** | **`+308.8%`** | `757.8 / 5,694.3 ms` | **`5/5`** |
