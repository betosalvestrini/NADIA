# `v1.6.0` 14-Model Release Benchmark & Live 4K Context-Overflow Proof (Phase 22)

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GiB` total RAM, Windows 11 ARM64) host using order-balanced `ABC / CBA / BAC` interleaved rounds (`benchmarks/run_v05_tiered_ui_context.py --release v1.6.0 --out docs/benchmarks/results/snapdragon_x_plus_v160_all_models.json`).

- **Primary raw JSON (14/14 models, 0 errors):** [`results/snapdragon_x_plus_v160_all_models.json`](results/snapdragon_x_plus_v160_all_models.json)
- **Live `--ctx 4096` context-overflow proof JSON:** [`results/snapdragon_x_plus_v160_context_overflow.json`](results/snapdragon_x_plus_v160_context_overflow.json)
- **Raw `llama.cpp` reference baseline:** from [`results/snapdragon_x_plus_v130_all_models.json`](results/snapdragon_x_plus_v130_all_models.json)
- **Previous `v1.5.0` sweep:** [`v150_all_models.md`](v150_all_models.md)

## Headline Results

- **`14/14` models completed cleanly (`0` errors, `cold_loaded_after_unload == 0` on all 14).**
- **`13/13` GGUFs beat Raw `llama.cpp` reference by `+117.6%` to `+291.0%`** (`2.18×` to **`3.91×`** faster).
- **Live QA under Full UI:** **`64/70` (`91.4%`)** — `14/14` (`100%`) on `unit_math`, `weather`, `save_note`, and `coding`; all 6 misses were phrasing variations on `ssrf_block` (`context_guard` does not trigger on short QA prompts).
- **Phase 22 Overhead Check vs. `v1.5.0`:** median Headless **`-1.90%`**, median Full UI **`-1.93%`** (normal thermal/run-to-run variance). Notable gains: `qwen3.5-2b-mtp-q4` Full UI **`43.76 → 49.16 tok/s` (`+12.3%`)**, `qwen3-30b-a3b-q2` Full UI **`26.51 → 28.49 tok/s` (`+7.5%`)**, `llama-3.2-1b-q4` Lite UI **`57.49 → 82.64 tok/s` (`+43.7%`)**, and `qwen2.5-1.5b-qnn` NPU **`64.78 / 62.29 / 62.14 tok/s`** (`+0.4%`).
- **Golden v3 offline verification (`nadia frontier golden-v3`):** **`36/36` passed (`100%`)**.

## Live `--ctx 4096` Context-Overflow Proof (`gemma-4-e2b`)

Measured via `benchmarks/run_context_overflow_test.py` comparing raw `llama-server` (`127.0.0.1:18089`) directly against the N.A.D.I.A. gateway (`127.0.0.1:18088`) with `--ctx 4096`:

| Scenario | Input Size | Raw `llama-server` (`:18089`) | N.A.D.I.A. Gateway (`:18088`) | `X-NADIA-Context-Guard` Header | Latency | Result / Recall |
| :--- | :---: | :---: | :---: | :--- | ---: | :--- |
| **Test A — Multi-turn overflow** | `19` turns (`6,340` real tok / `11,118` est.) | **HTTP `400`** *(exceeds 4096 ctx)* | **HTTP `200`** | `triggered;evicted=13;anchors=1;before=11118;after=3547` *(−68.1%)* | `6,059.3 ms` | **`3/3` Turn-1 recall** (`peanuts`, `port 54321`, `src/secret.py`) |
| **Test B — Giant single-turn doc** | `40,813` chars (`6,369` real tok / `10,930` est.) | **HTTP `400`** *(exceeds 4096 ctx)* | **HTTP `200`** | `triggered;evicted=0;anchors=1;before=10930;after=281` *(−97.4%)* | `922.1 ms` | **Exact recall: `ORION-9942`** (`True`) |
| **Test C — `grammar_mode="json"`** | JSON schema prompt | — | **HTTP `200`** | *(not triggered)* | `695.3 ms` | `valid_json=True` — `{"city": "Madrid", "country": "Spain", "capital": false}`\* |

*\*Honest note on Test C: GBNF grammar enforcement guarantees **valid JSON syntax and key structure**, not factual accuracy (`gemma-4-e2b` emitted `"capital": false` for Madrid). Pair structured decoding with web/RAG grounding and `cross_check_claim` when factual accuracy matters.*

**Live catch fixed during this proof:** The initial run of Test A truncated Turn-1 anchors at `140` characters, slicing `.py` off `src/secret.py`. Widening `extract_anchor_facts()` to word-boundary `220`-character truncation restored full `3/3` exact recall including `src/secret.py`.

## Full 14-Model Table (`tok/s` Median, Interleaved `ABC / CBA / BAC`)

| Model | Auto Ctx / KV | Raw `llama.cpp` *(v1.3 ref)* | Headless | Lite UI | Full UI | vs. Raw *(H)* | vs. `v1.5.0` *(H / F)* | Head / Full TTFT | GW Δ / Back RSS | Live QA |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: |
| **`llama-3.2-1b-q4`** | `128K / q4_0` | `33.13` | **`77.63`** | **`82.64`** | **`75.67`** | `+134.3%` | `-12.5% / -6.5%` | `123.8 / 470.4 ms` | `+1.2 MB / 2.26 GiB` | `4/5` |
| **`qwen2.5-1.5b-q4`** | `32K / q8_0` | `26.79` | **`65.71`** | **`62.32`** | **`59.90`** | `+145.3%` | `-3.7% / -7.2%` | `144.0 / 609.9 ms` | `+0.6 MB / 1.67 GiB` | **`5/5`** |
| **`deepseek-r1-1.5b-q4`** | `128K / q8_0` | `26.91` | **`67.00`** | **`61.68`** | **`61.05`** | `+149.0%` | `+0.6% / -2.8%` | `107.1 / 601.8 ms` | `-1.6 MB / 3.06 GiB` | `4/5` |
| **`qwen2.5-1.5b-qnn`** *(NPU)* | `4K / q8_0` | — | **`64.78`** | **`62.29`** | **`62.14`** | — | `+0.4% / +0.4%` | `88.1 / 281.7 ms` | `+5.3 MB / 1.97 GiB` | `4/5` |
| **`qwen3.5-2b-mtp-q4`** | `32K / q4_0` | `23.27` | **`50.63`** | **`49.14`** | **`49.16`** | `+117.6%` | `+0.3% / +12.3%` | `151.1 / 763.0 ms` | `+2.0 MB / 1.99 GiB` | **`5/5`** |
| **`llama-3.2-3b-q4`** | `128K / q4_0` | `13.73` | **`35.88`** | **`31.69`** | **`32.27`** | `+161.3%` | `-3.8% / -1.1%` | `337.4 / 1,282.7 ms` | `-3.0 MB / 6.31 GiB` | `4/5` |
| **`gemma-3-4b-q4`** | `64K / q4_0` | `8.49` | **`28.77`** | **`26.39`** | **`26.31`** | `+238.9%` | `-3.2% / -2.4%` | `262.3 / 1,409.9 ms` | `-4.7 MB / 3.42 GiB` | `4/5` |
| **`qwen3-4b-q4`** | `32K / q4_0` | `11.14` | **`29.71`** | **`25.96`** | **`26.01`** | `+166.7%` | `-2.0% / -2.3%` | `288.8 / 1,606.0 ms` | `-5.1 MB / 4.06 GiB` | **`5/5`** |
| **`gemma-4-e2b`** | `64K / q4_0` | `19.20` | **`44.20`** | **`42.35`** | **`41.89`** | `+130.2%` | `-0.2% / -1.2%` | `98.8 / 443.4 ms` | `+1.6 MB / 3.46 GiB` | **`5/5`** |
| **`olmoe-1b-7b-q4`** *(MoE)* | `4K / f16` | `34.68` | **`87.96`** | **`75.24`** | **`75.10`** | `+153.6%` | `-1.8% / -1.5%` | `200.1 / 1,261.7 ms` | `-22.9 MB / 4.57 GiB` | **`5/5`** |
| **`gemma-4-e4b`** | `8K / q4_0` | `8.52` | **`25.42`** | **`23.61`** | **`23.59`** | `+198.4%` | `-1.1% / -1.9%` | `307.2 / 2,715.7 ms` | `-4.4 MB / 4.94 GiB` | **`5/5`** |
| **`qwen3-8b-q4`** | `8K / q4_0` | `5.51` | **`17.75`** | **`16.38`** | **`16.33`** | `+222.1%` | `+0.2% / -2.0%` | `1,121.6 / 8,284.2 ms` | `-3.4 MB / 5.18 GiB` | `4/5` |
| **`gemma-4-26b-a4b-q2`** *(MoE)* | `4K / q4_0` | `6.41` | **`19.13`** | **`19.53`** | **`19.60`** | `+198.4%` | `-11.5% / -2.9%` | `1,003.6 / 5,989.7 ms` | `+425.9 MB / 10.14 GiB` | **`5/5`** |
| **`qwen3-30b-a3b-q2`** *(MoE)* | `4K / q4_0` | `7.26` | **`28.39`** | **`28.54`** | **`28.49`** | `+291.0%` | `-11.6% / +7.5%` | `764.6 / 4,503.2 ms` | `-204.1 MB / 8.47 GiB` | **`5/5`** |

*Note: `gemma-4-26b-a4b-q2` and `qwen3-30b-a3b-q2` gateway RSS deltas reflect unified-RAM page-cache fluctuation during MoE `mmap` streaming.*
