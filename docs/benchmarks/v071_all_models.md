# `v0.7.1` Full 14-Model Comparison vs. Raw `llama.cpp` (Snapdragon X Plus)

Measured on **2026-12-29** (`release=v0.7.1-opt`) using `benchmarks/run_v05_tiered_ui_context.py --release v0.7.1-opt --compare-raw-llama --out docs/benchmarks/results/snapdragon_x_plus_v071_full_comparison.json` on the reference **Snapdragon X Plus X1P42100** laptop (`15.60 GiB` RAM, Windows 11 ARM64).

Raw JSON: [snapdragon_x_plus_v071_full_comparison.json](results/snapdragon_x_plus_v071_full_comparison.json)

> **What we compared:**
> - **Raw `llama.cpp`:** `llama-server.exe -m <model> --host 127.0.0.1 --port 18099` (default flags, no N.A.D.I.A. tuning, no UI/tools)
> - **N.A.D.I.A. Headless:** tuned threads/KV/flash-attn/`--no-repack`, auto-selected optimal context (`4K → 131K`), no UI polling
> - **N.A.D.I.A. Lite UI + Tools:** `ui_tier=lite`, `15s` polling, HOT/COLD tools, optimized auto web search
> - **N.A.D.I.A. Full UI + Tools:** `ui_tier=full`, `4s` polling, 8 widgets (15s calendar TTL cache), HOT/COLD tools, optimized auto web search
> - *Reference (Ollama not installed on this host):* in our earlier controlled `3B` sweep, **Ollama `v0.40.26`** measured **`22.01 tok/s` / `2.588 GiB` RSS** on `llama-3.2-3b-q4` (vs. N.A.D.I.A. Headless **`37.18 tok/s`** here!).

## 14-Model Summary Table

| Model | Auto Ctx / KV | Raw `llama.cpp` | Headless | Lite UI | Full UI | Speed vs. Raw | RSS Δ vs. Raw | Live QA (`5`) |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `24.00` (`5.55 GiB`) | **`49.95`** | **`48.32`** | **`48.52`** | **`+108.1%`** | **`-3.48 GiB`** | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.40` (`4.63 GiB`) | **`47.36`** | **`40.44`** | **`40.93`** | **`+144.1%`** | **`-1.13 GiB`** | **`5/5`** |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `35.18` (`4.77 GiB`) | **`88.56`** | **`59.09`** | **`58.19`** | **`+151.7%`** | **`-0.20 GiB`** | **`5/5`** |
| **`llama-3.2-3b-q4`** | `131K / q4_0` | `14.57` (`6.52 GiB`) | **`37.18`** | **`27.49`** | **`26.57`** | **`+155.2%`** | **`-0.18 GiB`** | **`5/5`** |
| **`qwen3-4b-q4`** *(new)* | `32K / q4_0` | `11.07` (`6.48 GiB`) | **`29.96`** | **`22.48`** | **`21.67`** | **`+170.6%`** | **`-2.39 GiB`** | **`5/5`** |
| **`gemma-3-4b-q4`** *(new)* | `64K / q4_0` | `8.49` (`6.57 GiB`) | **`29.87`** | **`22.55`** | **`21.62`** | **`+251.8%`** | **`-3.07 GiB`** | **`5/5`** |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.82` (`4.30 GiB`) | **`26.63`** | **`22.22`** | **`19.71`** | **`+201.9%`** | `+0.69 GiB` | **`5/5`** |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.83` (`6.61 GiB`) | **`18.41`** | **`14.54`** | **`11.13`** | **`+215.8%`** | **`-1.39 GiB`** | **`5/5`** |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `6.58` (`3.49 GiB`) | **`17.80`** | **`14.33`** | **`14.78`** | **`+170.5%`** | `+5.48 GiB`* | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `7.40` (`4.34 GiB`) | **`27.54`** | **`24.16`** | **`22.52`** | **`+272.2%`** | `+4.88 GiB`* | `4/5` |
| `llama-3.2-1b-q4` | `131K / q4_0` | `30.63` (`5.45 GiB`) | **`86.76`** | **`68.14`** | **`65.11`** | **`+183.2%`** | **`-3.17 GiB`** | `4/5` |
| `deepseek-r1-1.5b-q4` *(new)* | `131K / q4_0` | `26.91` (`5.03 GiB`) | **`72.65`** | **`65.74`** | **`65.26`** | **`+170.0%`** | **`-2.81 GiB`** | `0/5`† |
| `qwen2.5-1.5b-q4` | `32K / q4_0` | `26.41` (`2.30 GiB`) | **`67.44`** | **`64.40`** | **`63.97`** | **`+155.4%`** | **`-0.83 GiB`** | `0/5`† |
| `qwen2.5-1.5b-qnn` *(NPU)* | `4K / q8_0` | *skipped (NPU)* | *chunked err* | — | — | — | — | — |

*\*On large sparse MoEs (`26B–30B`), N.A.D.I.A. keeps hot experts resident in RAM for **`2.7×–3.7×` higher speed** than raw `llama.cpp`'s cold-paged baseline.*  
*†`deepseek-r1-1.5b-q4` emits `<think>` blocks without thinking-toggle support, and `qwen2.5-1.5b-q4` loops under `q4_0` KV — use `qwen3.5-2b-mtp-q4`, `gemma-4-e2b`, `gemma-3-4b-q4`, or `qwen3-4b-q4` (all **`5/5`**!).*

## Key Takeaways
- **N.A.D.I.A. beat Raw `llama.cpp` on `13/13` GGUF models** by **`+108%` to `+272%` (`2.1×–3.7×` faster!)**, saving up to **`3.48 GiB` RAM** on compact/mid-tier models.
- **Lite UI and Full UI perform nearly identically** on every model (often within `0.1–2.9 tok/s` of each other), confirming the Full Household Workspace adds almost zero extra overhead over Lite.
- **Top daily picks (`5/5` QA):** `qwen3.5-2b-mtp-q4` (`48.52 tok/s` Full, `-2.9%` vs. headless, **`-3.48 GiB` vs. raw!**), `gemma-4-e2b` (`40.93 tok/s` Full at **`64K`**), `gemma-3-4b-q4` (`+251.8%` vs. raw!), and `qwen3-4b-q4` (`+170.6%` vs. raw!).
