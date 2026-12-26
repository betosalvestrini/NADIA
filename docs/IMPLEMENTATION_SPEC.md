# N.A.D.I.A. Engineering Implementation Specification

**N.A.D.I.A.** (*Nano Assistant for Decentralized Intelligence and Autonomy*) is a local AI inference runtime designed to turn discarded, legacy, and edge hardware with **4 GB to 16 GB of system RAM** into self-sufficient, privacy-preserving intelligence nodes. This specification translates the theoretical findings of the N.A.D.I.A. Hypothesis into a concrete systems blueprint for engineering agents and developers, defining the hardware envelope, five-layer module architecture, upstream open-source codebase composition with repository URLs, build and OS configuration parameters, quantization policies, and phased validation gates.

---

## 1. System Scope and 4–16 GB Hardware Envelope

Autoregressive LLM generation on commodity CPUs is governed by sequential memory bandwidth rather than raw floating-point FLOPS. As established by PromptQuorum and Teclops AI, token generation throughput follows the physical ceiling:

$$\text{Tokens per Second} \approx \frac{\text{Memory Bandwidth}}{\text{Active Model Size in Bytes}}$$

Because normal silent reading speed averages 200–250 words per minute (roughly 6–8 tokens per second), N.A.D.I.A. targets **6–15+ tokens per second** as its usable floor on 4 GB devices, scaling to **15–44+ tokens per second** on 8–16 GB dual-channel systems. To prevent operating-system swap collapse—where exceeding physical RAM causes disk paging that drops throughput to near zero—the runtime must enforce strict per-tier memory budgets based on available headroom after OS overhead.

| Hardware Tier | Available Model Budget (After OS) | Target Models & Quantization | Primary Runtime & Chipset Strategy | Target Usability Floor |
| :--- | :--- | :--- | :--- | :--- |
| **4 GB Base (Discarded / Legacy)** | ~1.5–2.5 GB | `BitNet b1.58 2B4T` (0.4 GB), `HyMT2Sharp` 1.8B (440 MB), `OxiBonsai` 8B 1-bit (1.15 GB), `Bonsai 2 4B` (2.2 GB), `Bonsai 2 9B` (4.7 GB disk / 2.5 GiB active), or `Llama 3.2 3B` `Q4_K_M` (2.0 GB) | `bitnet.cpp`, `T-MAC`, `OxiBonsai`, or `openset-llm` (4 GB floor); `swappiness=10`; `2048` ctx + `q8_0` KV | 6–40+ tok/s depending on SIMD/RAM; single-user chat, summarization, offline translation |
| **8 GB Mid-Tier (Older Laptops / Mini-PCs)** | ~4.0–5.0 GB | `Phi-4 Mini` 3.8B `Q4_K_M` (2.5 GB), `Qwen 3.5 4B` `Q4` (~3.4 GB), `Gemma 4 E2B` (4.6 GB), or `Gemma 4 E4B` (6.6 GB via `mmap`) | `ik_llama.cpp` or `openset-llm`; **Vulkan/SYCL iGPU** or **NPU** (`ToRc`/`OpenVINO`) prefill; `--kv8`/`--kv5` | 15–44 tok/s on dual-channel RAM; coding assistance, RAG, multi-turn agents |
| **12–16 GB Ceiling (Upcycled Desktops)** | ~8.0–12.0 GB | 7B–8B dense `Q4_K_M` (`Qwen3 8B` 5.2 GB, `DeepSeek-R1 7B` 4.7 GB) or **Sparse MoE** (`Qwen3 30B-A3B`, `Gemma 4 26B A4B`) | `ik_llama.cpp` (`--moe-cache-cpu-share`), `BeeBit`, or `Janas` (NVMe streaming + hot cache + NPU/Vulkan) | 8–20+ tok/s on 25B–30B MoE (3.3B–3.8B active); deep reasoning and local workflows |

---

## 2. Five-Layer Module Architecture

Rather than requiring users to manually combine separate binaries and OS tweaks, N.A.D.I.A. organizes execution into five tightly coupled layers. Each layer addresses a distinct bottleneck—OS paging, chipset underutilization, dequantization overhead, monolithic weight residency, and unbounded KV growth—while passing deterministic memory budgets down the stack.

