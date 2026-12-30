# N.A.D.I.A. Benchmarks — Cross-Size Index & Controlled Methodology

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GiB` total RAM, Windows 11 ARM64) host — never formula estimates (`Est tok/s*`).

**Units**: `GiB` = binary gibibytes (`1024³` bytes); `GB` = decimal gigabytes (`1000³` bytes). Memory values are process-tree RSS (peak observed during the case) unless explicitly labeled system-wide RAM. Short `llama-bench` micro-benchmarks, 5-run HTTP API tests, and 4K recall tests are separate experiment classes and are not mixed in a single table.

- **Raw Data Archive (Schema v1.0, per-run & per-layer JSONs)**: **[docs/benchmarks/results/README.md](benchmarks/results/README.md)**
- **`v1.0.0` 14-Model Release Sweep (`4K → 128K` auto-ctx, interleaved `ABC/CBA/BAC`)**: **[docs/benchmarks/v100_all_models.md](benchmarks/v100_all_models.md)** (`14/14` models OK, **`11/14` Full UI faster than `v0.8.0`**, Full UI TTFT **`-32.0%` to `-54.6%`**, `olmoe-1b-7b-q4` **`92.31 / 71.04 / 74.24 tok/s`**, `llama-3.2-1b-q4` **`86.01 / 67.53 / 86.17 tok/s`**, **`13/13` GGUFs `+106.2%` to `+879.0%` vs. raw `llama.cpp`**, **`64/70` (`91.4%`) live QA**, `cold_loaded_after_unload == 0` on all 14) · [raw JSON](benchmarks/results/snapdragon_x_plus_v100_all_models.json)
- **`v0.8.0` 14-Model Release Sweep (`4K → 128K` auto-ctx, interleaved `ABC/CBA/BAC`)**: **[docs/benchmarks/v080_all_models.md](benchmarks/v080_all_models.md)** (`14/14` models OK, **`66/70` (`94.3%`) live QA**, `qwen2.5-1.5b-qnn` NPU restored at **`64.73 / 62.51 / 62.41 tok/s`**, `qwen2.5-1.5b-q4` & `deepseek-r1-1.5b-q4` **`5/5` QA**, **`13/13` GGUFs `+116.3%` to `+397.8%` faster than raw `llama.cpp`**, **`13/13` faster than Ollama `0.40.26` ref**, Full UI **`+7.4%` to `+176.1%` vs. `v0.7.2`**) · [raw JSON](benchmarks/results/snapdragon_x_plus_v080_all_models.json) · [fix recheck JSON](benchmarks/results/snapdragon_x_plus_v080_fix_recheck.json)
- **`v0.8.0` Pre-Release 3-Way Comparison vs. Ollama `0.40.26` & Raw `llama.cpp`**: [raw JSON](benchmarks/results/snapdragon_x_plus_v080_full_comparison.json)
- **Archived Pre-`v0.8.0` Suites (`v0.1`–`v0.7.2`)**: [docs/benchmarks/results/archive/](benchmarks/results/archive/) (incl. `snapdragon_x_plus_v072_all_models.json`, `snapdragon_x_plus_v071_full_comparison.json`)
- **Phase 5 Context Scaling (`nadia bench-ctx`)**: **[docs/benchmarks/phase5_context_scaling.md](benchmarks/phase5_context_scaling.md)** (`4K → 128K` sweep under `q4_0` KV cache: `gemma-4-e2b` **`46.30 tok/s @ 128K`**, `+211 MB` RSS; `llama-3.2-1b-q4` **`86.94 tok/s @ 128K`**; `llama-3.2-3b-q4` **`35.26 tok/s @ 128K`**, `-6.1%`)
- **Quality & Optimization-Regression Suite (`1B` → `30.5B`)**: **[docs/benchmarks/QUALITY.md](benchmarks/QUALITY.md)** (`nadia quality <model-id>`, 12 prompts / 7 categories + loop detector)
- **Per-Layer Benchmarks**: [Layer 1 (`profiler`)](benchmarks/layers/layer1_profiler.md) · [Layer 2 (`router`)](benchmarks/layers/layer2_router.md) · [Layer 3 (`compute`)](benchmarks/layers/layer3_compute.md) · [Layer 4 (`memory`)](benchmarks/layers/layer4_memory.md) · [Layer 5 (`vision`)](benchmarks/layers/layer5_vision.md) · [Layer 6 (`voice`)](benchmarks/layers/layer6_voice.md)
- **Reproducible 5-Run Suite Scripts**:
  - [benchmarks/run_suite.py](../benchmarks/run_suite.py) → [snapdragon_x_plus_controlled.json](benchmarks/results/archive/snapdragon_x_plus_controlled.json) (3B ablation, Ollama, 5-run QNN, 20Q text-index eval)
  - [benchmarks/archive/run_1b_8b_gateway.py](../benchmarks/archive/run_1b_8b_gateway.py) → [snapdragon_x_plus_1b_8b_gateway.json](benchmarks/results/archive/snapdragon_x_plus_1b_8b_gateway.json) (5-run 1B, fair 5-run 8B, live gateway reliability)
  - [benchmarks/archive/run_phase2.py](../benchmarks/archive/run_phase2.py) → [snapdragon_x_plus_phase2.json](benchmarks/results/archive/snapdragon_x_plus_phase2.json) (Phase 2 speculation, direct slot persistence, synthetic `kvtc`)
  - [benchmarks/archive/run_phase2_e2e.py](../benchmarks/archive/run_phase2_e2e.py) → [snapdragon_x_plus_phase2_e2e.json](benchmarks/results/archive/snapdragon_x_plus_phase2_e2e.json) (Phase 2 live `nadia serve` E2E, n-gram sweep, `q8_0` vs `q4_0` KV slots)
  - [benchmarks/run_layer_baselines.py](../benchmarks/run_layer_baselines.py) → [snapdragon_x_plus_layer_baselines.json](benchmarks/results/snapdragon_x_plus_layer_baselines.json) (6-layer baselines + Phase 1.5 vs Phase 2 vs Raw `llama.cpp` vs Ollama parity)

## Per-Model-Size Benchmark Files

| Size Class | Detailed Report | Models Tested | Key Scoped Finding (Controlled 5-Run HTTP) |
| :--- | :--- | :--- | :--- |
| **1B** | [docs/benchmarks/1b.md](benchmarks/1b.md) | `llama-3.2-1b-q4` (`0.75 GiB`) | CPU `-t 8` (`71.28` median `tg`, `580.38 pp`) was **`2.59×` faster on decode** than OpenCL Adreno (`27.52 tg`) |
| **1.5B** | [docs/benchmarks/1.5b.md](benchmarks/1.5b.md) | `qwen2.5-1.5b-q4`, `qwen2.5-1.5b-qnn` | Near-native QNN parity (`61.39` median `tg`, `61.33–62.09` range, `provider_configured=['qnn']`); live SSE, 2-client concurrency & cancel recovery **PASS**; gateway text-index recall **`2/3`** (1.5B missed 1 of 3 injected facts) |
| **3B** | [docs/benchmarks/3b.md](benchmarks/3b.md) | `llama-3.2-3b-q4` (`1.88 GiB`), `llama-3.2-3b-qnn` *(compat issue)* | **`--no-repack` trade-off**: saves **`1.87 GiB` peak RSS** (`4.146` → `2.275 GiB`) and cuts load (`2.31` → `1.58 s`), keeps decode flat (`34.54` → `34.96 tg`), at **`-61%` prefill** (`176.06` → `68.52 pp`). Beat tested Ollama `v0.40.26` config on decode (`34.96` vs `22.01 tg`) & RSS (`2.275` vs `2.588 GiB`). Simulated low-RAM `FAIL` (`0.31–0.66 tok/s`) restored. |
| **8B** *(15.6 GiB host only)* | [docs/benchmarks/8b.md](benchmarks/8b.md) | `qwen3-8b-q4` (`4.68 GiB`) | Fair `--reasoning-budget 0` on **both**: raw repacked (`8.123 GiB`, `19.25 tg`) failed 4K recall on `7.83 GiB` free RAM; NADIA `--no-repack` (`4.871 GiB`, `16.86 tg`, `3.05 s` load) passed **`3/3`**. |
| **Phase 2** | [docs/benchmarks/phase2.md](benchmarks/phase2.md) | `3B`/`1B`/`8B` speculation, n-gram sweep, KV store (`q8_0` vs `q4_0`) | **`ngram-mod` `1.29×` med / `1.61×` peak** (`115/115` accepted) on code; draft `1B→3B` slower (`0.56–0.68×`); **live gateway E2E `8.38×` query resume (`5.30×` w/ restore, `3/3`)**; **`q4_0` + `.nkv` `-49.0%` disk (`112.99 MiB`, `3/3`)**; synthetic `kvtc` `31–65×` |
| **Layers 1–6** | [docs/benchmarks/LAYER_BASELINES.md](benchmarks/LAYER_BASELINES.md) | Per-layer baselines + Phase 1.5 vs Phase 2 vs Ollama parity | Fresh `33.22` (`spec=none`) vs **`50.79 tok/s`** code (`ngram-mod`, `1.55×` P1.5, **`2.19×` Ollama**); **4K restart `8.65 s` total vs Ollama `138.09 s` (`16×` faster)**; L1–L6 baselines locked |
| **Phase 3 (MoE)** | [docs/benchmarks/phase3.md](benchmarks/phase3.md) | `OLMoE-1B-7B` (`3.92 GiB`), `Qwen3-30B-A3B-Q2_K` (`10.49 GiB`) | **`OLMoE`: `89.97 tok/s`** (`4.16 GiB`) · **`30B-A3B`: `31.99 tok/s` (`8.21 GiB`, `2.95 s` load, `1.73×` faster than dense `8B`!)** — **Phase 3 gate PASSED** |
| **Phase 4.5 (UI Impact)** | [docs/benchmarks/phase45_ui.md](benchmarks/phase45_ui.md) | 8 models (`1B → 30.5B` + Hexagon NPU) | **`-2.05%` med `tok/s` Δ**, **`-2.9 ms` med TTFT Δ**, **`+0.0–5.1 MB` gateway Δ**, **`31/32` live UI Q&A** *(separate Edge `159` browser = `774 MB`)* |

## 20-Question Text-Index Retrieval Evaluation (`OpticalMemoryIndex`, NO Image OCR Yet)

Measured via `benchmarks/run_suite.py` over 15 indexed technical summary/tag pages and 20 queries (15 answerable + 5 abstention): `recall@3 = 1.000`, `precision@3 = 0.682`, `abstention_accuracy = 1.000` (`5/5`), median latency **`0.12 ms`**.

## Validation Status
- **Phase 1.5**: **`CLOSED`** (`INTEGRATION_TESTED` & `HARDWARE_VALIDATED` on Windows 11 ARM64 `15.60 GiB` Snapdragon X Plus). See [PHASE1_5_REPORT.md](archive/phases/PHASE1_5_REPORT.md).
- **Phase 2**: **`PARTIAL`** (`INTEGRATED` & `HARDWARE_VALIDATED` on Windows 11 ARM64; full `>= 2.5–4.24×` & `5–20×` real-slot gate remains `OPEN` pending native `SubTernary` / `kvtc`). See [PHASE2_REPORT.md](archive/phases/PHASE2_REPORT.md).
- **Phase 1 Physical 4 GB Acceptance**: **`PENDING`** (requires 30-minute sustained soak at `>= 6 tok/s` on a genuine 4 GB Linux device).
