# Raw Benchmark Data Archive (Schema v1.0)

Every benchmark number quoted in N.A.D.I.A.'s reports and docs is backed by a committed, machine-readable JSON file in this directory so anyone can inspect, audit, or re-plot the exact raw runs — including failures and timeouts.

## Schema v1.0 Fields

- `schema_version`: `"1.0"`
- `timestamp_utc`: ISO-8601 UTC timestamp of the run
- `git_commit`: Short commit hash of `NADIA` at benchmark time
- `power_scheme`: Active OS power plan (e.g., Windows `Balanced`)
- `device`: OS, CPU arch, `ram_total_gib` (`1024³`), `ram_available_start_gib`
- `models`: SHA-256 hashes of every tested model artifact
- `runs` / `errors`: Individual iteration arrays (`1` warm-up discarded + `5` measured runs) plus verbatim errors

## Aggregate Suite Raw Data

| File | Script | Contents |
| :--- | :--- | :--- |
| [snapdragon_x_plus_controlled.json](snapdragon_x_plus_controlled.json) | [run_suite.py](../../../benchmarks/run_suite.py) | Phase 1.5 controlled 3B single-variable ablation, Ollama `v0.40.26`, 5-run QNN `1.5B`, 20Q text-index eval |
| [snapdragon_x_plus_1b_8b_gateway.json](snapdragon_x_plus_1b_8b_gateway.json) | [run_1b_8b_gateway.py](../../../benchmarks/run_1b_8b_gateway.py) | 5-run `1B` CPU vs OpenCL, fair 5-run `8B` (`--reasoning-budget 0`), live QNN SSE/concurrency/cancel |
| [snapdragon_x_plus_phase2.json](snapdragon_x_plus_phase2.json) | [run_phase2.py](../../../benchmarks/run_phase2.py) | Phase 2 speculation (`3B`, `1B→3B`, `8B`), direct slot persistence, synthetic `kvtc` tensor eval |
| [snapdragon_x_plus_phase2_e2e.json](snapdragon_x_plus_phase2_e2e.json) | [run_phase2_e2e.py](../../../benchmarks/run_phase2_e2e.py) | **Post-fix** live gateway E2E (`q8_0 + ngram-cache` & `q4_0 + ngram-mod`, `DELETE`), n-gram sweep, `q8_0` vs `q4_0` KV slots |
| [snapdragon_x_plus_layer_baselines.json](snapdragon_x_plus_layer_baselines.json) | [run_layer_baselines.py](../../../benchmarks/run_layer_baselines.py) | All 6 layers + apples-to-apples Phase 1.5 vs Phase 2 vs Raw `llama.cpp` vs Ollama parity |
| [snapdragon_x_plus_phase2_closure.json](snapdragon_x_plus_phase2_closure.json) | [run_phase2_closure.py](../../../benchmarks/run_phase2_closure.py) | Native `draft-mtp` (`Qwen3.5-2B-MTP`), real `432.2 MiB` `f16` `NKV2` `kvtc-slot` sweep (`3.81–22.04×`), live gateway `codec=kvtc` E2E |
| [snapdragon_x_plus_phase1_2_final.json](snapdragon_x_plus_phase1_2_final.json) | [run_phase1_2_final.py](../../../benchmarks/run_phase1_2_final.py) | **`BitNet b1.58 2B4T TQ2_0` (`59.0 tok/s`, `1.41 GiB`)**, **asymmetric sink-protected `NKV2` (`7.28×` at `3/3` recall!)**, `Qwen3-8B` `EAGLE-3`/`ngram-mod`/`ngram-map-k` |
| [snapdragon_x_plus_phase3.json](snapdragon_x_plus_phase3.json) | [run_phase3.py](../../../benchmarks/run_phase3.py) | Phase 3 MoE streaming: `OLMoE-1B-7B` (`89.97 tok/s`), `Qwen3-30B-A3B-Q2_K` (`31.99 tok/s`, `8.21 GiB`), OpenCL assertions, live `/nadia/moe-telemetry` E2E |
| [snapdragon_x_plus_phase3_compare.json](snapdragon_x_plus_phase3_compare.json) | [run_phase3_compare.py](../../../benchmarks/run_phase3_compare.py) | **Apples-to-apples MoE comparison**: N.A.D.I.A. Phase 3 vs Raw `llama.cpp` default vs Ollama `v0.40.26` on identical `OLMoE` & `Qwen3-30B-A3B` GGUFs |
| [snapdragon_x_plus_phase3_polish.json](snapdragon_x_plus_phase3_polish.json) | [run_phase3_polish.py](../../../benchmarks/run_phase3_polish.py) | **Fixed OpenCL Adreno MoE hybrid** (`OLMoE` `39.86 tok/s`, `30B-A3B` `13.71 tok/s` / `7.68 GiB`, `0` crashes) + **`NKV3` `zstd` vs `zlib` lossless KV slots** (`16.9–17.8×` faster save) |
| [snapdragon_x_plus_review_validation.json](snapdragon_x_plus_review_validation.json) | [run_review_validation.py](../../../benchmarks/run_review_validation.py) | **2026-12-26 Review Validation**: `KVT2` `5.92×` live async Gateway E2E, 10-fact/JSON/summary KV quality, **`BitNet` `0/10` vs `Llama 3B` `8/10` task-quality audit**, 6-prompt `ngram-mod` sweep, and **5-min `Qwen3-30B-A3B` thermal soak (`78.05 °C` peak, `0` errors)** |
| [snapdragon_x_plus_quality_sweep.json](snapdragon_x_plus_quality_sweep.json) | [run_quality_sweep.py](../../../benchmarks/run_quality_sweep.py) | **Full `1B → 30.5B` Quality Sweep (9 models + 6 A/B checks)**: `qwen3.5-2b`, `llama-3.2-3b`, `qwen3-8b`, `qwen3-30b-a3b` all **`12/12`**, `bitnet` **`0/12` (`10` loops caught)**, **zero quality drop vs raw `f16` on `3B` & `30B`** |
| [snapdragon_x_plus_gemma_quality.json](snapdragon_x_plus_gemma_quality.json) | [run_gemma_quality.py](../../../benchmarks/run_gemma_quality.py) | **Gemma 4 Quality & `OLMoE` `f16`-KV Fix**: `gemma-4-e2b` **`10/12` (`1.58 GiB`, `45.3 tok/s`)**, `gemma-4-e4b` **`10/12` (`3.07 GiB`)**, `gemma-4-26b-a4b-q2` **`11/12` (`9.33 GiB`)**, `olmoe` `f16` KV **`11/12` (`92.0 tok/s`)** |
| [snapdragon_x_plus_phase4.json](snapdragon_x_plus_phase4.json) | [run_phase4.py](../../../benchmarks/run_phase4.py) | **Phase 4 Live Optical OCR & CPU Voice I/O**: **Gate 5 `PASS`** (`10/10` OCR, `llm_qa=PASS`, `50.3 MB` peak, `0.2 MB` leak) · **Gate 6A/6B** (`4gb` `910 ms` best / `16gb` warm `34.5×` RT STT, `5.1×` RT TTS `0` OOV) |
| [snapdragon_x_plus_vision_compare.json](snapdragon_x_plus_vision_compare.json) | [run_vision_compare.py](../../../benchmarks/run_vision_compare.py) | **`nadia-vision` vs Raw `llama.cpp` vs Ollama (`Llama-3.2-3B`, `6,400` tok > `4K`)**: **`10/10`** (`2.293 GiB`, `16.67 s`, `0.0 MB` retained OCR RAM) vs `5/10` (`4K`) & `9/10` (`8K`, `81.5–247.5 s`); `149 KB` PNGs vs `700 MiB` `f16` KV (`4,805×` smaller) |
| [snapdragon_x_plus_phase45_ui.json](snapdragon_x_plus_phase45_ui.json) | [run_phase45_ui.py](../../../benchmarks/run_phase45_ui.py) | **Phase 4.5 Companion UI Gate (`PASS`)**: **`+6.14 MB`** UI overhead (`<= 80 MB`), **`42.86 KB`** offline bundle, 6/6 synced animation states, custom pack hot-loaded live, `kokoro_onnx` browser TTS WAV (`140.3 KB`) |
| [snapdragon_x_plus_phase45_ui_impact.json](snapdragon_x_plus_phase45_ui_impact.json) | [run_phase45_ui_impact.py](../../../benchmarks/run_phase45_ui_impact.py) | **With UI vs. Without UI Impact (`8` models, `1B → 30.5B` + QNN NPU)**: **`-2.05%` med `tok/s` Δ**, **`-2.9 ms` TTFT Δ**, **`+0.0–5.12 MB` gateway Δ**, **`31/32` live UI Q&A** (`Edge 159` PID-diff: `774 MB`) |
| [snapdragon_x_plus_golden.json](snapdragon_x_plus_golden.json) | [run_golden_sweep.py](../../../benchmarks/run_golden_sweep.py) | **20-Case Golden Assistant Dataset + Hot/Cold Tools (`11` models)**: **`81.5%` smaller tool prompt**, `cold_loaded: 3→0`, **`0` safety breaches**, **`7` models `20/20`** after zero-RAM math fix |
| [snapdragon_x_plus_phase46_assistant.json](snapdragon_x_plus_phase46_assistant.json) | [run_phase46_assistant.py](../../../benchmarks/run_phase46_assistant.py) | **Phase 4.6 Golden v2.0 (`30` cases, `6` models)**: `gemma-4-e2b` & `qwen3-30b-a3b-q2` **`30/30`**, `0` breaches, `cold_loaded: 4 → 0` |
| [snapdragon_x_plus_v05_tiered_ui_context.json](snapdragon_x_plus_v05_tiered_ui_context.json) | [run_v05_tiered_ui_context.py](../../../benchmarks/run_v05_tiered_ui_context.py) | **`v0.5.0` Auto-Optimal Context & Tiered UI Benchmark (`11` models)**: `0` OOMs, `-3.2 to +3.5 MB` Full vs Lite RSS Δ |
| [snapdragon_x_plus_phase5_context_scaling.json](snapdragon_x_plus_phase5_context_scaling.json) | `nadia bench-ctx` | **Phase 5 Live `4K → 128K` Context Scaling (`q4_0` KV)**: `gemma-4-e2b` **`46.30 tok/s @ 128K`** (`+211 MB`), `llama-3.2-1b-q4` **`86.94 tok/s @ 128K`**, `llama-3.2-3b-q4` **`35.26 tok/s @ 128K`** |
| [snapdragon_x_plus_v071_all_models.json](snapdragon_x_plus_v071_all_models.json) | [run_v05_tiered_ui_context.py](../../../benchmarks/run_v05_tiered_ui_context.py) | **`v0.7.1` Release Sweep (`11` models)**: standing per-release benchmark baseline before catalog expansion |
| [snapdragon_x_plus_v071_full_comparison.json](snapdragon_x_plus_v071_full_comparison.json) | `run_v071_full_comparison.py` | **`v0.7.1-opt` 14-Model Comparison vs. Ollama `0.40.26` & Raw `llama.cpp`**: **`+34.6%` to `+72.0%` faster** than Ollama; **`+108%` to `+272%` faster** than raw `llama.cpp` |
| [snapdragon_x_plus_v072_all_models.json](snapdragon_x_plus_v072_all_models.json) | [run_v05_tiered_ui_context.py](../../../benchmarks/run_v05_tiered_ui_context.py) | **`v0.7.2` 14-Model Release Sweep (`4K → 131K` auto-ctx)**: `13/13` GGUF models OK, `cold_loaded_after_unload = 0`, `9/13` **`5/5` QA** |

