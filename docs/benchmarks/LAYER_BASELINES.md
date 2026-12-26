# N.A.D.I.A. Six-Layer Baseline Metrics

- **Host**: Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` total RAM, Windows 11 ARM64, Balanced power scheme)
- **Model**: `Llama-3.2-3B-Instruct-Q4_K_M.gguf` (SHA-256 `6c1a2b41…`), `qwen2.5-1.5b-qnn` (NPU provider check)
- **Reproducible Script & Raw JSON (Schema v1.0)**:
  - [benchmarks/run_layer_baselines.py](../../benchmarks/run_layer_baselines.py) → [results/snapdragon_x_plus_layer_baselines.json](results/snapdragon_x_plus_layer_baselines.json) (git `b04c32c`)
  - Paired KV slot & gateway E2E data: [results/snapdragon_x_plus_phase2_e2e.json](results/snapdragon_x_plus_phase2_e2e.json)

> **Why this file exists**: Whenever a new layer capability or optimization lands (Phase 3 MoE streaming, Phase 4 optical OCR/voice, Phase 4.5 mascot UI, or native `SubTernary` / `kvtc`), re-run `benchmarks/run_layer_baselines.py` and compare directly against these baselines so every win **and regression** is measured apples-to-apples.

## 1. Per-Layer Baseline Scorecard (Phase 1.5 vs. Phase 2)

| Layer / Repo | Primary Baseline Metric(s) | Phase 1.5 Baseline | Phase 2 Measured | Delta (Phase 2 vs. 1.5) | Next Phase Target |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Layer 1** (`nadia-profiler`) | `probe_hardware()` / `compute_memory_budget()` median latency | *(not timed)* | `3,951.6 ms` / `0.01 ms` (`16gb` tier, `7.52 GB` model budget, `8` cores) | Baseline established | `< 500 ms` cached/fast probe on repeated CLI calls (Phase 3+) |
| **Layer 2** (`nadia-router`) | `plan_dispatch()` latency, honest NPU check (`verify_qnn_htp_ep`) | `htp_ready=True`, `providers=['qnn']` | **`0.00 ms` median** (`0.00–0.02 ms`), `htp_ready=True`, `providers=['qnn']` | Latency baseline established; honest CPU fallback verified on simulated hosts | Automated `ToRc` / OpenCL / NPU prefill offload policy (Phase 3) |
| **Layer 3** (`nadia-compute`) | `Llama 3.2 3B` **fresh prose** (`tg` med / RSS) | `33.22 tok/s` / `2.276 GiB` | `ngram-mod q8_0`: `28.66 tok/s` / `2.353 GiB` (`q4_0`: `27.22` / `2.216 GiB`) | **`-13.7%` to `-18.1%`** *(keep `spec=none` for prose!)* | `>= 2.5–4.24×` via native `SubTernary` / `openset-llm` MTP |
| **Layer 3** (`nadia-compute`) | `Llama 3.2 3B` **code editing** (`tg` med / RSS) | `32.86 tok/s` / `2.300 GiB` | **`ngram-mod q8_0`: `50.79 tok/s`** (`49.92–53.55`) / `2.373 GiB` (`115/115` accepted) | **`+54.6%` (`1.55×`)** for `+0.073 GiB` RSS | `>= 2.5–4.24×` via native `SubTernary` / MTP |
| **Layer 4** (`nadia-memory`) | `plan_residency()` latency; 4K cold-restart recall; `.nkv` size | `plan_residency`: *(not timed)*; 4K restart: cold prefill (`~46–52 s`) | **`0.01 ms`** residency; **`.nkv` `q8_0`: `8.38×` query (`5.30×` w/ restore, `3/3`)**; **`q4_0`: `112.99 MiB` (`-49.0%`, `3/3`)**; synthetic `kvtc` `31.17–64.99×` | **New persistence capability** (`16.0×` faster post-restart vs Ollama `138.1 s`) | Live `ClassLRU` MoE hit-rate telemetry (Phase 3); in-engine `kvtc` `5–20×` on real slots |
| **Layer 5** (`nadia-vision`) | 20-question text-index eval (`recall@3` / `precision@3` / `abstention` / latency) | `1.000` / `0.682` / `1.000` / `0.12 ms` *(text index only)* | **`1.000` / `0.714` / `1.000` / `0.11 ms`** *(text index only, no OCR yet)* | Flat (`+0.032` prec@3, `-0.01 ms`) | Live image archival + transient OCR workers `<= 200 MB` spike, `0` leaked RAM (Phase 4) |
| **Layer 6** (`nadia-voice`) | `recommend_full_stack()` selection latency & Gate 6 contract evaluator | *(not timed)* | **`22.59 ms` median** (`silero-vad` + `tstt` + `chotu-tts`, contract pass `true` across 4/8/16 GB) | Baseline established *(contracts only, no live audio yet)* | Live VAD + STT + streaming TTS `< 1 s` first audio, `RTF < 1.0` (Phase 4) |

## 2. How to Re-Run Before Merging New Layers or Optimizations

```powershell
# Re-run full 6-layer baseline + Phase 1.5 vs Phase 2 vs Ollama parity matrix
.\.venv\Scripts\python.exe benchmarks\run_layer_baselines.py

# Re-run Phase 2 live gateway E2E + n-gram sweep + q8_0 vs q4_0 KV slot check
.\.venv\Scripts\python.exe benchmarks\run_phase2_e2e.py
```

*Back to [Cross-Size Benchmark Index](../BENCHMARKS.md) · See [Phase 2 Comparative Report](../PHASE2_REPORT.md).*
