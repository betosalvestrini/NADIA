# N.A.D.I.A.

**Nano Assistant for Decentralized Intelligence and Autonomy**

N.A.D.I.A. is a hardware-aware local AI inference orchestrator and CLI engineered to turn discarded, legacy, and edge hardware with **4 GB to 16 GB of system RAM** into self-sufficient, privacy-preserving intelligence nodes. It translates the [N.A.D.I.A. Hypothesis](docs/NADIA_HYPOTHESIS.md) and [Engineering Implementation Specification](docs/IMPLEMENTATION_SPEC.md) into a single Python orchestrator that profiles host hardware, recommends models tailored to actual RAM/bandwidth/storage limits, composes proven native C++/Rust inference runtimes, and exposes an OpenAI-compatible local API gateway.

## Platform Support

- **Linux**: Supported (primary target for legacy/discarded hardware with `vm.swappiness=10` and `memlock unlimited` governance).
- **Windows**: Supported (hardware probing via CIM/WMI, physical disk detection, Vulkan/Intel accelerator discovery, and memory-pressure auditing).
- **macOS**: **Planned for a later release.** macOS (Apple Silicon / Metal / Accelerate) will be the focus of a follow-up milestone once the Linux and Windows foundations are complete.

## Five-Layer Architecture

1. **Layer 1 — Hardware Probe & Deterministic Memory Governor**: Detects total/available RAM tier (`4gb`, `8gb`, `16gb`, `16gb+`), channel topology & bandwidth, storage class (`NVMe` vs. `SATA SSD` vs. `HDD`), CPU physical cores & SIMD extensions (`AVX-512 VNNI/VBMI`, `AVX2`, `ARM NEON/dotprod/i8mm`), and available accelerators (`Vulkan iGPU`, `Intel SYCL/OpenVINO`, `Snapdragon NPU`). Enforces strict per-tier RAM and KV-cache budgets to avoid swap collapse.
2. **Layer 2 — Heterogeneous Chipset Dispatcher** *(Phase 3 extension)*: Routes compute-bound prefill and attention to iGPU/NPU silicon while pinning low-bit decode and MoE routing to physical CPU cores.
3. **Layer 3 — Multiplication-Free Compute & Unified Speculative Engine**: Composes `ik_llama.cpp` repacked/LUT kernels and `bitnet.cpp` / `openset-llm` ternary kernels; includes clean extension hooks for `SubTernary` unified-graph speculation.
4. **Layer 4 — Sparse Knowledge & On-Demand Expert Streamer**: Prioritizes sparse MoE models (`Qwen3 30B-A3B`, `Gemma 4 26B A4B`) with `ClassLRU` hot-expert RAM pinning and disk streaming flags, flagging slow SATA/HDD configurations before deployment.
5. **Layer 5 — Compact KV & Decentralized Session Persistence**: Enforces Flash Attention with quantized KV caches (`q8_0`, `--kv8`/`--kv6`/`--kv5`) and provides Phase 2 hooks for `kvtc-poc` RoPE+PCA+DEFLATE session compression.

## 4-16 GB Hardware Envelope

| Hardware Tier | Available Model Budget (After OS) | Example Recommended Models | Primary Backend Strategy | Target Usability Floor |
| :--- | :--- | :--- | :--- | :--- |
| **4 GB Base** | ~1.5-2.5 GB | `BitNet b1.58 2B4T` (0.4 GB), `HyMT2Sharp 1.8B` (0.44 GB), `OxiBonsai 8B 1-bit` (1.15 GB), `Bonsai 2 4B`, `Llama 3.2 3B Q4_K_M` | `bitnet.cpp`, `openset-llm`, `ik_llama.cpp`; `swappiness=10`; `2048` ctx + `q8_0` KV | 6-40+ tok/s |
| **8 GB Mid-Tier** | ~4.0-5.0 GB | `Phi-4 Mini 3.8B Q4_K_M`, `Qwen 3.5 4B Q4_K_M`, `Gemma 4 E2B`, `Gemma 4 E4B` (`mmap`) | `ik_llama.cpp` / `openset-llm`; Vulkan/SYCL iGPU or NPU prefill | 15-44 tok/s (dual-channel) |
| **12-16 GB Ceiling** | ~8.0-12.0 GB | `Qwen3 8B Q4_K_M`, `DeepSeek-R1 7B Q4_K_M`, `Qwen3 30B-A3B`, `Gemma 4 26B A4B` | `ik_llama.cpp` (`--moe-cache-cpu-share`), `BeeBit`, or `Janas` (NVMe streaming) | 8-20+ tok/s on 25B-30B MoE |

## Quickstart

```bash
pip install -e ".[dev]"
```

### 1. Probe host hardware and deterministic memory budget

```bash
nadia probe
nadia probe --bench-bw
nadia probe --json
```

### 2. List deployable models tailored to your hardware

