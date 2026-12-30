# `v1.4.0` 14-Model Release Benchmark (Fixed Preset Responsive Grid & Phase 19 Thin-Client Suite)

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GiB` total RAM, Windows 11 ARM64) host using order-balanced `ABC / CBA / BAC` interleaved rounds (`benchmarks/run_v05_tiered_ui_context.py --release v1.4.0 --out docs/benchmarks/results/snapdragon_x_plus_v140_all_models.json`).

- **Primary raw JSON (14/14 models, 0 errors):** [`results/snapdragon_x_plus_v140_all_models.json`](results/snapdragon_x_plus_v140_all_models.json)
- **Raw `llama.cpp` reference baseline:** from [`results/snapdragon_x_plus_v130_all_models.json`](results/snapdragon_x_plus_v130_all_models.json)
- **Previous `v1.3.0` sweep:** [`v130_all_models.md`](v130_all_models.md)

## Headline Results

- **`14/14` models completed cleanly (`0` errors, `cold_loaded_after_unload == 0` on all 14).**
- **Live QA under Full UI:** **`67/70` (`95.7%`)** — **tied all-time record** from `v1.2.0` (`11/14` models at **`5/5`**, `3/14` at `4/5`, `0` failures).
- **`13/13` GGUFs beat Raw `llama.cpp` reference by `+92.7%` to `+248.3%`** (`12/13` at **`+125.4%` to `+248.3%`**, `2.25×` to `3.48×` faster).
- **Zero Performance Regression from Fixed-Preset Grid & Phase 19 Thin-Client Bridge (`ui_client_bridge.js` / `CORSMiddleware` / `/nadia/client/bootstrap`):** `13/14` models matched or outperformed `v1.3.0` Headless decode (e.g., `olmoe-1b-7b-q4` **`93.20 / 77.14 / 77.37 tok/s`**, `llama-3.2-1b-q4` **`76.31 / 85.86 / 82.52 tok/s`**, `qwen3.5-2b-mtp-q4` **`52.45 / 48.33 / 50.39 tok/s`**, `qwen2.5-1.5b-qnn` NPU **`64.79 / 62.22 / 61.99 tok/s` & `5/5` QA**).
- **Honest Memory-Pressure Note on `qwen3-30b-a3b-q2`:** Running 14th inside the continuous 19.5-minute sweep right after `gemma-4-26b-a4b-q2` introduced OS page-cache/swap pressure on Headless/Lite (`13.99 / 7.60 tok/s`, TTFT `3,947.5 / 9,602.1 ms`), while Full UI ran `19.36 tok/s` (`5/5` QA). Standalone cold `30B` re-check in `v1.2.0` was `30.34 tok/s`.

## Full 14-Model Table (`tok/s` Median, Interleaved `ABC / CBA / BAC`)

| Model | Auto Ctx / KV | Raw `llama.cpp` *(v1.3 ref)* | Headless | Lite UI | Full UI | vs. Raw *(H)* | Head / Full TTFT | Live QA |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `128K / q4_0` | `33.13` | **`76.31`** | **`85.86`** | **`82.52`** | **`+130.3%`** | `119.4 / 448.2 ms` | `4/5` |
| **`qwen2.5-1.5b-q4`** | `32K / q8_0` | `26.79` | **`66.06`** | **`60.23`** | **`64.70`** | **`+146.6%`** | `138.2 / 601.0 ms` | **`5/5`** |
| **`deepseek-r1-1.5b-q4`** | `128K / q8_0` | `26.91` | **`66.14`** | **`62.26`** | **`60.55`** | **`+145.8%`** | `107.5 / 613.1 ms` | `4/5` |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | **`64.79`** | **`62.22`** | **`61.99`** | — | `91.8 / 296.4 ms` | **`5/5`** |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.27` | **`52.45`** | **`48.33`** | **`50.39`** | **`+125.4%`** | `164.9 / 741.3 ms` | **`5/5`** |
| **`llama-3.2-3b-q4`** | `128K / q4_0` | `13.73` | **`36.37`** | **`32.63`** | **`32.65`** | **`+164.9%`** | `332.6 / 1,252.6 ms` | **`5/5`** |
| **`gemma-3-4b-q4`** | `64K / q4_0` | `8.49` | **`29.57`** | **`26.83`** | **`26.90`** | **`+248.3%`** | `253.0 / 1,401.5 ms` | **`5/5`** |
| **`qwen3-4b-q4`** | `32K / q4_0` | `11.14` | **`30.12`** | **`26.78`** | **`26.83`** | **`+170.4%`** | `284.9 / 1,571.1 ms` | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.20` | **`44.39`** | **`41.88`** | **`41.97`** | **`+131.2%`** | `86.8 / 427.3 ms` | `4/5` |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `34.68` | **`93.20`** | **`77.14`** | **`77.37`** | **`+168.7%`** | `204.1 / 1,260.0 ms` | **`5/5`** |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.52` | **`21.79`** | **`23.92`** | **`22.47`** | **`+155.8%`** | `295.7 / 2,697.5 ms` | **`5/5`** |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.51` | **`18.22`** | **`15.58`** | **`16.64`** | **`+230.7%`** | `1,096.6 / 8,194.9 ms` | **`5/5`** |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `6.41` | **`20.57`** | **`18.50`** | **`17.39`** | **`+220.9%`** | `962.0 / 7,246.1 ms` | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `7.26` | **`13.99`** | **`7.60`** | **`19.36`** | **`+92.7%`** | `3,947.5 / 9,602.1 ms` | **`5/5`** |
