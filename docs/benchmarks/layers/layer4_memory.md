# Layer 4 Benchmark Profile — `nadia-memory`

- **Standalone Repo**: [nadia-memory](https://github.com/betosalvestrini/nadia-memory)
- **Responsibility**: Storage-aware `mmap`/`mlock` residency, MoE cache admission, lossless `.nkv` KV-cache session persistence, and `kvtc` PCA + int4/int8 tensor codec.
- **Raw Data Snapshot**: [results/layers/layer4_memory.json](../results/layers/layer4_memory.json)
- **Re-Run Command**: `python benchmarks/run_phase2_e2e.py` & `python benchmarks/run_layer_baselines.py`

## Phase-over-Phase Progression (`~3,944`-Token 3-Needle Cold-Restart Recall)

| Metric | Phase 1.5 | Phase 2 (Pre-Fix, `zlib L6`) | Phase 2 (Post-Fix, `zlib L1` + `--kv-quant`) | Next Target |
| :--- | :--- | :--- | :--- | :--- |
| `plan_residency()` latency | *(not timed)* | `0.01 ms` | **`0.01 ms`** | Live `ClassLRU` MoE hit-rate (Phase 3) |
| **Gateway `q8_0` `.nkv` resume** | *(no persistence; cold `~51 s`)* | `5.48 s` query (`8.38×`), `9.32 s` save, `221.60 MiB`, `3/3` | `5.85 s` query (`9.40×`), `9.20 s` save, `221.97 MiB`, `3/3`, **`DELETE` verified** | Skip Python `byte_shuffle` or use `zstd` for `< 1 s` save |
| **Gateway `q4_0` `.nkv` resume** | *(no `--kv-quant` CLI)* | *(direct `llama-server` only)* | **`113.41 MiB` (`-48.9%`)**, **`5.27 s` save (`-42.7%`)**, **`2.42 s` restore (`-32.2%`)**, `2.18 GiB` RSS, **`3/3`** | In-engine `kvtc` for `5–20×` on real slots |
| **Synthetic `kvtc` tensor codec** | — | `31.17×` (8b) / `64.99×` (4b) | `31.17×` (`cos=0.99992`) / `64.99×` (`cos=0.98019`) | — |
| **Real `f16` `NKV2` (`kvtc-slot`, `432.2 MiB`)** | — | *(not wired)* | **`r=0.5,b=8`: `113.45 MiB` (`3.81×`, `3/3`, gw E2E `6.18×`)**; `r=0.25,b=8`: `6.97×` (`0/3`); `r=0.25,b=4`: `12.03×` (`0/3`); `r=0.125,b=4`: `22.04×` (`0/3`) | Calibrated / RoPE-aware PCA to keep `3/3` at `>= 6–12×` |
| **Ollama `v0.40.26` restart** | — | — | `138.09 s` (`0.95×`, re-reads all 4K tokens), `3/3` | — |

*Back to [Six-Layer Baselines](../LAYER_BASELINES.md) · [Raw Data Catalog](../results/README.md).*
