# Raw Benchmark Data Archive (Schema v1.0)

Every benchmark number quoted in N.A.D.I.A.'s reports and docs is backed by a committed, machine-readable JSON file so anyone can inspect, audit, or re-plot the exact raw runs — including historical failures and re-checks.

## Active `v1.9.x` Linux x86_64 Results (`Ryzen 5 8600G`, AVX-512, Fedora 45)

| File | Contents |
| :--- | :--- |
| [snapdragon_x_plus_v193_all_models.json](snapdragon_x_plus_v193_all_models.json) | **`v1.9.3` Snapdragon X Plus Sweep** (`13/13` downloaded OK, `59/65` QA, `cold_loaded_after_unload == 0`; `nadia-compute v0.5.8` `--load-mode none` + auto `draft-mtp` + Ajax 9B `+50%` speed / `-4.08 GiB` vs mmap repack) |
| [snapdragon_x_plus_v192_all_models.json](snapdragon_x_plus_v192_all_models.json) | **`v1.9.2` Snapdragon X Plus 14-Model Sweep** (`14/14` OK, `63/70` QA, `cold_loaded_after_unload == 0`, PLE RSS `-40.4%` to `-43.0%`; battery `41%` / `4.2 GB` free RAM note documented) |
| [linux_ryzen5_8600g_v192_exact_all_modes.json](linux_ryzen5_8600g_v192_exact_all_modes.json) | **`v1.9.2-linux` 11-Model 5-Mode Exact Sweep** (Phase 25: `11/11` OK, Headless vs. raw `-1.3%` to `+3.0%`, `gemma-4-e2b` RSS `-34.7%`, `gemma-4-e4b` RSS `-54.5%` / `+3.0%` vs. raw) |
| [linux_ryzen5_8600g_phase25_proof.json](linux_ryzen5_8600g_phase25_proof.json) | **Phase 25 Linux Edge Optimizations Proof** (`nadia-profiler v0.5.3` + `nadia-compute v0.5.6`: `gemma-4-e2b` RSS **`-34.4%`**, `gemma-4-e4b` RSS **`-22.9%`** / **`+1.6%` tok/s**, `allow_mlock=False`, `cpu governor`/`zram` audits) |
| [linux_ryzen5_8600g_v191_post_vulkan_exact_all_modes.json](linux_ryzen5_8600g_v191_post_vulkan_exact_all_modes.json) | **`v1.9.1-linux` Post-Vulkan & `nadia-compute v0.5.4` Verification Sweep** (confirms CPU/GPU binary separation; `11/11` OK, Headless vs Raw **`-1.7%` to `+2.6%`** across all 10 completed pairs, `Serve-Only`/`Lite UI`/`Full UI` within **`±0.25 tok/s`**) |
| [linux_ryzen5_8600g_v191_cpu_vs_vulkan.json](linux_ryzen5_8600g_v191_cpu_vs_vulkan.json) | **`v1.9.1-linux` AMD Radeon 760M Vulkan iGPU Sweep** (note: `cpu` column ran pre-`v0.5.4` Vulkan binary w/ `-ngl 0`; vs. true pure-CPU AVX-512 in `post_vulkan_exact_all_modes.json`, CPU wins `11/11` prefill, `10/11` decode & MoE `olmoe` `+31.4%`, while Vulkan wins `gemma-4-e2b` decode `+4.6%`) |
| [linux_ryzen5_8600g_v191_exact_all_modes.json](linux_ryzen5_8600g_v191_exact_all_modes.json) | **`v1.9.1-linux` Exact-Timing 5-Mode Sweep** ([`run_linux_exact_compare.py`](../../../benchmarks/run_linux_exact_compare.py): Raw `llama.cpp` vs. Headless / `--serve-only` / Lite UI / Full UI using exact `timings.predicted_per_second`, `11/11` OK, `3` skipped) |
| [linux_ryzen5_8600g_v190_all_models.json](linux_ryzen5_8600g_v190_all_models.json) | *Superseded initial streamed sweep* (`11/14` GGUF, `0` errors) |
| [linux_ryzen5_8600g_v191_modes_vs_raw.json](linux_ryzen5_8600g_v191_modes_vs_raw.json) | **`v1.9.1-linux` 4-Way Comparison** (Raw `llama.cpp` vs. Headless / Lite UI / Full UI; Ollama not installed on host) |
| [linux_ryzen5_8600g_v191_serve_only_and_proof.json](linux_ryzen5_8600g_v191_serve_only_and_proof.json) | **`v1.9.1-linux` `--serve-only` vs. Full UI Parity & Anomaly Proofs** (exact `timings.predicted_per_second`, thinking-budget & `3B` `load_model` stall proofs) |

## Active `v1.3.0` & Standing Reference Results

