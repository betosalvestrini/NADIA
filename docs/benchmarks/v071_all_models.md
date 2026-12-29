# `v0.7.1` All-Model Release Benchmark (Snapdragon X Plus)

Measured on **2026-12-29** (`commit=4637f4f`) using `benchmarks/run_v05_tiered_ui_context.py --release v0.7.1 --out docs/benchmarks/results/snapdragon_x_plus_v071_all_models.json` on the reference **Snapdragon X Plus X1P42100** laptop (`15.60 GiB` RAM, Windows 11 ARM64).

Raw JSON: [snapdragon_x_plus_v071_all_models.json](results/snapdragon_x_plus_v071_all_models.json)

## Summary Table

| Model | Auto Ctx / KV | Headless `tok/s` | Lite UI+Tools `tok/s` | Full UI+Tools `tok/s` | Full vs. Lite RSS Δ | Live QA (`5`) | Cold Leaked |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `131072 / q4_0` | `82.97` | `60.66` | **`60.12`** | `-3.08 MB` | **`5/5`** | `0` |
| **`qwen3.5-2b-mtp-q4`** | `32768 / q4_0` | `47.83` | `31.62` | **`40.31`** | `-0.53 MB` | **`5/5`** | `0` |
| **`gemma-4-e2b`** | `65536 / q4_0` | `42.64` | `39.93` | **`40.11`** | `-2.82 MB` | **`5/5`** | `0` |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4096 / f16` | `74.31` | `46.48` | **`45.83`** | `-3.20 MB` | **`5/5`** | `0` |
| **`gemma-4-e4b`** | `8192 / q4_0` | `26.61` | `16.93` | **`20.11`** | `-3.07 MB` | **`5/5`** | `0` |
| **`qwen3-8b-q4`** | `8192 / q4_0` | `18.26` | `12.28` | **`13.71`** | `-2.46 MB` | **`5/5`** | `0` |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4096 / q4_0` | `4.57`* | `9.19` | **`11.37`** | `+1371.75 MB`* | **`5/5`** | `0` |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4096 / q4_0` | `5.38`* | `21.48` | **`21.82`** | `-28.48 MB` | `4/5` | `0` |
| `llama-3.2-3b-q4` | `131072 / q4_0` | `35.47` | `16.12` | `23.20` | `-2.99 MB` | `4/5` | `0` |
| `qwen2.5-1.5b-q4` | `32768 / q4_0` | `64.69` | `54.53` | `55.62` | `-2.87 MB` | `0/5`† | `0` |
| `qwen2.5-1.5b-qnn` *(NPU)* | `4096 / q8_0` | *chunked read err* | — | — | — | — | — |

*\*Large sparse MoE models (`26B–30B`) showed cold-page mmap cache warming during the first Headless run (`4.57–5.38 tok/s`) before stabilizing at `11.37–21.82 tok/s` under Full UI; `gemma-4-26b-a4b-q2`'s RSS delta reflects paged expert residency.*  
*†`qwen2.5-1.5b-q4` still loops under `q4_0` KV — use `qwen3.5-2b-mtp-q4` (`5/5`) or pass `--kv-quant q8_0`.*

## Highlights vs. `v0.5.0`
- **Auto-selected context windows expanded cleanly:** `llama-3.2-1b-q4` & `llama-3.2-3b-q4` → **`131K`**, `gemma-4-e2b` → **`64K`**, `qwen3.5-2b-mtp-q4` → **`32K`**, `qwen3-8b-q4` → **`8K`**.
- **`llama-3.2-1b-q4`** jumped from **`4/5` → `5/5` QA** and **`44.88` → `60.12 tok/s`** Full UI even at `131K` context!
- **`gemma-4-e2b`** held **`40.11 tok/s`** Full UI (`-5.9%` vs. headless!) and **`5/5` QA** at `64K` context.
- **Zero leaked COLD tools (`cold_loaded_after_unload == 0`)** across all 10 GGUF models despite 9 new Phase 5 COLD tools.
- **Standing rule:** re-run `benchmarks/run_v05_tiered_ui_context.py --release <ver> --out docs/benchmarks/results/snapdragon_x_plus_<ver>_all_models.json` on every new release.

## Post-Sweep Optimization Check (`v0.7.1-opt`)

Root causes found and fixed:
1. `should_auto_web_search()` fired DuckDuckGo searches on timeless conceptual prompts (`"Explain ..."`), adding `3–10 s` TTFT & wasted context.
2. `search_web_live()` blocked the FastAPI async event loop (now runs in `anyio.to_thread.run_sync`).
3. `calendar_next` re-parsed calendar state on every 4s UI poll (now 15s TTL cached).
4. Benchmark script lacked `"timings_per_token": True` and multi-warmup for large MoEs.

Measured 3-model verification ([snapdragon_x_plus_v071_opt_check.json](results/snapdragon_x_plus_v071_opt_check.json)):

| Model | Lite `tok/s` (Before → After) | Full `tok/s` (Before → After) | Full TTFT (Before → After) | Live QA |
| :--- | :---: | :---: | :---: | :---: |
| **`gemma-4-e2b`** (`64K`) | `39.93 →` **`41.28`** (`+5.0%` vs head) | `40.11 →` **`41.20`** (`+4.8%` vs head) | `3,023 →` **`1,670 ms`** (`-45%`) | **`5/5`** |
| **`qwen3.5-2b-mtp-q4`** (`32K`) | `31.62 →` **`47.58`** (`+16.4%` vs head) | `40.31 →` **`44.91`** (`+9.9%` vs head) | `5,388 →` **`2,550 ms`** (`-53%`) | **`5/5`** |
| **`llama-3.2-3b-q4`** (`131K`) | `16.12 →` **`27.77`** (`+72%`!) | `23.20 →` **`24.79`** | `7,196 →` **`5,199 ms`** (`-28%`) | **`5/5`** |
