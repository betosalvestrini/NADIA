# Phase 5 — Initial Setup Context Window Scaling Benchmark

Measured on **2026-12-29** using `nadia.bench.context_bench.sweep_context_window()` (`nadia bench-ctx <model-id>`) on the reference **Snapdragon X Plus X1P42100** laptop (`15.60 GB` RAM, `6.88 GB` free, `16gb` tier, `q4_0` KV cache, `cache_prompt=False`, `max_drop_pct=15.0`).

Raw JSON: [snapdragon_x_plus_phase5_context_scaling.json](results/snapdragon_x_plus_phase5_context_scaling.json)

## Results

| Model | Context (`tokens`) | KV Quant | `tok/s` | TTFT (`ms`) | RSS (`GB`) | Drop vs `4K` |
| :--- | :---: | :---: | ---: | ---: | ---: | :---: |
| **`gemma-4-e2b`** | `4,096` | `q4_0` | `38.13` | `464.6` | `3.113` | `0.0%` |
| **`gemma-4-e2b`** | `8,192` | `q4_0` | `42.11` | `401.1` | `3.120` | `0.0%` |
| **`gemma-4-e2b`** | `16,384` | `q4_0` | `42.37` | `400.0` | `3.134` | `0.0%` |
| **`gemma-4-e2b`** | **`32,768`** | `q4_0` | **`43.09`** | **`384.1`** | **`3.161`** | **`0.0%`** |
| **`qwen3.5-2b-mtp-q4`** | `4,096` | `q4_0` | `50.18` | `445.5` | `1.822` | `0.0%` |
| **`qwen3.5-2b-mtp-q4`** | `8,192` | `q4_0` | `55.70` | `382.5` | `1.835` | `0.0%` |
| **`qwen3.5-2b-mtp-q4`** | `16,384` | `q4_0` | `54.25` | `339.4` | `1.862` | `0.0%` |
| **`qwen3.5-2b-mtp-q4`** | **`32,768`** | `q4_0` | **`51.87`** | **`331.2`** | **`1.916`** | **`0.0%`** |

## Key Takeaways

- With `q4_0` KV cache quantization, expanding from **`4K → 32K`** on a `16 GB` host added only **`+48 MB` RSS** on `gemma-4-e2b` (`3.113 → 3.161 GB`) and **`+94 MB` RSS** on `qwen3.5-2b-mtp-q4` (`1.822 → 1.916 GB`).
- **Zero throughput loss (`0.0%` drop)** occurred on either model for short-prompt generation up to `32,768` tokens — both stayed well under the `12.48 GB` RSS ceiling.
- Note: These sweeps measure *short-prompt* decode + KV allocation overhead at each context ceiling (`-c`). Very long filled prompts (20K–32K input tokens) will take proportionally longer prefill (`TTFT`).
- Run `nadia bench-ctx <model-id>` anytime to empirically tune your own host's recommended context window and save it to `~/.nadia/setup_ctx_bench.json`.
