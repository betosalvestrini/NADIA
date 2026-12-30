# `v1.7.0` 14-Model Release Benchmark (Phase 23: 17 On-Demand Specialist Agents & Mascots)

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GiB` total RAM, Windows 11 ARM64) host using order-balanced `ABC / CBA / BAC` interleaved rounds (`benchmarks/run_v05_tiered_ui_context.py --release v1.7.0 --out docs/benchmarks/results/snapdragon_x_plus_v170_all_models.json`).

- **Primary raw JSON (14/14 models, 0 errors):** [`results/snapdragon_x_plus_v170_all_models.json`](results/snapdragon_x_plus_v170_all_models.json)
- **Raw `llama.cpp` reference baseline:** from [`results/snapdragon_x_plus_v130_all_models.json`](results/snapdragon_x_plus_v130_all_models.json)
- **Previous `v1.6.0` sweep:** [`v160_all_models.md`](v160_all_models.md)

## Headline Results

- **`14/14` models completed cleanly (`0` errors, `cold_loaded_after_unload == 0` on all 14).**
- **`13/13` GGUFs beat Raw `llama.cpp` reference by `+114.1%` to `+324.2%`** (`2.14×` to **`4.24×`** faster).
- **Live QA under Full UI:** **`66/70` (`94.3%`)** (`10/14` models at **`5/5`**, `4/14` at `4/5`).
- **Zero Overhead from 17 Opt-In Specialists & 17 Lazy `28×28` Pixel-Art Mascots:** median vs. `v1.6.0` is Headless **`+1.40%`**, Full UI **`-0.19%`**. (Default startup discovers strictly the 10 core mascots and seeds zero specialists.)
- **Top performers:** `olmoe-1b-7b-q4` **`89.54 / 74.68 / 75.15 tok/s`**, `llama-3.2-1b-q4` **`88.01 / 83.93 / 82.91 tok/s`**, `qwen3-30b-a3b-q2` **`30.80 / 28.91 / 28.70 tok/s` (`+324.2%` vs. raw)**, `gemma-4-e2b` **`44.81 / 41.30 / 41.41 tok/s` (`5/5` QA)**, `qwen2.5-1.5b-qnn` NPU **`64.24 / 62.38 / 62.10 tok/s`**.

## Full 14-Model Table (`tok/s` Median, Interleaved `ABC / CBA / BAC`)

| Model | Auto Ctx / KV | Raw `llama.cpp` *(v1.3 ref)* | Headless | Lite UI | Full UI | vs. Raw *(H)* | vs. `v1.6.0` *(H / F)* | Head / Full TTFT | GW Δ / Back RSS | Live QA |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `128K / q4_0` | `33.13` | **`88.01`** | **`83.93`** | **`82.91`** | `+165.7%` | `+13.4% / +9.6%` | `121.6 / 458.7 ms` | `+1.2 MB / 2.26 GiB` | `4/5` |
| **`qwen2.5-1.5b-q4`** | `32K / q8_0` | `26.79` | **`66.65`** | **`60.25`** | **`62.46`** | `+148.8%` | `+1.4% / +4.3%` | `140.6 / 608.8 ms` | `+0.7 MB / 1.67 GiB` | **`5/5`** |
| **`deepseek-r1-1.5b-q4`** | `128K / q8_0` | `26.91` | **`66.58`** | **`49.29`** | **`60.81`** | `+147.4%` | `-0.6% / -0.4%` | `114.9 / 615.2 ms` | `-1.5 MB / 3.06 GiB` | **`5/5`** |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | **`64.24`** | **`62.38`** | **`62.10`** | — | `-0.8% / -0.1%` | `101.8 / 322.4 ms` | `+4.0 MB / 1.97 GiB` | `4/5` |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.27` | **`49.82`** | **`48.32`** | **`48.73`** | `+114.1%` | `-1.6% / -0.9%` | `155.8 / 795.0 ms` | `-1.9 MB / 1.99 GiB` | **`5/5`** |
| **`llama-3.2-3b-q4`** | `128K / q4_0` | `13.73` | **`36.39`** | **`32.13`** | **`32.17`** | `+165.0%` | `+1.4% / -0.3%` | `362.4 / 1,282.5 ms` | `-3.0 MB / 6.31 GiB` | **`5/5`** |
| **`gemma-3-4b-q4`** | `64K / q4_0` | `8.49` | **`29.21`** | **`26.26`** | **`25.94`** | `+244.1%` | `+1.5% / -1.4%` | `251.7 / 1,427.9 ms` | `-8.6 MB / 3.42 GiB` | `4/5` |
| **`qwen3-4b-q4`** | `32K / q4_0` | `11.14` | **`29.63`** | **`26.28`** | **`26.23`** | `+166.0%` | `-0.3% / +0.8%` | `294.7 / 1,596.2 ms` | `-9.1 MB / 4.06 GiB` | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.20` | **`44.81`** | **`41.30`** | **`41.41`** | `+133.4%` | `+1.4% / -1.1%` | `88.6 / 435.3 ms` | `+1.7 MB / 3.46 GiB` | **`5/5`** |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `34.68` | **`89.54`** | **`74.68`** | **`75.15`** | `+158.2%` | `+1.8% / +0.1%` | `209.4 / 1,269.0 ms` | `-26.9 MB / 4.57 GiB` | **`5/5`** |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.52` | **`25.22`** | **`23.33`** | **`23.40`** | `+196.0%` | `-0.8% / -0.8%` | `334.8 / 2,715.4 ms` | `-4.5 MB / 4.94 GiB` | **`5/5`** |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.51` | **`17.74`** | **`16.53`** | **`16.54`** | `+222.0%` | `-0.1% / +1.3%` | `1,076.7 / 8,302.2 ms` | `-8.0 MB / 5.17 GiB` | `4/5` |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `6.41` | **`20.49`** | **`19.65`** | **`19.06`** | `+219.7%` | `+7.1% / -2.8%` | `922.5 / 5,952.6 ms` | `+15.7 MB / 8.39 GiB` | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `7.26` | **`30.80`** | **`28.91`** | **`28.70`** | `+324.2%` | `+8.5% / +0.7%` | `681.9 / 4,519.1 ms` | `-43.3 MB / 8.63 GiB` | **`5/5`** |
