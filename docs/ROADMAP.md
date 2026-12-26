# N.A.D.I.A. Roadmap

This document tracks the four phased implementation milestones from the [N.A.D.I.A. Engineering Implementation Specification](IMPLEMENTATION_SPEC.md) plus the follow-up macOS platform milestone.

## Phase 1: Static Runtime Core & Hardware-Aware Deployer (Current)

- [x] Cross-platform Layer 1 Hardware Probe (`Linux` and `Windows`): RAM tier (`4gb`, `8gb`, `16gb`, `16gb+`), channel topology & bandwidth estimation, optional sequential bandwidth micro-benchmark, CPU physical cores & SIMD ISA, storage class (`NVMe`/`SATA SSD`/`HDD`), and Vulkan/SYCL/OpenVINO/NPU discovery.
- [x] Deterministic Memory Governor (`compute_memory_budget`) enforcing 4/8/16 GB OS headroom floors and KV-cache budgets.
- [x] OS tuning audit helper (`nadia tune --check` / Linux `--apply` guidance for `vm.swappiness=10` and `memlock unlimited`).
- [x] Hardware-aware Model Catalog (`models.yaml`) with Tier A ternary, Tier B dense GGUF, and Sparse MoE streaming classes, plus custom GGUF registration with Unsloth `_XL` and sub-4-bit (`Q2_K`/`Q3_K_M`) warnings.
- [x] Native Backend Manager & adapters for `ik_llama.cpp`, `microsoft/BitNet`, `openset-llm`, and `BeeBit`.
- [x] Deployment Planner (`--dry-run`), Hugging Face downloader, OpenAI-compatible FastAPI gateway (`/v1/*` + `/nadia/*`), and falsifiability benchmark harness (`>= 6 tok/s`, RSS cap, zero swap collapse).
- [x] GitHub Actions CI across `ubuntu-latest` and `windows-latest`.

**Validation Gate**: Sustain `>= 6 tok/s` with `BitNet b1.58 2B4T` (0.4 GB) or `Llama 3.2 3B Q4_K_M` on a 4 GB Linux host over a 30-minute thermal window with zero OOM kills or swap stalls.

## Phase 2: Unified Speculation & KV Persistence

- [ ] Integrate `SubTernary` unified memory-arena graph compiler and transactional KV-cache scratchpad isolation (`O(1)` rollback).
- [ ] Wire `openset-llm` MTP-head speculative decoding options.
- [ ] Implement `kvtc-poc` inter-turn KV compression pipeline (RoPE removal -> PCA -> variable quantization -> DEFLATE) and prefix-state resume.
- [ ] Add `quant.cpp` lossless KV-cache adapter option.

**Validation Gate**: Achieve `>= 2.5-4.24x` speculative speedup over baseline `llama.cpp` and `5-20x` disk reduction on saved session KV states.

## Phase 3: Generic MoE Streaming & Chipset Offload

- [ ] Implement live `ClassLRU` hot-expert cache hit-rate telemetry for `ik_llama.cpp` and `Janas`/`Colibri` streaming backends.
- [ ] Integrate `ToRc` / `OpenVINO` / `Vulkan` / `SYCL` automated prefill and attention offloading policies.
- [ ] Add dynamic storage-pressure throttling for SATA SSD fallback scenarios.

**Validation Gate**: Run `Qwen3 30B-A3B` or `Gemma 4 26B A4B` on an 8-16 GB laptop at `>= 8-15 tok/s` with prefill offloaded to iGPU/NPU and high hot-expert hit rate.

## Phase 4: Decentralization & Model Forge

- [ ] Build `Cascadia`-style OpenVINO peer-pooling coordinator over LAN for clusters of 4-8 GB legacy nodes.
- [ ] Build optional `Model Forge` CLI pipeline wrapping `ik_llama.cpp --estimate-imatrix` regex mixes and `BitDistiller` / `EfficientQAT` QAT distillation.

**Validation Gate**: Pool two or more 4-8 GB legacy nodes over LAN for larger models; verify zero collapse on custom QAT-distilled checkpoints.

## Future Platform Milestone: macOS Support

- [ ] Add Apple Silicon (`arm64`) and Intel macOS hardware probing (`sysctl`, `system_profiler`).
- [ ] Add Metal / Apple Accelerate backend flags in `IkLlamaAdapter` and `BitNetAdapter`.
- [ ] Add `macos-latest` runner to `.github/workflows/ci.yml`.
