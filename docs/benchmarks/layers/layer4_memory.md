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
| **Real `f16` `NKV2` (`kvtc-slot`, `432.2 MiB`)** | — | *(not wired)* | `r=0.5,b=8`: `113.45 MiB` (`3.81×`, `3/3`, `205 s` full SVD); naive `6.97–22.04×`: `0/3` | Replaced by sink-protected asymmetric `KVT2` below |
| **Asymmetric Sink-Protected `KVT2` + rSVD (`432.2 MiB`)** | — | — | **`K=0.5/4b,V=0.25/4b`: `59.36 MiB` (`7.28×`, `20.6 s`, `3/3` recall!)** · `K=0.35/8b,V=0.2/4b`: **`6.64×` (`15.7 s`, `3/3`)** · `K=0.5/8b,V=0.25/4b`: **`5.09×` (`20.0 s`, `3/3`)** · `K=0.25/8b,V=0.125/4b`: `8.83×` (`10.6 s`, `2/3`) | **Phase 2 `>= 5–20×` gate PASSED at `7.28×` (`3/3` recall)!** |
| **Phase 3 `ClassLruTracker` + `/nadia/moe-telemetry`** | — | — | **Live `OLMoE` E2E PASS**: `4.297 GiB` RSS, `4.22 GB` load read, `0.0 MB/s` steady, `pressure=ok`, `75.75 tok/s` | Add per-expert ID hook from C++ runtime if exposed |
| **Phase 3 Polish `NKV3` `zstd L1` vs `zlib L1`** | — | — | **`q8_0` (`182.67 MiB`): `312.7 ms` save (`17.8×`) / `209.3 ms` restore (`4.6×`)** · **`q4_0` (`96.73 MiB`): `193.7 ms` save (`16.9×`) / `118.2 ms` restore (`4.7×`)** · SHA-256 `PASS` | Optional `nadia-memory[zstd]` extra (auto-fallback to `zlib`) |
| **Post-Review `KVT2` Gateway E2E (`async_save=true`) + 10-Fact Quality** | — | — | **`5.92×` live E2E** (`326.2 → 55.1 MiB`, `/health <= 278.7 ms`, `3/3`, `DELETE`); **10-fact/JSON**: `10/10` & `4/4` across `f16`, `KVT2`, and `q4_0 + NKV3 zstd` | Atomic `os.replace()` + cancel + stale-temp cleanup verified |
| **Ollama `v0.40.26` restart** | — | — | `138.09 s` (`0.95×`, re-reads all 4K tokens), `3/3` | — |

*Back to [Six-Layer Baselines](../LAYER_BASELINES.md) · [Raw Data Catalog](../results/README.md).*
