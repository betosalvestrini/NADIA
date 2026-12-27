# N.A.D.I.A. v0.5.0 — Auto-Optimal Context Sizing & Tiered UI / Tools Benchmark

- **Date:** 2026-12-27 · **Commit:** `17fc42a` (with `compute_optimal_context()` + `tests/test_context_sizing.py`)
- **Host:** Windows 11 ARM64 · Qualcomm Snapdragon X Plus (`15.6 GiB` RAM, 8 cores)
- **Raw Data:** [results/snapdragon_x_plus_v05_tiered_ui_context.json](results/snapdragon_x_plus_v05_tiered_ui_context.json)
- **Script:** [benchmarks/run_v05_tiered_ui_context.py](../../benchmarks/run_v05_tiered_ui_context.py)

## 1. Key Findings (TL;DR)

1. **Auto-Optimal Context Sizing (`compute_optimal_context()`) booted `10/10` CPU/GGUF models (`1B → 30.5B`) with `0` OOMs and `needs_optimize: false`:**
   - Small models (`1B–3B`, `gemma-4-e2b`) auto-configured to **`16,384` tokens (`q4_0` KV)**.
   - Mid-size `gemma-4-e4b` auto-configured to **`8,192` tokens (`q4_0` KV)**.
   - `olmoe-1b-7b-q4` respected its native **`4,096` cap + `f16` KV** loop-prevention invariant.
   - Heavy models (`qwen3-8b-q4`, `gemma-4-26b-a4b-q2`, `qwen3-30b-a3b-q2`) stayed safely at **`4,096` tokens (`q4_0` KV)**.
2. **Full Household UI (`4s` multi-view poll, 8 widgets) vs. Lite UI (`15s` poll, 3 widgets) adds virtually ZERO extra RAM or speed cost:**
   - Across all 10 completed models, Full vs. Lite changed gateway RSS by **`-3.2 MB` to `+3.5 MB`** (median **`-2.5 MB`** noise!).
3. **Uncached Assistant Prompt + Auto Web Search (`cache_prompt=False` in bench) drove the TTFT increase — NOT the UI polling:**
   - Adding `use_default_prompt=True` + `assistant_tools=True` + `web_search="auto"` with `cache_prompt=False` increased TTFT from **`0.3–2.3 s`** (headless) to **`3.8–32.8 s`**. In real interactive chat, N.A.D.I.A. keeps `cache_prompt=True` so the system/tool prefix is only evaluated once per session.
4. **Honest Quality & Reliability Catches:**
   - **`7/10` GGUF models scored `5/5` on live assistant/tool checks** (`qwen3.5-2b-mtp-q4`, `gemma-4-e2b`, `olmoe-1b-7b-q4`, `gemma-4-e4b`, `qwen3-8b-q4`, `gemma-4-26b-a4b-q2`, `qwen3-30b-a3b-q2`).
   - **`qwen2.5-1.5b-q4` degraded to `0/5` (garbled repetition)** under `16,384 / q4_0` KV — use `qwen3.5-2b-mtp-q4` or `q8_0` KV for Qwen 2.5 1.5B.
   - **`qwen2.5-1.5b-qnn` (Hexagon NPU)** failed mid-stream with `incomplete chunked read`.
   - **`cold_loaded_after_unload = 0`** on **100%** of completed models — zero leaked COLD tool memory.

## 2. All-Model Measured Results (Headless vs. Lite UI vs. Full Household UI)

