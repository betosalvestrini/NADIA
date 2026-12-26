# N.A.D.I.A. Benchmarks — Cross-Size Index & Best Configurations

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GB` RAM, Windows 11 ARM64) host — never formula estimates (`Est tok/s*`).

## Per-Model-Size Benchmark Files

| Size Class | Detailed Report | Models Tested | Best Runtime & Key Win |
| :--- | :--- | :--- | :--- |
| **1B** | [docs/benchmarks/1b.md](benchmarks/1b.md) | `llama-3.2-1b-q4` (`0.75 GB`) | **CPU `-t 8` (repacked)**: `445.53 pp / 92.38 tg` (`2.3–3.0×` faster decode than OpenCL GPU) |
| **1.5B** | [docs/benchmarks/1.5b.md](benchmarks/1.5b.md) | `qwen2.5-1.5b-q4`, `qwen2.5-1.5b-qnn` | **Hexagon NPU (`QNN HTP`)**: **`63.3–66.6 tok/s` decode**, `0.00s` warm cache, `71.2 ms` SSE TTFT, **`-97.2%` tokens** with Optical Recall (`3/3`) |
| **3B** | [docs/benchmarks/3b.md](benchmarks/3b.md) | `llama-3.2-3b-q4` (`1.88 GB`), `llama-3.2-3b-qnn` *(compat note)* | **CPU `-t 6 q8_0 -np 1 --no-repack`**: **`2.266 GB` RSS (`-48%` vs raw)**, **`2.38×` faster 4K prefill & `1.56×` faster decode vs. Ollama `v0.40.26`**, `3/3` recall |
| **8B** *(largest fit)* | [docs/benchmarks/8b.md](benchmarks/8b.md) | `qwen3-8b-q4` (`4.68 GiB`) | **CPU `-t 6/8 q8_0 -np 1 --no-repack --no-think`**: **`4.825 GB` RSS (`-4.1 GB` vs raw)**, **`2.6×` faster load**, **`3/3` recall** (raw: `0/3`, Ollama: timed out) |

## Quick Recommendation Table (Snapdragon X Plus, 15.6 GB RAM)

| If You Want… | Recommended Model & Command |
| :--- | :--- |
| **Zero-config automatic setup** | `nadia setup` |
| **Lowest power + fastest live search & SSE** | `nadia serve qwen2.5-1.5b-qnn --web-search --optical-recall` (Hexagon NPU, `~1.92 GB` RSS) |
| **Fastest tiny CPU chat** | `nadia run llama-3.2-1b-q4 --offload cpu --threads 8` |
| **Best RAM-safe 3B daily driver** | `nadia serve llama-3.2-3b-q4 --offload cpu --repack auto` (`~2.27 GB` RSS when `--repack off`) |
| **Maximum model quality on 15.6 GB** | `nadia serve qwen3-8b-q4 --offload cpu --threads 8 --repack off --no-think` (`4.83 GB` RSS) |

*Note: On Windows Adreno X1-45 drivers, `ggml-org/llama.cpp b13721` Vulkan hung during shader init; OpenCL Adreno ran cleanly across all size classes.*