1.  **Layer 1 — Hardware Probe & Deterministic Memory Governor (OS Floor)**: On startup, the governor detects total physical RAM (classifying the host into the 4 GB, 8 GB, or 16 GB tier), memory channel topology (single- vs. dual-channel), storage class (NVMe SSD vs. SATA/HDD), CPU SIMD extensions (AVX-512 VNNI/VBMI, AVX2, ARM NEON/dotprod/i8mm), and available accelerators (Vulkan iGPU, Intel SYCL/OpenVINO, Snapdragon NPU). It enforces `mmap`-backed weight loading, pre-allocates static scratch buffers (following `ExecuTorch` and `MNN`), and applies OS memory-locking and low-swappiness policies so active weights remain resident in physical RAM.
2.  **Layer 2 — Heterogeneous Chipset Dispatcher (CPU + iGPU + NPU)**: Because iGPUs and NPUs share system RAM with the CPU, offloading to them does not expand memory capacity; instead, it accelerates compute-bound phases. Following `ToRc`, `Janas`, and `llama.cpp` (`Vulkan`/`SYCL`/`OpenVINO`), this dispatcher routes **prompt prefill and attention** to the NPU or iGPU while pinning **MoE routing and low-bit decode** to physical CPU cores. An optional **Cascadia-style OpenVINO peer-pooling module** lets multiple 4–8 GB machines on a LAN collaborate when a single node's RAM is insufficient.
3.  **Layer 3 — Multiplication-Free Compute & Unified Speculative Engine**: For standard GGUF models (Qwen, Gemma, Llama, Phi), this layer dispatches `ik_llama.cpp` row-interleaved repacked kernels and `T-MAC` lookup-table (LUT) mixed-precision GEMM (`int1`–`int4`) to eliminate runtime dequantization. For native ternary checkpoints (`BitNet`, `Bonsai`, `HyMT2Sharp`), it executes multiplication-free addition/subtraction kernels (`bitnet.cpp` / `openset-llm`). Both paths run inside a `SubTernary`-style **Unified Graph Cache** with **Transactional KV-Cache Isolation**, pairing a QAT-distilled ternary draft model or multi-token prediction (MTP) head for batched verification with $O(1)$ write-pointer rollbacks (achieving 3.99–4.24x speedups over autoregressive baselines).
4.  **Layer 4 — Sparse Knowledge & On-Demand Expert Streamer**: To avoid loading all model knowledge into RAM simultaneously, N.A.D.I.A. prioritizes sparse MoE architectures (`Qwen3 30B-A3B`, `Gemma 4 26B A4B`, `Gemma 4 E4B`). Using `ik_llama.cpp`'s `ClassLRU` dynamic expert cache alongside `BeeBit`/`Janas`/`Colibrì` async disk streaming, it keeps **embeddings, attention layers, MoE routers, and hot experts** `memlock`-pinned in RAM while streaming cold experts from SSD on demand. Because slow SATA SSDs or HDDs stall on frequent cache misses compared to NVMe SSDs, the streamer must maintain high hot-expert hit rates. Generic GGUF models run without retraining; an optional offline **Model Forge** track (`BitDistiller` / `EfficientQAT`) supports QAT distillation into 1.58-bit or MoE checkpoints.
5.  **Layer 5 — Compact KV & Decentralized Session Persistence**: In-flight context is bounded by Flash Attention with `q8_0` or `--kv8`/`--kv6`/`--kv5` quantization, Hadamard transforms (`-khad`), or `quant.cpp` lossless compression (6.4x). Between turns or across air-gapped sessions, `kvtc-poc` transform coding (RoPE removal, PCA projection, variable quantization, and DEFLATE) shrinks saved KV states by **5–20x** alongside `openset-llm`-style prefix-state resume.

---

## 3. Upstream Codebase Composition Map

Building N.A.D.I.A. should proceed by composing proven open-source kernels and runtimes rather than reimplementing low-level SIMD assembly from scratch. The table below maps each N.A.D.I.A. subsystem to its primary upstream reference repositories and source URLs.