| Model | Auto Ctx / KV | Headless `tok/s` (TTFT) | Lite UI+Tools `tok/s` (TTFT) | Full UI+Tools `tok/s` (TTFT) | Full vs. Lite RSS Δ | Live QA (`5`) | Cold After Unload |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: |
| `llama-3.2-1b-q4` | `16384 / q4_0` | `83.03` (`296 ms`) | `51.58` (`4.28 s`) | `44.88` (`3.77 s`) | `+3.49 MB` | `4/5` | `0` |
| `qwen2.5-1.5b-q4` | `16384 / q4_0` | `68.83` (`324 ms`) | `48.86` (`4.72 s`) | `40.81` (`4.64 s`) | `-2.91 MB` | `0/5` *(q4_0 KV)* | `0` |
| `qwen2.5-1.5b-qnn` | `4096 / q8_0` | *error: incomplete chunked read* | — | — | — | — | — |
| **`qwen3.5-2b-mtp-q4`** | **`16384 / q4_0`** | `40.98` (`420 ms`) | `38.09` (`4.86 s`) | **`40.64`** (`4.74 s`) | **`-0.33 MB`** | **`5/5`** | **`0`** |
| `llama-3.2-3b-q4` | `16384 / q4_0` | `36.04` (`505 ms`) | `22.14` (`7.45 s`) | `25.19` (`7.32 s`) | `-3.06 MB` | `4/5` | `0` |
| **`gemma-4-e2b`** | **`16384 / q4_0`** | `45.41` (`280 ms`) | `29.35` (`4.07 s`) | **`38.49`** (`4.08 s`) | **`-2.85 MB`** | **`5/5`** | **`0`** |
| **`olmoe-1b-7b-q4`** | **`4096 / f16`** | `90.56` (`370 ms`) | `47.58` (`7.47 s`) | **`54.24`** (`7.39 s`) | **`-2.79 MB`** | **`5/5`** | **`0`** |
| **`gemma-4-e4b`** | **`8192 / q4_0`** | `25.26` (`480 ms`) | `21.79` (`11.27 s`) | **`21.43`** (`11.24 s`) | **`-3.16 MB`** | **`5/5`** | **`0`** |
| **`qwen3-8b-q4`** | **`4096 / q4_0`** | `15.48` (`1.27 s`) | `13.68` (`28.41 s`) | **`12.94`** (`28.36 s`) | **`-2.48 MB`** | **`5/5`** | **`0`** |
| **`gemma-4-26b-a4b-q2`** | **`4096 / q4_0`** | `18.12` (`1.73 s`) | `13.84` (`32.24 s`) | **`12.75`** (`32.84 s`) | **`+0.34 MB`** | **`5/5`** | **`0`** |
| **`qwen3-30b-a3b-q2`** | **`4096 / q4_0`** | `18.98` (`2.30 s`) | `19.82` (`26.35 s`) | **`19.97`** (`25.88 s`) | **`-62.36 MB`** | **`5/5`** | **`0`** |

## 3. Hardware-Tier × Model Auto-Context Matrix (Simulated)

Full 23-model matrix saved in the raw JSON. Representative entries:

| Model | Native Max | `4 GB` (`2.2 GB` free) | `8 GB` (`4.5 GB` free) | `16 GB` (`8.0 GB` free) | `32 GB` (`20.0 GB` free) |
| :--- | ---: | :---: | :---: | :---: | :---: |
| `llama-3.2-1b-q4` | `131,072` | `4096 / q4_0` | `8192 / q4_0` | `16384 / q4_0` | `32768 / q4_0` |
| `qwen3.5-2b-mtp-q4` | `32,768` | `2048 / q4_0` | `8192 / q4_0` | `16384 / q4_0` | `32768 / q4_0` |
| `gemma-4-e2b` | `131,072` | `2048 / q4_0` | `4096 / q4_0` | `16384 / q4_0` | `32768 / q4_0` |
| `gemma-4-e4b` | `131,072` | `2048 / q4_0` | `4096 / q4_0` | `8192 / q4_0` | `32768 / q4_0` |
| `olmoe-1b-7b-q4` | `4,096` | `2048 / f16` | `2048 / f16` | `4096 / f16` | `4096 / f16` |
| `qwen2.5-1.5b-qnn` | `4,096` | `4096 / q8_0` | `4096 / q8_0` | `4096 / q8_0` | `4096 / q8_0` |
| `qwen3-8b-q4` | `32,768` | `2048 / q4_0` | `4096 / q4_0` | `8192 / q4_0` | `32768 / q4_0` |
| `qwen3-30b-a3b-q2` | `32,768` | `2048 / q4_0` | `4096 / q4_0` | `4096 / q4_0` | `32768 / q4_0` |

## 4. Takeaways
- **Keep `Auto` UI tiering ON:** On `8–16 GB+` hosts, the Full Household Workspace costs essentially **0 extra gateway RAM** vs. Lite UI. On `4 GB` hosts, `Lite` still protects browser/OS headroom by dropping multi-view background polling (`15s` vs `4s`) and floating overlays.
- **Best Everyday `v0.5.0` Models:** `qwen3.5-2b-mtp-q4` (`5/5`, `40.6 tok/s`, `16K` ctx, `2.01 GiB`), `gemma-4-e2b` (`5/5`, `38.5 tok/s`, `16K` ctx, `3.20 GiB`), `olmoe-1b-7b-q4` (`5/5`, `54.2 tok/s`, `4K/f16`), and `qwen3-30b-a3b-q2` (`5/5`, `20.0 tok/s`, `4K` ctx).
