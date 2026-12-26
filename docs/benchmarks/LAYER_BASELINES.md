# N.A.D.I.A. Six-Layer Baseline Metrics

- **Host**: Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` total RAM, Windows 11 ARM64, Balanced power scheme)
- **Model**: `Llama-3.2-3B-Instruct-Q4_K_M.gguf` (SHA-256 `6c1a2b41…`), `qwen2.5-1.5b-qnn` (NPU provider check)
- **Reproducible Script & Raw JSON (Schema v1.0)**:
  - [benchmarks/run_layer_baselines.py](../../benchmarks/run_layer_baselines.py) → [results/snapdragon_x_plus_layer_baselines.json](results/snapdragon_x_plus_layer_baselines.json) (git `b04c32c`)
  - Paired KV slot & gateway E2E data: [results/snapdragon_x_plus_phase2_e2e.json](results/snapdragon_x_plus_phase2_e2e.json)
  - Phase 3 MoE & polish data: [results/snapdragon_x_plus_phase3.json](results/snapdragon_x_plus_phase3.json) · [results/snapdragon_x_plus_phase3_compare.json](results/snapdragon_x_plus_phase3_compare.json) · [results/snapdragon_x_plus_phase3_polish.json](results/snapdragon_x_plus_phase3_polish.json)

> **Why this file exists**: Whenever a new layer capability or optimization lands (Phase 3 MoE streaming, Phase 4 optical OCR/voice, Phase 4.5 mascot UI, or native `SubTernary` / `kvtc`), re-run `benchmarks/run_layer_baselines.py` and compare directly against these baselines so every win **and regression** is measured apples-to-apples.

## 1. Per-Layer Baseline Scorecard (Phase 1.5 → Phase 2 → Phase 3)

| Layer / Repo | Profile Doc | Raw JSON | Primary Baseline Metric(s) | Phase 1.5 Baseline | Phase 2 Measured | Phase 3 Measured (incl. Polish) | Next Phase Target |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Layer 1** (`nadia-profiler`) | [layer1_profiler.md](layers/layer1_profiler.md) | [JSON](results/layers/layer1_profiler.json) | `probe_hardware()` / `compute_memory_budget()` median latency | *(not timed)* | `3,951.6 ms` / `0.01 ms` (`16gb` tier, `7.52 GB` model budget, `8` cores) | Unchanged (`sata_ssd` drives Phase 3 `-ub 256` policy) | `< 500 ms` cached/fast probe on repeated CLI calls (Phase 4+) |
| **Layer 2** (`nadia-router`) | [layer2_router.md](layers/layer2_router.md) | [JSON](results/layers/layer2_router.json) | `plan_dispatch()` latency, honest NPU & OpenCL MoE routing | `htp_ready=True`, `providers=['qnn']` | **`0.00 ms` median** (`0.00–0.02 ms`), `htp_ready=True`, `providers=['qnn']` | **`moe-hybrid` policy added**; **OpenCL Adreno MoE crash fixed** (omits `--moe-cache-mib`, safe CPU `auto` default kept) | Automated `ToRc` / NPU prefill offload policy (Phase 4+) |
| **Layer 3** (`nadia-compute`) | [layer3_compute.md](layers/layer3_compute.md) | [JSON](results/layers/layer3_compute.json) | `Llama 3.2 3B` **fresh prose** (`tg` med / RSS) & Tier A Ternary | `33.22 tok/s` / `2.276 GiB` | `ngram-mod q8_0`: `28.66 tok/s` (`spec=none` best); **`BitNet 2B4T`: `59.00 tok/s` (`1.41 GiB`)** | Dense unchanged; OpenCL Adreno `OLMoE` fixed: **`39.86 tok/s` (`f16` KV)** vs `17.99` (`q8_0`) | `>= 2.5–4.24×` via native `SubTernary` / `openset-llm` MTP |
| **Layer 3** (`nadia-compute`) | [layer3_compute.md](layers/layer3_compute.md) | [JSON](results/layers/layer3_compute.json) | `Llama 3.2 3B` **code** & **Phase 3 MoE** (`tg` med / RSS) | `32.86 tok/s` / `2.300 GiB` | **`3B` code `ngram-mod q8_0`: `50.79 tok/s`** (`1.55×`, `2.373 GiB`) | **`OLMoE`: `89.97` (`75.09` h2h, `4.16–4.18 GiB`)** · **`30B-A3B`: `31.99` (`29.68` h2h, `8.21 GiB`, OpenCL `-ngl 8`: `13.71`, `7.68 GiB`)** | Re-test OpenCL when upstream `ggml-opencl` improves Adreno MoE perf |
| **Layer 4** (`nadia-memory`) | [layer4_memory.md](layers/layer4_memory.md) | [JSON](results/layers/layer4_memory.json) | `plan_residency()`; 4K KV compression & save latency; MoE telemetry | *(no persistence; cold `~51 s`)* | `0.01 ms`; **`KVT2` `7.28×` (`3/3` recall)**; `q4_0` `113.41 MiB`, `zlib L1` `4.2–7.5 s` save | **`ClassLruTracker` + `/nadia/moe-telemetry` PASS** (`4.22 GB` IO, `-ub 256`); **`NKV3` `zstd L1`: `312.7 ms` (`q8_0`, `17.8×` faster) / `193.7 ms` (`q4_0`, `16.9×` faster)** | Per-expert ID hook if runtime exposes it; Phase 4 OCR archive |
| **Layer 5** (`nadia-vision`) | [layer5_vision.md](layers/layer5_vision.md) | [JSON](results/layers/layer5_vision.json) | 20-question text-index eval (`recall@3` / `precision@3` / `abstention` / latency) | `1.000` / `0.682` / `1.000` / `0.12 ms` *(text index only)* | **`1.000` / `0.714` / `1.000` / `0.11 ms`** *(text index only, no OCR yet)* | Unchanged *(no OCR yet)* | Live image archival + transient OCR workers `<= 200 MB` spike, `0` leaked RAM (Phase 4) |
| **Layer 6** (`nadia-voice`) | [layer6_voice.md](layers/layer6_voice.md) | [JSON](results/layers/layer6_voice.json) | `recommend_full_stack()` selection latency & Gate 6 contract evaluator | *(not timed)* | **`22.59 ms` median** (`silero-vad` + `tstt` + `chotu-tts`, contract pass `true` across 4/8/16 GB) | Unchanged *(contracts only)* | Live VAD + STT + streaming TTS `< 1 s` first audio, `RTF < 1.0` (Phase 4) |

## 2. How to Re-Run Before Merging New Layers or Optimizations

```powershell
# Re-run full 6-layer baseline + Phase 1.5 vs Phase 2 vs Ollama parity matrix
.\.venv\Scripts\python.exe benchmarks\run_layer_baselines.py

# Re-run Phase 3 MoE sweep + OpenCL hybrid + zstd KV codec polish
.\.venv\Scripts\python.exe benchmarks\run_phase3.py
.\.venv\Scripts\python.exe benchmarks\run_phase3_polish.py
```

*Back to [Cross-Size Benchmark Index](../BENCHMARKS.md) · See [Phase 3 Comparative Report](../PHASE3_REPORT.md).*
