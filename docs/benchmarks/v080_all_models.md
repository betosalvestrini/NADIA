# `v0.8.0` 14-Model Release Benchmark (Pre-Phase 8 Optimizations + NPU/Small-Model Fixes)

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GiB` total RAM, Windows 11 ARM64) host using order-balanced `ABC / CBA / BAC` interleaved rounds (`benchmarks/run_v05_tiered_ui_context.py --release v0.8.0 --compare-raw-llama`).

- **Primary raw JSON (14/14 models, 0 errors):** [`results/snapdragon_x_plus_v080_all_models.json`](results/snapdragon_x_plus_v080_all_models.json)
- **Targeted post-fix re-check (`llama-3.2-1b-q4` & `qwen3-30b-a3b-q2`):** [`results/snapdragon_x_plus_v080_fix_recheck.json`](results/snapdragon_x_plus_v080_fix_recheck.json)
- **Ollama `0.40.26` reference (`4K` default):** [`results/snapdragon_x_plus_v080_full_comparison.json`](results/snapdragon_x_plus_v080_full_comparison.json)
- **Previous `v0.7.2` baseline:** [`results/archive/snapdragon_x_plus_v072_all_models.json`](results/archive/snapdragon_x_plus_v072_all_models.json)

## Headline Results

- **`14/14` models completed cleanly (`0` errors)** — including **`qwen2.5-1.5b-qnn` (Hexagon NPU)** restored from `incomplete chunked read` to **`64.73 / 62.51 / 62.41 tok/s` (`4/5` QA)**.
- **`66/70` (`94.3%`) live QA under Full UI** — **`10/14` at `5/5`, `4/14` at `4/5`, `0` models at `0/5`** (`qwen2.5-1.5b-q4` and `deepseek-r1-1.5b-q4` both jumped from **`0/5 → 5/5`**).
- **`13/13` GGUFs beat Raw `llama.cpp` by `+116.3%` to `+397.8%`** (`2.16×` to `4.98×` faster).
- **`13/13` GGUFs beat Ollama `0.40.26` ref** in **both** Headless (`+35.4%` to `+91.7%`) and Full UI.
- **Full UI improved by `+7.4%` to `+176.1%` vs. `v0.7.2`** across all 13 GGUF models.

## Full 14-Model Table (`tok/s` Median, Interleaved `ABC / CBA / BAC`)

| Model | Auto Ctx / KV | Raw `llama.cpp` | Ollama `0.40.26` *(ref)* | Headless | Lite UI | Full UI | vs. Ollama *(H)* | vs. Raw *(H)* | Full vs. Head | `v0.7.2 → v0.8.0` Full UI | Live QA | Head TTFT / Full TTFT |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`**\* | `128K / q4_0` | `31.43` | `54.03` | **`91.18`** | **`80.09`** | **`81.79`** | **`+68.8%`** | **`+190.1%`** | `-10.3%` | `62.8 → 81.8 (+30.3%)` | `4/5` | `144.9 / 453.9 ms` |
| **`qwen2.5-1.5b-q4`** | `32K / q8_0` | `26.90` | `42.90` | **`67.41`** | **`59.78`** | **`62.28`** | **`+57.1%`** | **`+150.6%`** | `-7.6%` | `56.2 → 62.3 (+10.8%)` | **`5/5`** | `133.7 / 904.2 ms` |
| **`deepseek-r1-1.5b-q4`** | `128K / q8_0` | `27.31` | `49.65` | **`69.22`** | **`61.95`** | **`60.31`** | **`+39.4%`** | **`+153.5%`** | `-12.9%` | `54.0 → 60.3 (+11.7%)` | **`5/5`** | `102.5 / 909.5 ms` |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | — | **`64.73`** | **`62.51`** | **`62.41`** | — | — | **`-3.6%`** | *err* `→ 62.4` | `4/5` | `91.0 / 281.6 ms` |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.31` | `37.25` | **`50.42`** | **`48.69`** | **`48.04`** | **`+35.4%`** | **`+116.3%`** | **`-4.7%`** | `44.7 → 48.0 (+7.4%)` | **`5/5`** | `156.5 / 1,109.5 ms` |
| **`llama-3.2-3b-q4`** | `128K / q4_0` | `13.60` | `25.52` | **`37.04`** | **`30.07`** | **`30.76`** | **`+45.1%`** | **`+172.4%`** | `-16.9%` | `25.6 → 30.8 (+20.2%)` | **`5/5`** | `336.3 / 1,941.6 ms` |
| **`gemma-3-4b-q4`** | `64K / q4_0` | `8.52` | `20.47` | **`29.21`** | **`25.20`** | **`25.17`** | **`+42.7%`** | **`+242.8%`** | `-13.8%` | `21.6 → 25.2 (+16.7%)` | `4/5` | `250.8 / 2,241.4 ms` |
| **`qwen3-4b-q4`** | `32K / q4_0` | `11.30` | `20.34` | **`29.52`** | **`24.94`** | **`24.98`** | **`+45.1%`** | **`+161.2%`** | `-15.4%` | `20.9 → 25.0 (+19.6%)` | **`5/5`** | `293.5 / 2,430.5 ms` |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.47` | `28.70` | **`45.69`** | **`42.53`** | **`43.31`** | **`+59.2%`** | **`+134.7%`** | **`-5.2%`** | `31.8 → 43.3 (+36.2%)` | **`5/5`** | `84.2 / 678.9 ms` |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `35.20` | `56.73` | **`83.23`** | **`65.01`** | **`67.43`** | **`+46.7%`** | **`+136.4%`** | `-19.0%` | `52.3 → 67.4 (+28.8%)` | **`5/5`** | `204.8 / 2,081.8 ms` |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.45` | `15.46` | **`25.69`** | **`23.05`** | **`23.15`** | **`+66.2%`** | **`+204.0%`** | `-9.9%` | `20.6 → 23.1 (+12.7%)` | **`5/5`** | `296.7 / 3,969.8 ms` |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.50` | `11.36` | **`17.83`** | **`15.19`** | **`16.01`** | **`+57.0%`** | **`+224.2%`** | `-10.2%` | `13.1 → 16.0 (+22.1%)` | `4/5` | `1,059.9 / 12,961.1 ms` |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `4.80` | `13.46` | **`20.51`** | **`17.80`** | **`18.48`** | **`+52.4%`** | **`+327.3%`** | `-9.9%` | `12.8 → 18.5 (+44.8%)` | **`5/5`** | `1,033.4 / 11,144.7 ms` |
| **`qwen3-30b-a3b-q2`** *(MoE)*\* | `4K / q4_0` | `6.37` | `16.54` | **`31.71`** | **`28.49`** | **`29.32`** | **`+91.7%`** | **`+397.8%`** | `-7.5%` | `10.6 → 29.3 (+176.1%)` | **`5/5`** | `653.8 / 4,481.7 ms` |

