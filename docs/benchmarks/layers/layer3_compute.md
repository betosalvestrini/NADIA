# Layer 3 Benchmark Profile — `nadia-compute`

- **Standalone Repo**: [nadia-compute](https://github.com/betosalvestrini/nadia-compute)
- **Responsibility**: Native runtime adapters (`ik_llama`/`llama.cpp`, `bitnet`, `openset`, `beebit`, `qnn`), prebuilt installer, and speculative decoding CLI wiring.
- **Raw Data Snapshot**: [results/layers/layer3_compute.json](../results/layers/layer3_compute.json)
- **Re-Run Command**: `python benchmarks/run_layer_baselines.py` (parity) / `python benchmarks/run_phase2_e2e.py` (n-gram sweep)

## Phase-over-Phase Progression (`Llama 3.2 3B Q4_K_M`, `-t 6`, `-c 4096`, `--no-repack`)

| Workload / Metric | Phase 1 (`-t 4`) | Phase 1.5 (`spec=none`) | Phase 2 (`ngram-mod q8_0`) | Phase 2 (`ngram-mod q4_0`) | Next Target |
| :--- | ---: | ---: | ---: | ---: | :--- |
| **Fresh prose decode (`tg`)** | `~25–30 tok/s` | **`33.22 tok/s`** (`2.276 GiB`) | `28.66 tok/s` (`-13.7%`) | `27.22 tok/s` (`2.216 GiB`) | Keep `spec=none` for chat |
| **Code editing decode (`tg`)** | *(not run)* | `32.86 tok/s` (`2.300 GiB`) | **`50.79 tok/s`** (**`1.55×`**) | `36.08 tok/s` (`1.10×`, `2.228 GiB`) | `>= 2.5–4.24×` (`SubTernary`/MTP) |
| **Post-fix n-gram sweep (`3B` code)** | — | `none`: `33.14 tok/s` | **`ngram-mod`: `50.71 tok/s`** (`50.58–51.05`) | `ngram-cache`: `39.84 tok/s` | Expose workload presets |
| **Hexagon NPU `1.5B` QNN** | `13.9–24.6` (low RAM) | **`61.39 tok/s`** (5-run med) | *(unchanged)* | *(unchanged)* | Verified 3B+ QNN model |
| **Native MTP (`Qwen3.5-2B-MTP`, `1.24 GiB`)** | — | — | `spec=none`: **`46.58` fresh / `46.16` code** (`1.58 GiB`) | `draft-mtp n=2`: `30.59` / `34.85` (`~61%` acc); `n=4`: `23.21` / `27.65` | Larger MTP/EAGLE3 model or GPU/NPU host |
| **Tier A Ternary (`BitNet b1.58 2B4T TQ2_0`)** | — | — | **`59.00` fresh (`148 pp`) / `57.34` code (`152 pp`)** | **`1.413–1.429 GiB` RSS** — **QUALITY AUDIT: `0/10` usable** (`1/10` regex FP, repetition loops on `llama.cpp b13721`) vs `Llama 3B` `8/10` | Test native `microsoft/BitNet` `i2_s` runtime |
| **`Qwen3-8B` Speculation (`EAGLE-3` / `ngram-mod`)** | — | — | `none`: `18.51` / `18.20` (`4.8 GiB`); **`ngram-mod` code: `22.20` (`31.81` peak)** | `EAGLE-3 F16`: `13.40` / `11.19` (`+1.1 GiB`); `ngram-map-k`: `17.36` / `16.19` | Fused `SubTernary` C++ or dGPU host |
| **Phase 3 MoE (`OLMoE-1B-7B` & `Qwen3-30B-A3B-Q2_K`)** | — | — | **`OLMoE`: `89.97 tok/s`** (`-ub 256`, `4.16 GiB`) · **`30B-A3B`: `31.99 tok/s`** (`-ub 256`, `8.21 GiB`, `2.95 s` load) | **Fixed OpenCL hybrid**: `OLMoE` **`39.86 tok/s`** (`f16` KV), `30B-A3B` **`13.71 tok/s`** (`-ngl 8`, `7.68 GiB`) | Re-test OpenCL when upstream speeds up Adreno MoE |

**Vs. Other Tools (Same `Llama 3.2 3B` GGUF)**: Ollama `v0.40.26` fresh `23.31` / code `23.24 tok/s`; raw `llama.cpp` default fresh `30.27` / code `35.48 tok/s` at **`4.40–4.44 GiB` RSS**.

*Back to [Six-Layer Baselines](../LAYER_BASELINES.md) · [Raw Data Catalog](../results/README.md).*
