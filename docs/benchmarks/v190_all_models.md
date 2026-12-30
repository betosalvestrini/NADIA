# `v1.9.0` Release Benchmark & Before/After Experiment Proof

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GiB` total RAM, Windows 11 ARM64) host using order-balanced `ABC / CBA / BAC` interleaved rounds.

- **Primary raw JSON (14/14 models, 0 errors):** [`results/snapdragon_x_plus_v190_all_models.json`](results/snapdragon_x_plus_v190_all_models.json)
- **Before/After Experiment Proof JSON:** [`results/snapdragon_x_plus_v190_experiment_proof.json`](results/snapdragon_x_plus_v190_experiment_proof.json)
- **Previous `v1.7.0` sweep:** [`v170_all_models.md`](v170_all_models.md)
- **Phase 24 Honest Evaluation:** [`../HONEST_EVALUATION_REPORT.md`](../HONEST_EVALUATION_REPORT.md)

## Headline Results

- **`14/14` models completed cleanly (`0` errors, `cold_loaded_after_unload == 0` on all 14).**
- **`13/13` GGUFs beat Raw `llama.cpp` reference by `+110.8%` to `+290.8%`** (`2.11×` to **`3.91×`** faster).
- **Live QA under Full UI:** **`65/70` (`92.9%`)** (`9/14` models at **`5/5`**, `5/14` at `4/5`).
- **Massive real-world TTFT win from adaptive `--no-repack` (`2.0×` threshold):**
  - **`qwen3-8b-q4` Full UI TTFT:** **`8,302.2 ms → 2,878.3 ms` (`-65.3%`!)** *(Headless: `1,076.7 → 508.9 ms`, `-52.7%`)*
  - **`gemma-4-e4b` Full UI TTFT:** **`2,715.4 ms → 1,308.1 ms` (`-51.8%`!)** *(Headless: `334.8 → 275.0 ms`)*
  - **`olmoe-1b-7b-q4` Full UI TTFT:** **`1,269.0 ms → 962.2 ms` (`-24.2%`!)** *(Headless: `209.4 → 157.4 ms`)*
  - *Honest trade-off:* median decode vs. `v1.7.0` shifted `-1.77%` H / `-2.75%` F (small variance) while cutting TTFT dramatically on larger dense models when free RAM comfortably fits repacked weights.

## Before vs. After Experiment Proof (`snapdragon_x_plus_v190_experiment_proof.json`)

| Experiment | Before (`v1.8.0`) | After (`v1.9.0`) | Verdict |
| :--- | :--- | :--- | :--- |
| **Exp 1 — Adversarial 4K Overflow Recall** (`gemma-4-e2b`, `6,340` real tok, `--ctx 4096`) | Raw HTTP `400` · N.A.D.I.A. **`3/4`** (*`cobalt blue`*: **`False`**) | Raw HTTP `400` · N.A.D.I.A. **`4/4`** (*`cobalt blue`*: **`True`**) | **FIXED & PROVEN** (evicted-turn BM25 fallback) |
| **Exp 2 — MoE Thread Sweep (`-t 6` vs `-t 8`)** | Single-model `30B` hint favored `-t 8` | `olmoe`: `-t 6` **`58.74`** vs `-t 8` `49.12 tg` (`+19.6%`) · `26B`: `-t 6` **`21.29`** vs `-t 8` `14.87 tg` (`+43.2%`) · `30B`: `-t 8` `27.80` vs `-t 6` `22.77 tg` | **KEPT `-t 6`** (`-t 6` won 2 of 3 MoEs) |
| **Exp 3 — Adaptive `--no-repack` (`2.0×`)** (`gemma-4-e2b`) | `repack_off`: `281.84 pp tok/s`, `42.59 tg`, `1.590 GiB` | `repack_on`: **`542.37 pp tok/s` (`+92.4%`)**, **`44.63 tg`**, `2.846 GiB` | **FIXED & PROVEN** (protects tight RAM, speeds roomy hosts) |

## Full 14-Model Table (`tok/s` Median, Interleaved `ABC / CBA / BAC`)

| Model | Auto Ctx / KV | Raw `llama.cpp` *(v1.3 ref)* | Headless | Lite UI | Full UI | vs. Raw *(H)* | vs. `v1.7.0` *(H / F)* | Head / Full TTFT | GW Δ / Back RSS | Live QA |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `128K / q4_0` | `33.13` | **`82.60`** | **`78.61`** | **`76.77`** | `+149.3%` | `-6.1% / -7.4%` | `133.7 / 502.1 ms` | `+1.2 MB / 2.26 GiB` | `4/5` |
| **`qwen2.5-1.5b-q4`** | `32K / q8_0` | `26.79` | **`65.54`** | **`61.24`** | **`56.83`** | `+144.6%` | `-1.7% / -9.0%` | `136.5 / 599.4 ms` | `+0.7 MB / 1.67 GiB` | **`5/5`** |
| **`deepseek-r1-1.5b-q4`** | `128K / q8_0` | `26.91` | **`66.24`** | **`61.34`** | **`60.70`** | `+146.2%` | `-0.5% / -0.2%` | `113.8 / 599.9 ms` | `-1.6 MB / 3.06 GiB` | `4/5` |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | **`64.40`** | **`62.06`** | **`60.57`** | — | `+0.2% / -2.5%` | `80.1 / 287.4 ms` | `+4.7 MB / 1.96 GiB` | `4/5` |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.27` | **`49.06`** | **`48.04`** | **`47.76`** | `+110.8%` | `-1.5% / -2.0%` | `153.1 / 774.6 ms` | `-1.8 MB / 1.99 GiB` | **`5/5`** |
| **`llama-3.2-3b-q4`** | `128K / q4_0` | `13.73` | **`34.97`** | **`31.05`** | **`31.57`** | `+154.7%` | `-3.9% / -1.9%` | `355.2 / 1,298.4 ms` | `-2.9 MB / 6.31 GiB` | **`5/5`** |
| **`gemma-3-4b-q4`** | `64K / q4_0` | `8.49` | **`28.90`** | **`26.11`** | **`26.25`** | `+240.4%` | `-1.1% / +1.2%` | `259.9 / 1,414.1 ms` | `-4.6 MB / 3.42 GiB` | `4/5` |
| **`qwen3-4b-q4`** | `32K / q4_0` | `11.14` | **`29.27`** | **`25.76`** | **`25.75`** | `+162.7%` | `-1.2% / -1.8%` | `301.2 / 1,624.3 ms` | `-9.2 MB / 4.06 GiB` | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.20` | **`43.68`** | **`40.65`** | **`40.15`** | `+127.5%` | `-2.5% / -3.0%` | `87.9 / 455.6 ms` | `-2.3 MB / 3.46 GiB` | **`5/5`** |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `34.68` | **`87.87`** | **`73.43`** | **`70.58`** | `+153.4%` | `-1.9% / -6.1%` | `157.4 / 962.2 ms` | `-26.8 MB / 4.57 GiB` | **`5/5`** |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.52` | **`24.97`** | **`22.95`** | **`23.15`** | `+193.1%` | `-1.0% / -1.1%` | `275.0 / 1,308.1 ms` | `-4.4 MB / 5.30 GiB` | **`5/5`** |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.51` | **`17.16`** | **`15.84`** | **`15.84`** | `+211.4%` | `-3.3% / -4.2%` | `508.9 / 2,878.3 ms` | `-9.5 MB / 5.17 GiB` | `4/5` |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `6.41` | **`20.05`** | **`19.29`** | **`18.17`** | `+212.8%` | `-2.1% / -4.7%` | `1,024.0 / 6,161.7 ms` | `-66.7 MB / 8.35 GiB` | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `7.26` | **`28.37`** | **`24.29`** | **`24.51`** | `+290.8%` | `-7.9% / -14.6%` | `748.8 / 4,730.7 ms` | `-3.4 MB / 8.67 GiB` | **`5/5`** |