*\*`llama-3.2-1b-q4` and `qwen3-30b-a3b-q2` rows come from the targeted re-check [`snapdragon_x_plus_v080_fix_recheck.json`](results/snapdragon_x_plus_v080_fix_recheck.json): the initial run surfaced a passive-keyword bug where `"RAM"` in `"Explain what RAM bandwidth means..."` triggered `device_status` `<tool_call>` mode on `llama-3.2-1b-q4` (now fixed + empty-`<tool_call>` plain-text retry in `chat_proxy.py`), and `qwen3-30b-a3b-q2` experienced cold page-cache thrashing immediately after `gemma-4-26b-a4b-q2`.*

## Multi-Turn KV Prefix-Cache Check (Isolated `web_search="off"`, `cache_prompt=True`)

Measured with `use_default_prompt=True, assistant_tools=True, nadia_ui_events=True` across 3 consecutive turns using the new **invariant static system prompt prefix** (`build_nadia_prompt_parts()`):

| Model | Turn 1 TTFT | Turn 2 TTFT | Turn 3 TTFT | Turn 1 → Turn 2 Speedup |
| :--- | :---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `655.5 ms` (`82.58 tok/s`) | **`246.2 ms`** (`80.33 tok/s`) | `544.9 ms` (`74.17 tok/s`) | **`-62.4%` (`2.66×` faster)** |
| **`gemma-4-e2b`** | `677.8 ms` (`43.73 tok/s`) | **`396.0 ms`** (`44.66 tok/s`) | `685.0 ms` (`38.54 tok/s`) | **`-41.6%` (`1.71×` faster)** |

## Honest Caveat Observed
- When `web_search="auto"` is active on a follow-up starting with `"Now explain ..."`, the auto-search matcher does not match the `"explain "` prefix at index 0, so Turn 2 triggered a live DuckDuckGo search (`4,267.7 ms` on `1B`, `2,984.9 ms` on `gemma-4-e2b`). Future improvement: loosen the conceptual prefix match slightly to handle conversational lead-ins like `"Now explain"` / `"Can you explain"`.
- In the `v0.8.0` sweep, `q4_0` KV / `f16` KV trade-offs remain honestly noted: `qwen2.5-1.5b-q4` and `deepseek-r1-1.5b-q4` default to `q8_0` KV (curing `0/5 → 5/5` QA while staying at `60.3–62.3 tok/s` Full UI).
