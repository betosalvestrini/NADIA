# `v0.7.1-opt` Full 14-Model Comparison vs. Ollama `0.40.26` & Raw `llama.cpp`

Measured on **2026-12-29** (`release=v0.7.1-opt`) on the reference **Snapdragon X Plus X1P42100** laptop (`15.60 GiB` RAM, Windows 11 ARM64).

Raw JSON: [snapdragon_x_plus_v071_full_comparison.json](results/snapdragon_x_plus_v071_full_comparison.json)

> **What we compared (exact same local GGUF files):**
> - **Raw `llama.cpp`:** `llama-server.exe -m <model> --host 127.0.0.1 --port 18099` (default flags, no N.A.D.I.A. tuning, no UI/tools)
> - **Ollama `0.40.26`:** `ollama serve` with temp `Modelfile` (`FROM <local_gguf>`), default `4K` context, no UI/tools
> - **N.A.D.I.A. Headless:** tuned threads/KV/flash-attn/`--no-repack`, auto-selected optimal context (`4K → 131K`), no UI polling
> - **N.A.D.I.A. Lite / Full UI + Tools:** `ui_tier=lite` (`15s` poll) / `ui_tier=full` (`4s` poll, 8 widgets w/ 15s calendar TTL cache), HOT/COLD tools, optimized auto web search

## 14-Model Summary Table (`tok/s` Decode)

| Model | Auto Ctx / KV | Raw `llama.cpp` | Ollama `0.40.26` | Headless | Lite UI | Full UI | vs. Ollama | vs. Raw | Live QA |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `24.00` | `37.10` (`1.55 GiB`) | **`49.95`** | **`48.32`** | **`48.52`** | **`+34.6%`** | **`+108.1%`** | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.40` | `29.06` (`3.11 GiB`) | **`47.36`** | **`40.44`** | **`40.93`** | **`+63.0%`** | **`+144.1%`** | **`5/5`** |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `35.18` | `59.92` (`4.54 GiB`) | **`88.56`** | **`59.09`** | **`58.19`** | **`+47.8%`** | **`+151.7%`** | **`5/5`** |
| **`llama-3.2-3b-q4`** | `131K / q4_0` | `14.57` | `25.26` (`2.46 GiB`) | **`37.18`** | **`27.49`** | **`26.57`** | **`+47.2%`** | **`+155.2%`** | **`5/5`** |
| **`qwen3-4b-q4`** *(new)* | `32K / q4_0` | `11.07` | `19.81` (`3.05 GiB`) | **`29.96`** | **`22.48`** | **`21.67`** | **`+51.2%`** | **`+170.6%`** | **`5/5`** |
| **`gemma-3-4b-q4`** *(new)* | `64K / q4_0` | `8.49` | `20.51` (`2.70 GiB`) | **`29.87`** | **`22.55`** | **`21.62`** | **`+45.6%`** | **`+251.8%`** | **`5/5`** |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.82` | `15.48` (`4.92 GiB`) | **`26.63`** | **`22.22`** | **`19.71`** | **`+72.0%`** | **`+201.9%`** | **`5/5`** |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.83` | `11.50` (`5.39 GiB`) | **`18.41`** | **`14.54`** | **`11.13`** | **`+60.1%`** | **`+215.8%`** | **`5/5`** |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `6.58` | *skipped (disk)* | **`17.80`** | **`14.33`** | **`14.78`** | — | **`+170.5%`** | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `7.40` | *skipped (disk)* | **`27.54`** | **`24.16`** | **`22.52`** | — | **`+272.2%`** | `4/5` |
| `llama-3.2-1b-q4` | `131K / q4_0` | `30.63` | `61.11` (`1.04 GiB`) | **`86.76`** | **`68.14`** | **`65.11`** | **`+42.0%`** | **`+183.2%`** | `4/5` |
| `deepseek-r1-1.5b-q4` *(new)* | `131K / q4_0` | `26.91` | `49.54` (`1.28 GiB`) | **`72.65`** | **`65.74`** | **`65.26`** | **`+46.6%`** | **`+170.0%`** | `0/5`† |
| `qwen2.5-1.5b-q4` | `32K / q4_0` | `26.41` | `49.39` (`1.27 GiB`) | **`67.44`** | **`64.40`** | **`63.97`** | **`+36.5%`** | **`+155.4%`** | `0/5`† |
| `qwen2.5-1.5b-qnn` *(NPU)* | `4K / q8_0` | — | *skipped (NPU)* | *chunked err* | — | — | — | — | — |

*†`deepseek-r1-1.5b-q4` emits `<think>` blocks without thinking-toggle support, and `qwen2.5-1.5b-q4` loops under `q4_0` KV. `gemma-4-26b-a4b-q2` (`10.82 GB` needed) & `qwen3-30b-a3b-q2` (`11.49 GB` needed) were skipped on Ollama due to `8.64 GB` free disk space for temporary import blobs.*

## Key Takeaways
- **N.A.D.I.A. Headless beat Ollama `0.40.26` on `11/11` tested models** by **`+34.6%` to `+72.0%`** (peak win: **`gemma-4-e4b` `+72.0%`**, **`gemma-4-e2b` `+63.0%`**, **`qwen3-8b-q4` `+60.1%`**!).
- **N.A.D.I.A. Headless beat Raw `llama.cpp` on `13/13` GGUF models** by **`+108%` to `+272%` (`2.1×–3.7×` faster!)**, saving up to **`3.48 GiB` RAM** vs. raw default `llama.cpp`.
- **Honest RAM note vs. Ollama:** N.A.D.I.A. runs `qwen3-8b-q4` at **`-0.17 GiB` less RAM** than Ollama, while compact models (`1B–3B`) use `+0.20–3.87 GiB` more RSS in this sweep **because N.A.D.I.A. pre-allocated `32K–131K` context** whereas Ollama defaults to **`4K`**.
- **Full Household UI adds almost zero overhead over Lite:** Lite and Full track within `0.1–2.9 tok/s` of each other on nearly every model.
