# N.A.D.I.A. — Phase 3 Report: MoE Streaming & Chipset Offload

**Date:** 2026-12-26  
**Phase 3 Verdict:** **`PASSED` (Core CPU `mmap` MoE Streaming Gate on Windows 11 ARM64 `15.60 GiB` Snapdragon X Plus)** — OpenCL Adreno MoE hybrid offload blocked by upstream `ggml-opencl` assertion  
**Test Suite Across All 7 Repos:** `0` lint errors, **`76/76` tests passing**  
**GitHub Actions Workflows:** **Zero** (all `.github/workflows` removed across all 7 repos)

---

## 1. Plain-English Summary: Running a 30.5-Billion-Parameter Model on a 16 GB Laptop

Until now, the largest model tested comfortably on this `15.60 GiB` laptop was **dense `Qwen3-8B`** (`18.51 tok/s`, `4.82 GiB` RAM). With **Phase 3**, N.A.D.I.A. now streams **Sparse Mixture-of-Experts (MoE)** models via `mmap`, monitors disk-read pressure live via `ClassLruTracker`, and automatically scales micro-batch size (`-ub 256` on SATA SSD / `-ub 128` on HDD).

### Headline Result
| Model Class | Total / Active Params | Disk Size | Peak RSS | Decode Speed | vs. Dense `8B` |
| :--- | :---: | ---: | ---: | ---: | :---: |
| Dense `Qwen3-8B Q4_K_M` *(baseline)* | `8.0B / 8.0B` | `4.68 GiB` | `4.816 GiB` | `18.51 tok/s` | `1.00×` |
| **MoE `OLMoE-1B-7B Q4_K_M`** | **`6.9B / 1.3B`** | `3.92 GiB` | `4.158 GiB` | **`89.97 tok/s`** | **`4.86×` faster** |
| **MoE `Qwen3-30B-A3B Q2_K`** *(Phase 3 Gate)* | **`30.5B / 3.3B`** | `10.49 GiB` | **`8.209 GiB`** | **`31.99 tok/s`** | **`1.73×` faster** |

**What this means for everyday users**: Because `Qwen3-30B-A3B` only activates **3.3B parameters per token**, you get **30.5B-class reasoning capacity** running at **`31.99 tok/s`** (`> 2×` faster than the Phase 3 target of `8–15 tok/s`!) in just **`8.21 GiB` peak RSS** — actually **faster than an 8B dense model**!

---

## 2. Phase 3 Gate Scorecard

| Phase 3 Deliverable / Gate | Status | Evidence |
| :--- | :---: | :--- |
| Live `ClassLRU` telemetry & storage-pressure throttling (`nadia-memory`) | **PASS** | `ClassLruTracker`, `MoeCacheTelemetry`, SATA `-ub 256` / HDD `-ub 128` (`9/9` tests) |
| `moe-hybrid` attention/prefill offload policy (`nadia-router`) | **PASS** | `offload_policy="moe_igpu_attention_cpu_experts"`, `moe_expert_placement="hybrid"` (`5/5` tests) |
| `--cpu-moe`, `--n-cpu-moe`, `-ub` adapter wiring (`nadia-compute`) | **PASS** | `IkLlamaAdapter._common_args()` (`11/11` tests) |
| MoE catalog entries + live `/nadia/moe-telemetry` gateway endpoint | **PASS** | `olmoe-1b-7b-q4`, `qwen3-30b-a3b-q2`; E2E **`PASS` (`75.75 tok/s`, `4.297 GiB`, `3.93 GiB` IO)** |
| **Phase 3 Gate: `Qwen3 30B-A3B` at `>= 8–15 tok/s`** | **PASS** | **`31.99 tok/s`** (`28.88–32.73`, σ=`1.53`, `48.85 pp`, `2.95 s` load, `8.209 GiB` RSS) |
| OpenCL Adreno iGPU MoE hybrid offload (`llama.cpp b13721`) | **UPSTREAM BUG** | Crashed inside `ggml-opencl/repack.cpp` (`lines 190 / 2092`) — kept opt-in, auto defaults to CPU |

---

## 3. Detailed Benchmarks & Honest Findings

Full tables & raw runs: [docs/benchmarks/phase3.md](benchmarks/phase3.md) · [snapdragon_x_plus_phase3.json](benchmarks/results/snapdragon_x_plus_phase3.json) · [Raw Data Catalog](benchmarks/results/README.md).

- **`OLMoE-1B-7B` (`3.92 GiB`)**: `olmoe_cpu_mmap` **`86.31 tok/s`** (`1.98 s` load, `180.5 pp`) → `olmoe_cpu_sata_ub256` **`89.97 tok/s`** (`0.89 s` load, `172.2 pp`).
- **`Qwen3-30B-A3B-Q2_K` (`10.49 GiB`)**: `qwen30b_cpu_mmap` **`30.70 tok/s`** (σ=`3.52`, `5.14 s` load, `8.317 GiB`) → `qwen30b_cpu_sata_ub256` **`31.99 tok/s`** (σ=`1.53`, **`2.95 s` load**, **`8.209 GiB`**).
- **Live disk IO note**: `disk_read_bytes_total` captured the initial **`4.22 GB`** load read on `OLMoE`, and steady-state generation hit `0.0 MB/s` cold disk reads once Windows cached active pages in RAM (`storage_pressure: "ok"`).
- **Upstream OpenCL Adreno failure**: Both `olmoe_opencl_hybrid` (`repack.cpp:2092`) and `qwen30b_opencl_hybrid` (`repack.cpp:190`) hit `GGML_ASSERT` failures in `ggml-opencl`. Keeping `auto` dispatch on CPU for shared-RAM iGPUs protected users cleanly.

---

## 4. Next Phase: Phase 4 (Dynamic Optical Recall & Live Voice I/O)

With Phases 1, 1.5, 2 (KV gate **`7.28×`**, `BitNet` **`59.0 tok/s`**), and 3 (**`Qwen3-30B-A3B` `31.99 tok/s`**) implemented and hardware-validated on Snapdragon X Plus (`76/76` tests passing, zero CI cost, `v0.1.0` tagged), **Phase 4** is ready to start:
- Live conversation image archival + transient zero-residency OCR workers (`<= 200 MB` spike, `0` leaked RAM)
- Live `silero-vad` + on-demand STT + streaming sentence-by-sentence TTS (`< 1 s` first audio, `RTF < 1.0`)
- Followed by **Phase 4.5** (Animated Customizable Shiba Inu Mascot companion UI, `<= 80 MB` RAM).
