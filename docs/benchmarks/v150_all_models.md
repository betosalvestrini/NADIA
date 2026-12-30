# `v1.5.0` 14-Model Release Benchmark (Direct Docker Launch & Phase 20 Installers / Onboarding Wizard)

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GiB` total RAM, Windows 11 ARM64) host using order-balanced `ABC / CBA / BAC` interleaved rounds (`benchmarks/run_v05_tiered_ui_context.py --release v1.5.0 --out docs/benchmarks/results/snapdragon_x_plus_v150_all_models.json`).

- **Primary raw JSON (14/14 models, 0 errors):** [`results/snapdragon_x_plus_v150_all_models.json`](results/snapdragon_x_plus_v150_all_models.json)
- **Raw `llama.cpp` reference baseline:** from [`results/snapdragon_x_plus_v130_all_models.json`](results/snapdragon_x_plus_v130_all_models.json)
- **Previous `v1.4.0` sweep:** [`v140_all_models.md`](v140_all_models.md)

## Headline Results

- **`14/14` models completed cleanly (`0` errors, `cold_loaded_after_unload == 0` on all 14).**
- **`13/13` GGUFs beat Raw `llama.cpp` reference by `+116.9%` to `+342.1%`** (`2.17×` to **`4.42×`** faster!).
- **All-time high MoE throughput inside the full 14-model sweep:** `qwen3-30b-a3b-q2` hit **`32.10 / 28.44 / 26.51 tok/s` (`+342.1%` vs. raw `7.26`, `5/5` QA)** and `gemma-4-26b-a4b-q2` hit **`21.62 / 20.28 / 20.18 tok/s` (`+237.3%`, `5/5` QA)**.
- **Live QA under Full UI:** **`66/70` (`94.3%`)** (`10/14` models at **`5/5`**, `4/14` at `4/5`, `0` failures).
- **Zero Regression from `Run App` / `Deploy (Up)` & Phase 20 Onboarding Wizard:** `gemma-4-e2b` **`44.31 / 42.67 / 42.38 tok/s` (`5/5` QA)**, `gemma-4-e4b` **`25.71 / 23.72 / 24.04 tok/s` (`5/5` QA)**, `llama-3.2-3b-q4` **`37.31 / 32.65 / 32.63 tok/s` (`5/5` QA)**, `qwen2.5-1.5b-qnn` NPU **`64.51 / 62.04 / 61.87 tok/s` (`81.9 ms` Headless TTFT)**.

## Full 14-Model Table (`tok/s` Median, Interleaved `ABC / CBA / BAC`)

| Model | Auto Ctx / KV | Raw `llama.cpp` *(v1.3 ref)* | Headless | Lite UI | Full UI | vs. Raw *(H)* | Head / Full TTFT | Live QA |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `128K / q4_0` | `33.13` | **`88.71`** | **`57.49`** | **`80.94`** | **`+167.8%`** | `124.5 / 464.6 ms` | `4/5` |
| **`qwen2.5-1.5b-q4`** | `32K / q8_0` | `26.79` | **`68.21`** | **`59.85`** | **`64.54`** | **`+154.6%`** | `166.1 / 618.2 ms` | `4/5` |
| **`deepseek-r1-1.5b-q4`** | `128K / q8_0` | `26.91` | **`66.61`** | **`63.66`** | **`62.84`** | **`+147.5%`** | `109.7 / 608.7 ms` | **`5/5`** |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | **`64.51`** | **`62.04`** | **`61.87`** | — | `81.9 / 285.3 ms` | `4/5` |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.27` | **`50.48`** | **`49.34`** | **`43.76`** | **`+116.9%`** | `165.7 / 798.1 ms` | **`5/5`** |
| **`llama-3.2-3b-q4`** | `128K / q4_0` | `13.73` | **`37.31`** | **`32.65`** | **`32.63`** | **`+171.7%`** | `359.3 / 1,247.4 ms` | **`5/5`** |
| **`gemma-3-4b-q4`** | `64K / q4_0` | `8.49` | **`29.72`** | **`26.76`** | **`26.97`** | **`+250.1%`** | `269.0 / 1,404.7 ms` | **`5/5`** |
| **`qwen3-4b-q4`** | `32K / q4_0` | `11.14` | **`30.33`** | **`26.75`** | **`26.63`** | **`+172.3%`** | `294.7 / 1,585.5 ms` | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.20` | **`44.31`** | **`42.67`** | **`42.38`** | **`+130.8%`** | `87.7 / 434.3 ms` | **`5/5`** |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `34.68` | **`89.54`** | **`75.54`** | **`76.26`** | **`+158.2%`** | `220.5 / 1,263.5 ms` | **`5/5`** |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.52` | **`25.71`** | **`23.72`** | **`24.04`** | **`+201.8%`** | `304.2 / 2,682.6 ms` | **`5/5`** |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.51` | **`17.71`** | **`16.05`** | **`16.66`** | **`+221.4%`** | `1,127.4 / 9,023.3 ms` | `4/5` |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `6.41` | **`21.62`** | **`20.28`** | **`20.18`** | **`+237.3%`** | `859.7 / 5,830.7 ms` | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `7.26` | **`32.10`** | **`28.44`** | **`26.51`** | **`+342.1%`** | `707.4 / 4,602.3 ms` | **`5/5`** |
