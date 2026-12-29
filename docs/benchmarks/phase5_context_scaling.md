# Phase 5 — Context Window Scaling Benchmark (`4K → 128K`)

Measured on **2026-12-29** using `nadia.bench.context_bench.sweep_context_window()` (`nadia bench-ctx <model-id>`) on the reference **Snapdragon X Plus X1P42100** laptop (`15.60 GB` RAM, `~6.87 GB` free, `16gb` tier, `q4_0` KV cache, `cache_prompt=False`, `max_drop_pct=15.0`).

Raw JSON: [snapdragon_x_plus_phase5_context_scaling.json](results/snapdragon_x_plus_phase5_context_scaling.json)

## Results (`4K → 128K`)

| Model | `4K` | `8K` | `16K` | `32K` | `64K` | `128K` | Max Drop | RSS Δ (`4K → max`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |
| **`gemma-4-e2b`** *(native 131K)* | `40.90 tok/s` (`3.11 GB`) | `42.54` (`3.12`) | `39.53` (`3.13`) | `43.34` (`3.16`) | `40.43` (`3.22`) | **`46.30 tok/s` (`3.32 GB`)** | **`3.3%`** | **`+211 MB`** |
| **`llama-3.2-1b-q4`** *(native 131K)* | `81.19 tok/s` (`1.14 GB`) | `95.76` (`1.18`) | `94.08` (`1.25`) | `94.30` (`1.39`) | `96.25` (`1.67`) | **`86.94 tok/s` (`2.24 GB`)** | **`0.0%`** | **`+1.10 GB`** |
| **`llama-3.2-3b-q4`** *(native 131K)* | `37.56 tok/s` (`2.46 GB`) | `37.85` (`2.59`) | `36.81` (`2.83`) | `36.69` (`3.33`) | `35.80` (`4.31`) | **`35.26 tok/s` (`6.28 GB`)** | **`6.1%`** | **`+3.82 GB`** |
| **`qwen3.5-2b-mtp-q4`** *(native 32K)* | `50.18 tok/s` (`1.82 GB`) | `55.70` (`1.84`) | `54.25` (`1.86`) | **`51.87 tok/s` (`1.92 GB`)** | — | — | **`0.0%`** | **`+94 MB`** |

## Key Takeaways

- **All three native-128K small models scaled cleanly to `131,072` tokens** on `15.6 GB` RAM with `<= 6.1%` speed drop under `q4_0` KV cache quantization — well below the `12.48 GB` RSS ceiling.
- **`gemma-4-e2b`** is remarkably compact at `128K` (**only `+211 MB` RSS** over `4K`!) thanks to its sliding-window/hybrid attention architecture.
- **`llama-3.2-3b-q4`** grows linearly with KV cache (`+3.82 GB` at `128K`), so `compute_optimal_context()` checks live `headroom_gb` before unlocking `64K` or `128K`.
- **Empirical planner override:** `nadia bench-ctx <model-id>` saves `recommended_ctx` to `~/.nadia/setup_ctx_bench.json`, and `create_deployment_plan()` automatically picks it up when no explicit `--ctx` override is passed.
- *Honest note:* These sweeps measure *short-prompt* decode + KV allocation overhead at each context ceiling (`-c`). Very long filled prompts (`64K–128K` input tokens) take proportionally longer prefill (`TTFT`).