## Per-Layer Raw Data Snapshots (`layers/`)

Exported automatically by `python benchmarks/run_layer_baselines.py --export-layers-only`:

| Layer | Raw JSON Snapshot | Companion Doc |
| :--- | :--- | :--- |
| Layer 1 (`nadia-profiler`) | [layers/layer1_profiler.json](layers/layer1_profiler.json) | [../layers/layer1_profiler.md](../layers/layer1_profiler.md) |
| Layer 2 (`nadia-router`) | [layers/layer2_router.json](layers/layer2_router.json) | [../layers/layer2_router.md](../layers/layer2_router.md) |
| Layer 3 (`nadia-compute`) | [layers/layer3_compute.json](layers/layer3_compute.json) | [../layers/layer3_compute.md](../layers/layer3_compute.md) |
| Layer 4 (`nadia-memory`) | [layers/layer4_memory.json](layers/layer4_memory.json) | [../layers/layer4_memory.md](../layers/layer4_memory.md) |
| Layer 5 (`nadia-vision`) | [layers/layer5_vision.json](layers/layer5_vision.json) | [../layers/layer5_vision.md](../layers/layer5_vision.md) |
| Layer 6 (`nadia-voice`) | [layers/layer6_voice.json](layers/layer6_voice.json) | [../layers/layer6_voice.md](../layers/layer6_voice.md) |