| N.A.D.I.A. Subsystem | Primary Upstream Repositories | Source URLs | Specific Mechanisms to Reuse |
| :--- | :--- | :--- | :--- |
| **Core Runtime & API Server** | `ik_llama.cpp`, `openset-llm`, `BeeBit`, `Frink`, `MemVanta` | https://github.com/ikawrakow/ik_llama.cpp , https://github.com/opensetlabs/openset-llm , https://github.com/layer8labs8/beebit , https://github.com/antonellof/frink , https://github.com/sauravsingla/MemVanta | GGUF loader, `mmap` streaming, OpenAI-compatible server, static RAM floors (2/4/8 GB) |
| **LUT & Ternary Kernels** | `microsoft/T-MAC`, `microsoft/BitNet`, `openset-llm`, `OxiBonsai`, `HyMT2Sharp` | https://github.com/microsoft/T-MAC , https://github.com/microsoft/BitNet , https://github.com/cool-japan/oxibonsai , https://github.com/sdcb/HyMT2Sharp | `int1`–`int4` LUT GEMM (CPU/NPU), ternary add/sub kernels, AVX-512 VNNI/VBMI, AVX2, NEON |
| **Unified Speculation** | `SubTernary` (arXiv:2610.28671v1), `openset-llm`, `llama-modchip` | https://github.com/synchopate/llama-modchip | Unified memory-arena graph caching, static KV scratchpad isolation, MTP-head speculation |
| **MoE Expert Streaming** | `ik_llama.cpp`, `Janas`, `BeeBit`, `Colibrì`, `BigMoeOnEdge` | https://github.com/prabanta-dev/janas , https://github.com/JustVugg/colibri , https://github.com/Helldez/BigMoeOnEdge | `ClassLRU` hot-expert RAM cache, NVMe/disk expert streaming, unified disk-RAM-VRAM hierarchy |
| **Chipset Offload & Pooling** | `ToRc`, `Janas`, `llama.cpp`, `ExecuTorch` | https://github.com/Rendeverance/ToRc , https://github.com/ggml-org/llama.cpp , https://github.com/pytorch/executorch | Snapdragon/Intel NPU prefill, Vulkan/SYCL iGPU attention, OpenVINO multi-node LAN pooling (`Cascadia`) |
| **KV Compression & Persistence** | `kvtc-poc`, `quant.cpp`, `openset-llm`, `ik_llama.cpp` | https://github.com/bet0x/kvtc-poc , https://github.com/quantumaikr/quant.cpp | 5–20x RoPE+PCA+DEFLATE KV compression, 6.4x lossless KV, Hadamard (`-khad`), prefix-state resume |
| **Edge Serialization & QAT** | `CTranslate2`, `Alibaba MNN`, `BitDistiller`, `EfficientQAT` | https://github.com/OpenNMT/CTranslate2 , https://github.com/alibaba/MNN , https://github.com/DD-DuDa/BitDistiller , https://github.com/OpenGVLab/EfficientQAT | INT8/AWQ-INT4 serialization, ~800 KB core patterns, QAT 2-bit/ternary distillation without PTQ collapse |

---

## 4. Build, OS Tuning, and Runtime Configuration Reference

Mozilla AI's benchmarking demonstrates that build flags and environment configuration impact CPU throughput more than server branding. N.A.D.I.A.'s installer and launcher scripts should automate both Linux OS hardening and native SIMD compilation.

On Linux hosts with 4–16 GB RAM, the `llama.cpp` 2-core + 8 GB DDR2 guide establishes that lowering kernel swap aggressiveness prevents `mmap`-backed weights from paging to disk:

```bash
sudo sysctl vm.swappiness=10
```

Additionally, `/etc/security/limits.conf` should grant `* soft memlock unlimited` and `* hard memlock unlimited` so pinned shared layers and hot experts stay locked in physical RAM.

When compiling the C/C++ runtime core (`ik_llama.cpp` or `llama.cpp`), native host optimization flags must be enabled explicitly rather than shipping generic binaries (note that `ik_llama.cpp` requires `HAVE_FANCY_SIMD` for AVX-512, otherwise Release builds fall back to AVX2):

```bash
cmake -B build -DGGML_NATIVE=ON
cmake --build build --config Release -j$(nproc)
```