| File | Script | Contents |
| :--- | :--- | :--- |
| [snapdragon_x_plus_v130_all_models.json](snapdragon_x_plus_v130_all_models.json) | [run_v05_tiered_ui_context.py](../../../benchmarks/run_v05_tiered_ui_context.py) | **`v1.3.0` 14-Model Release Sweep** (Phase 18 Modern Cozy UI; `14/14` ok, `64/70` QA, `+111.0%` to `+308.8%` vs. raw `llama.cpp`) |
| [snapdragon_x_plus_v120_all_models.json](snapdragon_x_plus_v120_all_models.json) | [run_v05_tiered_ui_context.py](../../../benchmarks/run_v05_tiered_ui_context.py) | **`v1.2.0` 14-Model Release Sweep** (`ABC/CBA/BAC` interleaved + raw `llama.cpp`; `14/14` ok, **`67/70` = `95.7%` QA**, zero Phase 16–17 overhead) |
| [snapdragon_x_plus_v120_30b_recheck.json](snapdragon_x_plus_v120_30b_recheck.json) | [run_v05_tiered_ui_context.py](../../../benchmarks/run_v05_tiered_ui_context.py) | **Clean `qwen3-30b-a3b-q2` Re-Check** (`30.34 / 21.19 / 27.55 tok/s`, `+270.4%` vs. raw `8.19`, `5/5` QA) |
| [snapdragon_x_plus_v120_serve_only_compare.json](snapdragon_x_plus_v120_serve_only_compare.json) | [run_serve_only_compare.py](../../../benchmarks/run_serve_only_compare.py) | **14-Model `--serve-only` vs. Full UI Comparison** (`14/14` lower gateway RSS: `-3.27 MB` med / `-16.47 MB` max; `+0.15%` med `tok/s` Δ; `/ui -> 404` & `X-NADIA-Client-Caps-Ack` verified) |
| [snapdragon_x_plus_v100_all_models.json](snapdragon_x_plus_v100_all_models.json) | [run_v05_tiered_ui_context.py](../../../benchmarks/run_v05_tiered_ui_context.py) | **`v1.0.0` 14-Model Release Sweep** (`ABC/CBA/BAC` interleaved + raw `llama.cpp`; `14/14` ok, `11/14` Full UI faster than `v0.8.0`, Full UI TTFT `-32.0%` to `-54.6%`, `64/70` QA) |
| [snapdragon_x_plus_v080_all_models.json](snapdragon_x_plus_v080_all_models.json) | [run_v05_tiered_ui_context.py](../../../benchmarks/run_v05_tiered_ui_context.py) | **`v0.8.0` 14-Model Release Sweep** (`ABC/CBA/BAC` interleaved + raw `llama.cpp`; `14/14` ok, `qwen2.5-1.5b-qnn` fixed at `62.41 tok/s` Full UI, `qwen2.5-1.5b-q4` & `deepseek-r1-1.5b-q4` `5/5` QA) |
| [snapdragon_x_plus_v080_fix_recheck.json](snapdragon_x_plus_v080_fix_recheck.json) | [run_v05_tiered_ui_context.py](../../../benchmarks/run_v05_tiered_ui_context.py) | **Targeted `v0.8.0-fix` Re-Check** (`llama-3.2-1b-q4` **`91.18 / 80.09 / 81.79 tok/s`** after passive-keyword fix; `qwen3-30b-a3b-q2` **`31.71 / 28.49 / 29.32 tok/s`**, `5/5` QA) |
| [snapdragon_x_plus_v080_full_comparison.json](snapdragon_x_plus_v080_full_comparison.json) | [run_v05_tiered_ui_context.py](../../../benchmarks/run_v05_tiered_ui_context.py) + [run_ollama_compare.py](../../../benchmarks/run_ollama_compare.py) | Pre-Pre-Phase-8 `v0.8.0` 3-way reference including Ollama `0.40.26` (`4K` default) baselines |
| [snapdragon_x_plus_v080_interleaved_check.json](snapdragon_x_plus_v080_interleaved_check.json) | [run_v05_tiered_ui_context.py](../../../benchmarks/run_v05_tiered_ui_context.py) | Clean 6-model interleaved order-bias investigation snapshot |
| [snapdragon_x_plus_golden.json](snapdragon_x_plus_golden.json) | [run_golden_sweep.py](../../../benchmarks/run_golden_sweep.py) | 20-Case Golden Assistant Dataset + Hot/Cold Tools (`11` models) |
| [snapdragon_x_plus_layer_baselines.json](snapdragon_x_plus_layer_baselines.json) | [run_layer_baselines.py](../../../benchmarks/run_layer_baselines.py) | All 6 layers baseline parity |
| [snapdragon_x_plus_phase5_context_scaling.json](snapdragon_x_plus_phase5_context_scaling.json) | `nadia bench-ctx` | Phase 5 Live `4K → 128K` Context Scaling (`q4_0` KV) |

## Archived Pre-`v0.8.0` Snapshots (`archive/`)

Superseded milestone JSON logs (`v0.1`–`v0.7.2`, Phases 1–4.6) are preserved in [`archive/`](archive/) for full historical traceability (including `snapdragon_x_plus_v072_all_models.json`, `snapdragon_x_plus_v071_full_comparison.json`, `snapdragon_x_plus_phase4.json`, `snapdragon_x_plus_vision_compare.json`, `snapdragon_x_plus_quality_sweep.json`, etc.).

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