```bash
# For this machine
nadia models list

# Filter by task or architecture
nadia models list --task coding
nadia models list --arch sparse_moe

# Simulate legacy or target machines before deploying
nadia models list --simulate-ram 4 --simulate-storage hdd --simulate-channels 1
nadia models list --simulate-ram 16 --simulate-storage nvme --simulate-channels 2

# Inspect full model details and generated runtime plan
nadia models info bitnet-b1.58-2b4t

# Register any custom local or Hugging Face GGUF model
nadia models add my-model --name "My GGUF 3B" --path /models/my-3b-Q4_K_M.gguf \
  --disk-gb 2.1 --active-ram-gb 2.6 --params 3.0
```

### 3. Plan, deploy, chat, or serve (OpenAI-compatible API)

```bash
# Preview exact backend command, env vars, and memory budget without downloading
nadia deploy bitnet-b1.58-2b4t --dry-run
nadia deploy qwen3-30b-a3b --simulate-ram 16 --dry-run

# Interactive terminal chat (defaults to --no-think on reasoning models)
nadia run llama-3.2-3b-q4

# Start OpenAI-compatible gateway (/v1/models, /v1/chat/completions, /nadia/*)
nadia serve llama-3.2-3b-q4 --host 127.0.0.1 --port 8080
```

### 4. Audit OS memory tuning, manage backends, and benchmark

```bash
nadia tune --check
nadia backend list
nadia backend register ik_llama /path/to/llama-server
nadia bench llama-3.2-3b-q4 --url http://127.0.0.1:8080 --duration-min 1
```

## Roadmap

See [docs/ROADMAP.md](docs/ROADMAP.md) for the complete milestone checklist:

- **Phase 1 (Implemented)**: Hardware probe & memory governor (Linux + Windows), hardware-aware model catalog & recommender, native backend manager (`ik_llama.cpp`, `bitnet.cpp`, `openset-llm`, `beebit`), deployment planner, OpenAI-compatible gateway, and falsifiability benchmark harness.
- **Phase 2 (Scaffolded)**: `SubTernary` unified-graph speculative decoding & `kvtc-poc` 5-20x KV session compression.
- **Phase 3 (Scaffolded)**: `ToRc` / `OpenVINO` heterogeneous NPU/iGPU prefill offload and live MoE hot-expert cache telemetry.
- **Phase 4 (Scaffolded)**: `Cascadia` LAN peer-pooling across multiple 4-8 GB nodes and optional `Model Forge` (`--estimate-imatrix`, `BitDistiller`, `EfficientQAT`).
- **macOS Milestone (Planned)**: Apple Silicon / Metal / Accelerate probing and native backend builds.

## Reference Specifications & Upstream Ecosystem

- [docs/IMPLEMENTATION_SPEC.md](docs/IMPLEMENTATION_SPEC.md) — Engineering implementation specification
- [docs/NADIA_HYPOTHESIS.md](docs/NADIA_HYPOTHESIS.md) — Full research synthesis and unified systems theory

N.A.D.I.A. composes and credits proven open-source inference projects:

| Subsystem | Upstream Repositories |
| :--- | :--- |
| Core Runtime & API Server | [ik_llama.cpp](https://github.com/ikawrakow/ik_llama.cpp), [llama.cpp](https://github.com/ggml-org/llama.cpp), [openset-llm](https://github.com/opensetlabs/openset-llm), [BeeBit](https://github.com/layer8labs8/beebit), [Frink](https://github.com/antonellof/frink), [MemVanta](https://github.com/sauravsingla/MemVanta) |
| LUT & Ternary Kernels | [microsoft/T-MAC](https://github.com/microsoft/T-MAC), [microsoft/BitNet](https://github.com/microsoft/BitNet), [OxiBonsai](https://github.com/cool-japan/oxibonsai), [HyMT2Sharp](https://github.com/sdcb/HyMT2Sharp) |
| Unified Speculation | [llama-modchip](https://github.com/synchopate/llama-modchip), SubTernary (`arXiv:2610.28671v1`) |
| MoE Expert Streaming | [Janas](https://github.com/prabanta-dev/janas), [Colibri](https://github.com/JustVugg/colibri), [BigMoeOnEdge](https://github.com/Helldez/BigMoeOnEdge) |
| Chipset Offload & Pooling | [ToRc](https://github.com/Rendeverance/ToRc), [ExecuTorch](https://github.com/pytorch/executorch) |
| KV Compression & Persistence | [kvtc-poc](https://github.com/bet0x/kvtc-poc), [quant.cpp](https://github.com/quantumaikr/quant.cpp) |
| Edge Serialization & QAT | [CTranslate2](https://github.com/OpenNMT/CTranslate2), [Alibaba MNN](https://github.com/alibaba/MNN), [BitDistiller](https://github.com/DD-DuDa/BitDistiller), [EfficientQAT](https://github.com/OpenGVLab/EfficientQAT) |

## License

MIT License — see [LICENSE](LICENSE).