For thread pinning and KV-cache budgeting, N.A.D.I.A. should bind threads to physical cores (`-t` in `llama.cpp` or `OMP_PROC_BIND=spread` as used in `SubTernary`), cap context windows to `2048–4096` tokens on 4–8 GB tiers, and enforce quantized KV caches (`OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`, or `openset-llm`'s `--kv8`/`--kv6`/`--kv5`). On thinking models (DeepSeek-R1, Qwen3, Qwen3.5), interactive modes should default to disabling verbose reasoning traces (`"think": false` or `--no-think`) to avoid spending scarce CPU tokens on hidden reasoning.

---

## 5. Storage-Efficient Quantization and Generic-First Model Policy

Conventional post-training quantization below 4 bits (`Q3_K_M`, `Q2_K`) triggers a dequantization trap: the CPU spends more cycles unpacking weights than it saves in memory bandwidth, while output quality drops to ~80%. N.A.D.I.A. avoids this trap by separating generic runtime support from optional model-level distillation across three storage tiers:

1.  **Tier A — Native 1.58-Bit / 1-Bit Ternary QAT Models (4 GB Floor Priority)**: Models trained natively with ternary weights (`BitNet b1.58 2B4T` at 0.4 GB, `HyMT2Sharp` 1.8B at 440 MB, `OxiBonsai` 8B at 1.15 GB, `Bonsai 2 4B` at 2.2 GB) deliver 2.5–4x smaller disk footprints than `Q4_K_M` while accelerating CPU math. Crucially, `SubTernary` proves that naive PTQ on sub-3B models causes representation collapse (0.0% speculative acceptance), so small ternary models and draft speculators must use QAT distillation (`BitDistiller`, `EfficientQAT`).
2.  **Tier B — Importance-Weighted, Trellis, and Regex Mixed-Precision (Generic GGUF)**: Any standard dense or MoE model (Qwen, Gemma, Llama) runs without retraining by using `ik_llama.cpp`'s `--estimate-imatrix` / `--analytical-imatrix`, non-linear `IQ_K`/trellis formats, and regex layer mixes that keep attention projections, embeddings, and **MoE routers** at `Q5_K`/`Q6_0` while compressing bulk FFN/expert layers to `IQ2`/`IQ3`. Unsloth `_XL` builds retaining `f16` tensors must be avoided on tight RAM budgets.
3.  **Tier C — Disk-Light Serialization & Compressed Session State**: For deployment environments using `CTranslate2` or `OpenVINO`, INT8/AWQ-INT4 serialization shrinks disk usage by up to 4x, while `kvtc-poc` compresses saved multi-turn KV caches by 5–20x on disk.

---

## 6. Phased Implementation Backlog and Validation Gates

Implementing N.A.D.I.A. proceeds in four incremental phases, each verified against explicit quantitative thresholds from the research before advancing.

| Phase | Engineering Deliverables | Upstream Components | Validation & Falsifiability Gate |
| :--- | :--- | :--- | :--- |
| **Phase 1: Static Runtime Core** | Single-binary CLI + OpenAI-compatible server with hardware probe (4/8/16 GB), `swappiness=10` / `memlock` helper, and native SIMD dispatch | `ik_llama.cpp` (or `BeeBit`/`Frink`) + `T-MAC` + `bitnet.cpp` | Run `BitNet b1.58 2B4T` (0.4 GB) and `Llama 3.2 3B` `Q4_K_M` on a 4 GB Linux host at **$\ge$ 6 tok/s** sustained over a 30-minute thermal window with zero OOM kills or swap stalls |
| **Phase 2: Unified Speculation & KV Budget** | Unified memory-arena graph compiler, static KV scratchpad isolation, and in-flight/inter-turn KV compression | `SubTernary` patterns + `openset-llm` MTP + `quant.cpp` / `kvtc-poc` | Achieve **$\ge$ 2.5–4.24x** speculative speedup over baseline `llama.cpp` and **5–20x** disk reduction on saved session KV states |
| **Phase 3: Generic MoE Streaming & Chipset Offload** | `ClassLRU` hot-expert RAM pinning, async SSD cold-expert streaming, and Vulkan/SYCL/OpenVINO/NPU prefill offload | `ik_llama.cpp` + `Janas`/`Colibrì` + `ToRc` / `OpenVINO` | Run `Qwen3 30B-A3B` or `Gemma 4 26B A4B` on an 8–16 GB laptop at **$\ge$ 8–15 tok/s** with prefill offloaded to iGPU/NPU and high hot-expert hit rate |
| **Phase 4: Decentralization & Model Forge** | Multi-node OpenVINO LAN pooling for 4–8 GB clusters and optional QAT/MoE conversion pipeline | `Cascadia` + `BitDistiller` / `EfficientQAT` | Pool two or more 4–8 GB legacy nodes over LAN for larger models; verify zero collapse on custom QAT-distilled checkpoints |
