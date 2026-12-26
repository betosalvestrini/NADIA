### The N.A.D.I.A. Hypothesis: A Unified Theory for Small-Hardware LLM Inference Across 4–16 GB Systems, Chipset Offloading, On-Demand MoE Streaming, and Multimodal Recall

Running large language models (LLMs) on commodity, legacy, or otherwise discarded hardware with  **4 GB to 16 GB of system RAM**  is constrained not by raw floating-point compute, but by a compound systems bottleneck:  **the memory-bandwidth wall** ,  **runtime dequantization overhead** ,  **monolithic weight residency** ,  **unbounded conversation context** , and  **operating-system paging** . Under conventional dense Q4\_K\_M autoregressive inference, a 4 GB machine is pushed to the edge of disk-swap collapse, while even 8 GB to 16 GB systems hit a narrow throughput and context-length ceiling.  
Synthesizing empirical benchmarks, recent systems research, and specialized open-source runtimes supports a concrete engineering hypothesis:  **this ceiling is an artifact of GPU-centric software assumptions rather than an insurmountable hardware limit, and all of these optimizations can be unified into a single local inference tool—N.A.D.I.A. (**  ***Nano Assistant for Decentralized Intelligence and Autonomy***  **)** . By combining  **multiplication-free lookup-table and ternary kernels** ,  **unified-graph speculative decoding** ,  **heterogeneous chipset offloading across CPUs, integrated GPUs (iGPUs), and NPUs** ,  **Mixture-of-Experts (MoE) on-demand expert streaming** ,  **dynamic on-disk optical context recall via lightweight OCR** , and  **low-footprint speech-to-text (STT) and text-to-speech (TTS) voice pipelines** , even 4 GB legacy devices can operate as natural, long-memory local assistants while 8–16 GB systems unlock significantly larger, higher-capability models.

#### 1\. Diagnosing Legacy and Edge Hardware Across the 4–16 GB Envelope

Designing an inference stack that spans from a  **4 GB usable floor**  (older laptops, mini-PCs, and low-end desktops) up to a  **16 GB ceiling**  requires diagnosing three physical and software bottlenecks that dictate both latency and stability.

##### 1.1 The Memory-Bandwidth Wall and Channel Asymmetry

As documented by Teclops AI, PromptQuorum, and InsiderLLM, autoregressive token generation on a CPU is fundamentally memory-bandwidth bound. To emit a single token, the processor must stream every active model weight from system RAM into CPU caches. PromptQuorum and Teclops AI formalize this physical ceiling as:  
\$\$\\text{Tokens per Second} \\approx \\frac{\\text{Memory Bandwidth}}{\\text{Active Model Size in Bytes}}\$\$  
Equivalently, sustaining a target generation rate requires continuous sequential read throughput equal to:  
\$\$\\text{Required Memory Bandwidth} \= \\text{Active Model Size in Bytes} \\times \\text{Tokens per Second}\$\$  
Teclops AI illustrates this constraint with an 8-billion-parameter dense model quantized to 4-bit (\~4.8 GB of weights): achieving 10 tokens per second requires at least 48 GB/s of sustained sequential read bandwidth. Dual-channel DDR4 delivers roughly 35–45 GB/s (peaking at 51.2 GB/s on DDR4-3200), capping an 8B 4-bit model at approximately 7–9 tokens per second, while dual-channel DDR5 delivers roughly 70–90 GB/s (peaking at 89.6 GB/s on DDR5-5600), supporting 14–18 tokens per second. Critically, PromptQuorum notes that single-channel RAM—common on budget or older laptops—halves memory bandwidth and proportionally halves generation speed. Because normal silent reading speed averages 200–250 words per minute (roughly 6–8 tokens per second according to Teclops AI), a 4 GB legacy machine does not need GPU-class throughput to be usable; maintaining 6–15 tokens per second on compact or sparse models already meets or exceeds human reading pace, whereas dropping below \~2–4 tokens per second feels visibly stepped.

##### 1.2 The 4 GB Floor vs. 16 GB Ceiling and OS Paging Collapse

Unlike discrete GPU inference, where layers can be split between dedicated VRAM and system RAM across PCIe, CPU-only and unified-memory systems share one physical RAM pool with the operating system. InsiderLLM warns that if active model weights, KV cache, and runtime buffers exceed free physical RAM, the OS swaps memory pages to disk, collapsing inference speed to near zero. Both InsiderLLM and Atomic Chat note that general-purpose operating systems typically consume \~4 GB of headroom—meaning that on a  **4 GB base machine** , only  **1.5–2.5 GB**  remains available for the model and context unless background services are stripped down.  
On legacy Linux hardware, the llama.cpp 2-core \+ 8 GB DDR2 guide demonstrates that two OS-level adjustments prevent micro-freezes during inference: lowering vm.swappiness from its default of 60 to 10 (so the kernel drops less critical filesystem caches before swapping mmap-backed model pages) and setting memlock to unlimited in /etc/security/limits.conf to pin active weights in physical RAM. Even with OS tuning, a 4 GB machine cannot hold a standard 7B Q4\_K\_M model (\~4.8 GB weights plus \~0.5 GB for a 4K context), whereas a 16 GB machine can comfortably host 7B–8B dense models or up to \~14–16 GB sparse models.

##### 1.3 The Sub-4-Bit Dequantization Trap

Shrinking weights below 4 bits with conventional Q3 or Q2 formats appears to solve both the 4 GB capacity floor and the bandwidth wall, but InsiderLLM's benchmarks on a 7B model over dual-channel DDR5 expose a counterintuitive trap. The table below compares file size, throughput, and fidelity relative to FP16 across standard GGUF quantization levels.  
Quantization Level,7B Model Size,"Approximate Speed (DDR5, 2-ch)",Quality vs. FP16,Bottleneck Behavior  
Q8\_0,\~7.5 GB,\~7 tok/s,\~99%,Purely memory-bandwidth bound  
Q5\_K\_M,\~5.5 GB,\~10 tok/s,\~95%,Bandwidth bound with high fidelity  
Q4\_K\_M,\~4.8 GB,\~13 tok/s,\~92%,Optimal balance of bandwidth and accuracy  
Q4\_K\_S,\~4.5 GB,\~14 tok/s,\~91%,"Slight size reduction, near-peak speed"  
Q3\_K\_M,\~3.8 GB,\~14 tok/s,\~88%,Dequantization compute offsets bandwidth savings  
Q2\_K,\~3.0 GB,\~13 tok/s,\~80%,Compute overhead negates smaller file size; severe quality drop  
As InsiderLLM demonstrates, dropping from Q4\_K\_M to Q3\_K\_M yields zero speed gain, and Q2\_K regresses to \~13 tok/s while degrading quality to \~80%. The CPU spends extra vector cycles unpacking bit-packed weights back into floating-point registers before multiplying, erasing the bandwidth savings. Breaking the 4 GB floor without hitting this trap requires changing the arithmetic and execution model itself.

#### 2\. A Unified Systems Theory for Chipset-Wide Small-Hardware Inference

Synthesizing the architectural innovations in T-MAC, bitnet.cpp, openset-llm, SubTernary, ik\_llama.cpp, ToRc, Janas, ExecuTorch, MNN, CTranslate2, and kvtc-poc yields a four-pillar systems theory for 4–16 GB hardware.  **The central thesis is that small-hardware inference must operate as a multiplication-free, statically budgeted, speculatively batched pipeline that partitions work across every available silicon block on the chipset.**

##### 2.1 Pillar 1: Eliminate Runtime Dequantization via Lookup Tables and Ternary Kernels

Rather than streaming packed weights and dequantizing them into floats on every token, modern CPU kernels compute directly on low-bit representations:

* **Lookup-Table (LUT) Mixed-Precision GEMM** : Microsoft's T-MAC replaces dequantize-then-multiply loops with precomputed lookup tables for int1, int2, int3, and int4 weights paired with int8, fp16, or fp32 activations across CPUs and NPUs. On a Surface Laptop 7 running a 3B BitNet model, T-MAC achieves 20 tokens per second on a single core and 48 tokens per second on four cores—a 4–5x speedup over llama.cpp—and reaches 11 tokens per second on a Raspberry Pi 5\.  
* **Native Ternary Addition Kernels** : Both bitnet.cpp and openset-llm restrict weights to ternary values  \$\\{-1, 0, \+1\\}\$  (1.58 bits), replacing multiplications with integer additions and subtractions. In bitnet.cpp, BitNet b1.58 2B4T runs in  **0.4 GB of RAM**  at \~34 tokens per second on an Intel Core i7-13700H, \~45 tokens per second on an Apple M2, and \~6 tokens per second on a Raspberry Pi 5, while cutting energy consumption by 55.4% to 70.0% compared to llama.cpp. Using custom AVX-512 (VNNI \+ VBMI) and 256-bit AVX2/AVX-VNNI kernels, openset-llm enforces strict memory floors (2 GB for its 2B model at 74–106 tok/s; 4 GB for its 4B model at 56–65 tok/s and 9B model at 41–44 tok/s in 2.5 GiB active RAM; 8 GB for its 27B model at 17–20 tok/s in 7.2 GiB active RAM), outperforming ik\_llama.cpp by 3.1x on 9B and 4.2–4.3x on 27B.

##### 2.2 Pillar 2: Unify Speculative Execution Graphs and Isolate KV Rollbacks

Autoregressive decoding wastes bandwidth by reading all active weights once per generated token. Speculative decoding uses a small draft model or multi-token prediction (MTP) head to propose  \$K\$  candidate tokens that the target model verifies in one batched pass. However, the SubTernary paper (arXiv:2610.28671v1) proves that naive dual-context speculative decoding on CPUs—such as in standard llama.cpp—loses performance to OpenMP thread synchronization, graph reconstruction, and dynamic KV-cache rollback copies (which add 10–15% latency per rollback and drag llama.cpp down to 0.295 tok/s at  \$L \= 8192\$ , slower than its 0.556 tok/s autoregressive baseline).  
SubTernary eliminates these penalties through two systems mechanisms that deliver \+35.0% of its throughput gains (a 3.99x speedup over autoregressive decoding from systems design alone, rising to 4.24x with a distilled ternary draft and AVX2 kernel):

1. **Unified Graph Caching** : Compiling both draft and target graphs into a single shared memory arena with a persistent CPU thread pool eliminates context-swapping and thread synchronization (+1.23x stepwise speedup).  
2. **Transactional KV-Cache Isolation** : Writing speculative tokens into a static contiguous scratchpad at the end of the verified KV cache, masked by causal self-attention, allows rejected tokens to be discarded via  \$O(1)\$  write-pointer resets (+1.09x stepwise speedup), holding rollback latency to 3.74 ms at  \$L \= 8192\$  and sustaining a 2.96x speedup over llama.cpp speculative decoding.

Similarly, openset-llm pairs MTP-head speculation with prefix-state resume on disk (saving up to 8 prompt states at \~0.3 GB each for 27B), reducing re-read tokens from 96,386 to 19,101 across an 11-request agent loop.

##### 2.3 Pillar 3: Deterministically Budget Working Memory and Compress KV Caches

On 4–16 GB hardware, unconstrained KV-cache growth and dynamic scratch allocations trigger out-of-memory errors or swap stalls. Three complementary techniques keep working memory bounded:

* **In-Flight KV Quantization and Hadamard Transforms** : PromptQuorum documents that enabling Flash Attention with q8\_0 KV quantization (OLLAMA\_FLASH\_ATTENTION=1, OLLAMA\_KV\_CACHE\_TYPE=q8\_0) roughly halves KV-cache RAM versus f16 defaults. ik\_llama.cpp supports Q8\_KV, Q4\_0 KV caches, and Hadamard transforms (-khad), while openset-llm uses compact attention caches (--kv8, \--kv6, \--kv5) to extend speculative decoding on 8 GB machines from 4K up to 8K, 12K, and 16K context on 27B (and 32K on 9B).  
* **Lossless and Transform-Coded KV Compression** : quant.cpp achieves 6.4x lossless KV-cache compression in pure C, while kvtc-poc removes RoPE embeddings, applies PCA projection, quantizes at variable precision, and applies DEFLATE to shrink saved KV caches by  **5–20x**  (e.g., compressing an 862-token Llama 3.2 1B cache from 26.94 MiB to 5.78 MiB on CPU, saving 78.5% space) for inter-turn storage and offload.  
* **Static Memory Planning** : PyTorch ExecuTorch pairs TorchAO quantization with memory-planned static scratch buffers on XNNPACK and ggml backends, while Alibaba MNN (MNN-LLM) (\~800 KB core) and MemVanta combine mmap-backed weights with paged or quantized KV caches to prevent startup RAM spikes.

##### 2.4 Pillar 4: Heterogeneous Chipset Offload (CPU \+ iGPU \+ NPU)

Discarded laptops, mini-PCs, smartphones, and edge boards frequently contain  **integrated GPUs (iGPUs)**  and  **Neural Processing Units (NPUs)**  alongside the CPU. Because iGPUs and NPUs share the same system RAM pool as the CPU, offloading to them does not increase total memory capacity—instead,  **it accelerates compute-bound phases (like prompt prefill and attention) while freeing CPU cores for routing and decode** :

* **Workload Partitioning Across Silicon** : ToRc demonstrates heterogeneous chipset execution in a sub-20 MB Rust binary by offloading  **prompt reading to a Snapdragon NPU**  and  **attention to Vulkan (iGPU)**  while running MoE routing and CPU kernels (AVX2/AVX-512-VNNI or ARM NEON/dotprod/i8mm). Similarly, Janas pairs a multithreaded CPU execution path with optional  **Vulkan GPU and Intel NPU offload** , and T-MAC explicitly targets both  **CPUs and NPUs**  with its LUT kernels.  
* **Cross-Vendor iGPU and Accelerator Backends** : Standard llama.cpp supports  **Vulkan**  (for cross-vendor integrated GPUs), Intel  **SYCL**  (targeting Intel GPUs and iGPUs), and an experimental  **OpenVINO**  backend, enabling hybrid CPU+iGPU layer splitting. On Intel hardware specifically, OpenVINO provides deep hardware-level optimization across Intel CPUs, GPUs, and NPUs, while Cascadia builds on OpenVINO to pool multiple everyday Intel machines when a single node's RAM is insufficient. ExecuTorch likewise supports partitioned hardware acceleration across mobile and edge CPUs and accelerators, and OlliteRT leverages Google's LiteRT-LM runtime to run models locally across mobile CPUs and GPUs.

##### 2.5 Synthesis: Legacy Default vs. Chipset-Wide Optimized Stack

The table below contrasts how a conventional CPU setup handles each layer against the unified four-pillar architecture.  
Stack Layer,Conventional CPU Default,Unified 4–16 GB Architecture,Primary Mechanism & Evidence  
Weight Math,Stream Q4 weights \+ dequantize to float,"LUT GEMM (T-MAC) or ternary add/sub (bitnet.cpp, openset-llm)",Eliminates dequantization tax; 3–5x faster CPU throughput  
Token Decoding,Autoregressive (1 full weight read per token),"Unified graph speculation \+ MTP (SubTernary, openset-llm)",Batched verification \+  \$O(1)\$  scratchpad KV rollbacks (3.99–4.24x speedup)  
Chipset Compute,CPU-only (-ngl 0),CPU \+ iGPU (Vulkan/SYCL) \+ NPU (OpenVINO/ToRc/Janas),Offloads prefill and attention to NPU/iGPU without extra VRAM  
Knowledge Residency,Monolithic load of all model weights,Sparse MoE \+ hot-expert RAM cache \+ disk streaming,Loads only active experts/layers; breaks the RAM capacity ceiling  
KV & Scratch RAM,Uncompressed fp16 KV; dynamic allocs,Quantized KV (q8\_0/--kv5) \+ kvtc-poc \+ static buffers,2x–6.4x in-flight reduction; 5–20x inter-turn offload compression

#### 3\. Sparse Knowledge Execution: Integrating MoE and On-Demand Expert Streaming

Loading an entire dense model's knowledge into RAM for every single token wastes both capacity and memory bandwidth. Adopting a  **Mixture-of-Experts (MoE)**  architecture paired with  **on-demand expert streaming**  directly addresses this inefficiency.

##### 3.1 Why Sparse MoE Solves Both Bandwidth and Capacity Bottlenecks

In a dense model, 100% of parameters are read from RAM to generate each token. In a sparse MoE model, a lightweight router activates only a small fraction of specialized feed-forward "experts" per token while keeping shared attention and embedding layers active. PromptQuorum's benchmarks illustrate the impact:  **Qwen3 30B-A3B**  has 30.5 billion total parameters in a 19 GB file, yet activates only  **3.3 billion parameters per token** ; similarly,  **Gemma 4 26B A4B**  holds 25.2 billion total parameters (16–19 GB) with only  **3.8 billion active per token** , while  **Gemma 4 E4B**  (6.6 GB Q4\_K\_M) pairs 8B total parameters with 4.5B effective parameters.  
Because CPU decode speed follows  \$\\text{Memory Bandwidth} \\div \\text{Active Model Size}\$ , activating only 3.3B–3.8B parameters per token gives a 25B–30B MoE model the  **bandwidth profile of a 3B–4B dense model** , while retaining the broader knowledge capacity of a much larger network.

##### 3.2 Hot-Expert Pinning and Disk-to-RAM Streaming Mechanics

To run MoE models on 4–16 GB hardware where the full weight file exceeds available RAM, several CPU-first engines implement a  **tiered storage-to-RAM expert hierarchy**  rather than requiring all experts to stay resident:

* **Dynamic Expert Caching (**  **ik\_llama.cpp**  **)** : ik\_llama.cpp implements a dynamic MoE expert cache (ClassLRU, \--moe-cache-cpu-share) and on-demand tensor reload, keeping frequently routed experts and shared layers in RAM while evicting cold experts.  
* **NVMe/Disk Streaming with Hot-Expert Pinning (**  **Janas**  **,**  **BeeBit**  **,**  **Colibrì**  **,**  **BigMoeOnEdge**  **)** : BeeBit (a \~2.6 MB single-file Rust binary) streams experts from disk when RAM is short, sustaining  **8–9.5 tokens per second**  on Qwen3-30B-A3B (Q4\_K\_M) using 4 vCPUs and no GPU. Janas streams expert weights from an NVMe SSD while caching the hottest experts in RAM (running 48 GB Qwen3-Next-80B at \~26 tok/s on a 32 GB laptop). Colibrì treats disk, RAM, and VRAM as one unified hierarchy to stream MoE experts on demand, and BigMoeOnEdge enables lossless disk offloading on stock llama.cpp (running a 284B MoE model on a 12 GB phone).

For 4–16 GB legacy hardware, the optimal streaming policy pins  **embeddings, attention layers, MoE routers, and the most frequently accessed ("hot") experts**  in physical RAM via memlock, while streaming "cold" experts on demand from SSD via mmap or direct async I/O. Note that storage speed matters: while NVMe SSDs support fast expert streaming, older discarded laptops equipped only with slow SATA SSDs or mechanical HDDs will experience severe stalls on expert cache misses—making high hot-expert hit rates and ultra-compact expert quantization essential.

##### 3.3 Generic Runtime Streaming vs. Model Forking and Retraining (Gemma, Qwen, and Small Models)

A critical architectural decision is whether to achieve MoE sparsity and low-bit efficiency through  **retraining/forking dense models (such as Gemma)**  or through  **a generic runtime approach usable by any small model (such as Qwen)** . The evidence across the sources points to a  **two-layer hybrid strategy** —separating what can be done generically at runtime from what strictly requires model-level training:

* **What Works Generically for Any Model (Zero Retraining)** :  
* **Runtime & Memory Hierarchy** : On-demand tensor streaming (mmap, ik\_llama.cpp dynamic MoE caching, BeeBit/Janas/Colibrì disk-to-RAM hierarchies), unified-graph speculative decoding (SubTernary), KV-cache compression (q8\_0, quant.cpp, kvtc-poc), LUT/SIMD kernels (T-MAC, ik\_llama.cpp), and chipset offloading (Vulkan, SYCL, OpenVINO) are  **model-agnostic** . Any standard GGUF model—whether Qwen, Gemma, Llama, or Phi—benefits immediately without retraining.  
* **Post-Training Importance Quantization** : ik\_llama.cpp's \--estimate-imatrix and IQ\_K/trellis mixes compress any existing model's bulk FFN layers generically while protecting attention and router weights.  
* **Leveraging Existing Sparse Small Models** : Before retraining a dense model from scratch, practitioners can deploy existing sparse architectures that already fit this paradigm—such as  **Gemma 4 E4B**  (4.5B effective / 8B total),  **Gemma 4 26B A4B**  (3.8B active / 25.2B total), and  **Qwen3 30B-A3B**  (3.3B active / 30.5B total)—directly on generic MoE-streaming runtimes.  
* **Where Model Forking / Retraining Is Necessary** :  
* **Dense-to-MoE Conversion and Routing** : A dense transformer (such as a standard dense Gemma 2B/4B or Llama 3.2 3B) lacks a trained gating router and partitioned expert FFNs; converting a dense model's knowledge into modular experts so only a subset loads per token requires  **architectural conversion and retraining** .  
* **Sub-3B Ultra-Low-Bit / Ternary Distillation** : As the SubTernary paper proves, naive post-training quantization (PTQ) on small (\<3B) models or draft speculators causes representation collapse (0.0% speculative acceptance rate). Achieving lossless 1.58-bit ternary weights on small models—like Microsoft's BitNet b1.58 or PrismML's Bonsai (Qwen3 architecture) models used by openset-llm and OxiBonsai—requires  **Quantization-Aware Training (QAT) distillation**  (such as BitDistiller or EfficientQAT).

In practice, building a  **generic GGUF-compatible streaming runtime**  (combining ik\_llama.cpp/BeeBit-style expert caching, T-MAC LUT kernels, SubTernary unified speculation, and Vulkan/OpenVINO chipset offload) ensures  **every user can run standard Qwen, Gemma, and Llama models out of the box** , while providing an optional  **QAT-distilled ternary or MoE-forked model track**  for maximum density on 4 GB discarded hardware.

#### 4\. Storage-Efficient Quantization for Constrained Disk and RAM

Minimizing both disk footprint (for small SSDs or constrained local disks on legacy machines) and resident RAM without triggering the Q2\_K quality cliff requires a  **three-tier quantization strategy** .

##### 4.1 Tier A: Native 1.58-Bit / 1-Bit Ternary QAT Models

Abandoning post-hoc float compression in favor of native ternary weights  \$\\{-1, 0, \+1\\}\$  reduces storage by 2.5–4x compared to Q4\_K\_M while  *increasing*  CPU throughput:

* BitNet b1.58 2B4T occupies  **0.4 GB**  (versus \~1.5 GB for a standard 2B Q4 model) while matching or beating Llama 3.2 1B, Gemma 3 1B, and Qwen 2.5 1.5B on reasoning benchmarks (ARC-Challenge 49.9%, MMLU 53.2%, GSM8K 58.4%).  
* HyMT2Sharp quantizes Tencent's 1.8B model down to 1.25-bit in  **\~440 MB** .  
* OxiBonsai runs PrismML's 8B 1-bit Bonsai (Qwen3 architecture) in a  **1.15 GB GGUF** , while openset-llm runs Bonsai 2 4B in a  **2.2 GB download**  (4 GB RAM floor) and Bonsai 2 9B in a  **4.7 GB download / 2.5 GiB active RAM**  (4 GB RAM floor).

##### 4.2 Tier B: Importance-Weighted, Trellis, and Regex Mixed-Precision (ik\_llama.cpp)

For generic dense or MoE models that lack native ternary checkpoints, ik\_llama.cpp avoids the legacy Q2\_K/Q3\_K\_M trap through three mechanisms:

1. **Weight-Estimated Importance Matrices** : \--estimate-imatrix and \--analytical-imatrix measure activation sensitivity so quantization error is minimized on critical weights.  
2. **Trellis and**  **IQ\_K**  **/**  **IQ\_KS**  **Formats** : Non-linear trellis and IQ\_K formats paired with AVX-512/AVX2/NEON repacked GEMM kernels retain accuracy below 4 bits without dequantization stalls.  
3. **Regex-Based Layer Mixes** : Sensitive layers—attention projections, embeddings, and  **MoE routers** —stay at higher precision (Q5\_K or Q6\_0), while bulk FFN/expert weights compress to IQ2/IQ3 or ternary types. Practitioners should also avoid Unsloth \_XL GGUF builds that retain f16 tensors, as ik\_llama.cpp explicitly warns against them for memory-constrained deployments.

##### 4.3 Tier C: Disk-Light Serialization and Compressed Session State

Beyond model weights, CTranslate2 cuts disk footprint by 4x using INT8, INT16, and AWQ-INT4 serialization across Intel MKL, oneDNN, OpenBLAS, Ruy, and Apple Accelerate, while OpenVINO applies INT4 weight compression in OpenVINO IR format. For multi-turn conversations on small storage, kvtc-poc compresses saved KV caches by  **5–20x**  using RoPE removal, PCA projection, variable quantization, and DEFLATE, allowing rapid session restoration without keeping gigabytes of uncompressed history in RAM or on disk.

#### 5\. Tiered Deployment Matrix and Implementation Roadmap (4 GB to 16 GB)

To translate this theory into practice across discarded and budget hardware, deployments should target the specific RAM tier of the host machine while budgeting for  **on-demand OCR memory recall**  and  **lightweight voice I/O** . The table below maps each RAM tier (4 GB floor to 16 GB ceiling) to its recommended model class, storage format, runtime stack, multimodal sidecars, and expected behavior.  
Hardware Tier,Available Model Budget (After OS),Recommended Models & Quantization,"Runtime, Chipset & Dynamic Sidecars",Expected Usability & Role  
4 GB Base (Discarded / Legacy),\~1.5–2.5 GB,"BitNet b1.58 2B4T (0.4 GB), HyMT2Sharp 1.8B (440 MB), OxiBonsai 8B 1-bit (1.15 GB), Bonsai 2 4B (2.2 GB), Bonsai 2 9B (4.7 GB disk / 2.5 GiB active RAM), or Llama 3.2 3B Q4\_K\_M (2.0 GB)","bitnet.cpp, T-MAC, OxiBonsai, or openset-llm; Linux swappiness=10; 2048 ctx \+ q8\_0 KV;  On-disk OCR  (Indra/Myna \~1M params);  Voice : silero-vad \+ whisper.cpp Tiny (39M) / tstt \+ Chotu-TTS (0.99 MB) / Piper (5–20 MB)",Usable floor : 6–40+ tok/s text \+ real-time voice I/O \+ dynamic cross-session optical recall without RAM bloat  
8 GB Mid-Tier (Older Laptops / Mini-PCs),\~4.0–5.0 GB,"Phi-4 Mini 3.8B Q4\_K\_M (2.5 GB), Qwen 3.5 4B Q4 (\~3.4 GB), Gemma 4 E2B (4.6 GB), or Gemma 4 E4B (6.6 GB with mmap)",ik\_llama.cpp or openset-llm;  Vulkan/SYCL iGPU  or  NPU  (ToRc/OpenVINO) for prefill; \--kv8/--kv5;  On-disk OCR  (Myna/franken\_ocr);  Voice : Faster Whisper / Moonshine \+ Paradee (8.5 MB) / Piper,"Comfortable interactive : 15–44 tok/s on dual-channel RAM; multi-conversation visual recall, voice agents, coding"  
12–16 GB Ceiling (Upcycled Desktops / Workstations),\~8.0–12.0 GB,"7B–8B dense Q4\_K\_M (Qwen3 8B 5.2 GB, DeepSeek-R1 7B 4.7 GB) or  Sparse MoE  (Qwen3 30B-A3B, Gemma 4 26B A4B) via disk streaming","ik\_llama.cpp (--moe-cache-cpu-share), BeeBit, or Janas (NVMe streaming \+ hot cache \+ NPU/Vulkan);  On-disk OCR  (RapidOCR/PaddleOCR);  Voice : speech.cpp / Pocket TTS / VibeVoice (VibeASR.cpp)","High-capability local AI : 8–20+ tok/s on 25B–30B MoE models (3.3B–3.8B active); deep reasoning, voice, and large optical memory"

##### 5.1 Four-Step Implementation Roadmap

Deploying this architecture on legacy or budget hardware follows a sequential four-step workflow that stabilizes the operating system first, unlocks chipset-specific acceleration second, enables sparse streaming third, and attaches dynamic optical and voice sidecars last.

1. **Harden the OS and Verify Memory Channels** : Populate dual-channel RAM wherever possible to double sequential bandwidth. On Linux machines with 4–16 GB RAM, set sudo sysctl vm.swappiness=10 and configure memlock unlimited in /etc/security/limits.conf so mmap-mapped weights and hot MoE experts are not paged out.  
2. **Compile Native SIMD and Chipset Backends** : Build ik\_llama.cpp or llama.cpp with \-DGGML\_NATIVE=ON (and HAVE\_FANCY\_SIMD on AVX-512 hosts), enabling  **Vulkan**  or  **Intel SYCL / OpenVINO**  to offload prompt prefill and attention to the integrated GPU or NPU when supported. On laptops, verify sustained throughput after 30 minutes to detect thermal throttling, and disable verbose reasoning traces ("think": false or \--no-think) on thinking models when interactive latency matters.  
3. **Enable Sparse MoE Streaming and Compact KV Caches** : For MoE models (Qwen3 30B-A3B, Gemma 4 26B A4B), use ik\_llama.cpp dynamic expert caching, BeeBit, or Janas to pin shared layers and hot experts in RAM while streaming cold experts from SSD. Cap context windows (2048–4096) and enable Flash Attention with q8\_0 (or \--kv5/kvtc-poc) to prevent KV-cache overflow.  
4. **Attach Dynamic Optical Recall and On-Demand Voice I/O** : Pair the LLM with QAT-distilled ternary models (BitNet, Bonsai) on 4 GB machines or imatrix-calibrated IQ\_K mixes on 8–16 GB machines, then connect an on-disk OCR skill (Indra OCR, Myna OCR, or franken\_ocr) for cold-context image recall alongside a silero-vad \+ whisper.cpp/Moonshine \+ Piper/Chotu-TTS voice loop.

#### 6\. The N.A.D.I.A. Hypothesis: Synthesizing All Proposals into a Single Tool

Bringing every finding in this report together yields a unified, testable systems hypothesis for creating  **N.A.D.I.A. (**  ***Nano Assistant for Decentralized Intelligence and Autonomy***  **)** : a lightweight, open-source, model-agnostic local AI runtime engineered specifically to turn 4–16 GB discarded, legacy, and edge hardware into self-sufficient, privacy-preserving, voice-capable intelligence nodes with expansive cross-conversation memory.

##### 6.1 Core Hypothesis Statement

**If**  an inference runtime unifies (1) multiplication-free LUT/ternary kernels, (2) unified-graph speculative decoding with  \$O(1)\$  transactional KV isolation, (3) chipset-wide prefill/attention offload across iGPUs and NPUs, (4) sparse MoE hot-expert RAM pinning with on-demand SSD streaming, (5) transform-coded KV persistence paired with  **dynamic, skill-invoked on-disk OCR recall over image-archived conversations** , and (6)  **on-demand CPU-first STT/TTS voice pipelines** ,  **then**  a single generic tool can deliver  **usable, offline, natural voice-and-text interaction (6–15+ tok/s) with large effective cross-session memory on 4 GB legacy hardware**  and  **25B–30B-class sparse MoE reasoning on 8–16 GB machines** , without requiring discrete GPUs, cloud APIs, or permanent RAM residency for auxiliary models.

##### 6.2 Unified Six-Layer Architecture of N.A.D.I.A.

Rather than forcing users to manually stitch together separate tools (sysctl tweaks, custom llama.cpp flags, separate BitNet runtimes, OCR scripts, and audio servers),  **N.A.D.I.A.**  composes the proven mechanisms from the research into six integrated layers:

* **Layer 1 — Hardware Probe & Deterministic Memory Governor (OS Floor)** :  
* At startup, N.A.D.I.A. profiles available physical RAM (4 GB, 8 GB, or 16 GB tier), memory channel topology, storage speed (NVMe vs. SATA/HDD), CPU SIMD capabilities (AVX-512 VNNI/VBMI, AVX2, ARM NEON/dotprod/i8mm), and available accelerators (Vulkan iGPU, Intel SYCL/OpenVINO, Snapdragon NPU).  
* It automatically applies mmap weight backing, enforces a static scratch-buffer budget (mirroring ExecuTorch and MNN), and configures OS-level memlock and low-swappiness policies so active weights never trigger swap collapse.  
* **Layer 2 — Heterogeneous Chipset Dispatcher (CPU \+ iGPU \+ NPU)** :  
* Following the partitioning model of ToRc, Janas, and llama.cpp (Vulkan/SYCL/OpenVINO), N.A.D.I.A. routes compute-bound  **prompt prefill and attention**  to the host's NPU or integrated GPU while keeping  **MoE routing and low-bit token decode**  on pinned physical CPU cores.  
* When a single 4–8 GB node cannot hold a larger workflow alone, an optional  **Cascadia-style peer-pooling module**  over OpenVINO allows multiple discarded machines on a local network to collaborate as a decentralized cluster—fulfilling the "Decentralized" mandate of N.A.D.I.A.  
* **Layer 3 — Multiplication-Free Compute & Unified Speculative Engine** :  
* For standard GGUF models (Qwen, Gemma, Llama, Phi), N.A.D.I.A. executes ik\_llama.cpp row-interleaved repacked kernels and T-MAC LUT mixed-precision GEMM (int1–int4) to eliminate runtime dequantization overhead.  
* For native 1.58-bit/1-bit checkpoints (BitNet, Bonsai, HyMT2Sharp), it switches seamlessly to multiplication-free ternary addition/subtraction kernels (bitnet.cpp / openset-llm).  
* Both paths run inside a SubTernary-style  **Unified Graph Cache**  with  **Transactional KV-Cache Isolation** , pairing either a QAT-distilled ternary draft model or an MTP head for 3–4x speculative speedups with  \$O(1)\$  rollback latency.  
* **Layer 4 — Sparse Knowledge & On-Demand Expert Streamer** :  
* To avoid loading all knowledge into RAM at once, N.A.D.I.A. natively prioritizes  **sparse MoE models**  (such as Qwen3 30B-A3B, Gemma 4 26B A4B, and Gemma 4 E4B) using ik\_llama.cpp's ClassLRU hot-expert cache combined with BeeBit/Janas/Colibrì async disk streaming.  
* Shared layers (embeddings, attention, routers) and the hottest experts remain memlock-pinned in RAM, while cold experts stream on demand from SSD.  
* **Generic-First, Retrain-Optional** : Any standard GGUF dense or MoE model runs out of the box via imatrix-calibrated IQ\_K/trellis mixes; an optional offline  **N.A.D.I.A. Model Forge**  pipeline (built on BitDistiller and EfficientQAT) allows power users to distill custom dense models (such as Gemma or Qwen) into 1.58-bit ternary or MoE-partitioned checkpoints for 4 GB devices.  
* **Layer 5 — Compact KV & Dynamic Optical Context Recall (On-Disk OCR Skill)** :  
* **In-Flight & Cold KV Persistence** : Active context uses Flash Attention with q8\_0/--kv5 quantization and Hadamard transforms (ik\_llama.cpp, openset-llm) or quant.cpp lossless compression (6.4x) to fit 4K–16K tokens inside tight RAM budgets, while kvtc-poc (5–20x compression) and openset-llm prefix-state resume save warm session states to disk.  
* **Image-Archived Context & Skill-Style OCR Recall** : To bypass finite context windows and enable recall across multiple past conversations without keeping large text indexes or vision-language encoders resident in RAM, N.A.D.I.A. introduces an  **Optical Context Offload**  loop inspired by DeepSeek-style visual context archiving. When conversation history overflows the active context window—or when a session closes—older turns and reference snippets are rendered and archived as compact images on disk alongside lightweight metadata tags.  
* **Zero-Residency Dynamic Invocation** : Rather than running a heavy multimodal VLM continuously in RAM, the conversational LLM invokes an  **on-disk OCR skill**  (via tool calling, as supported in ExecuTorch and OpenAI-compatible local servers) only when it needs to recall past facts or cross-conversation details. The runtime spawns or mmap-loads a sub-megabyte/tiny CPU-first OCR engine—such as  **Indra OCR**  (1M parameters on ONNX Runtime, \~44 pages/s on 32 cores),  **Myna OCR**  (\<1M parameters per ONNX network, 2.41 pages/s on a single thread),  **franken\_ocr**  (pure-Rust int8 SIMD kernels, zero Python), or  **RapidOCR**  (ONNX/OpenVINO)—extracts the requested text from the archived context image, injects only the relevant snippet into the active prompt, and  **immediately releases the OCR worker from RAM** .  
* **Layer 6 — Natural Voice Interaction Layer (On-Demand STT, VAD, & TTS)** :  
* To provide a hands-free, natural interface on discarded hardware without exhausting the 4–16 GB RAM budget, N.A.D.I.A. pairs a tiny always-listening Voice Activity Detector ( **silero-vad** ) with  **on-demand Speech-to-Text (STT) and Text-to-Speech (TTS)**  engines:  
* **Speech-to-Text (STT)** : silero-vad prevents hallucinations on silence; upon speech detection, N.A.D.I.A. runs  **whisper.cpp**  (Whisper Tiny 39M / Base 74M with AVX/NEON quantization),  **Faster Whisper**  (up to 4x faster on CPU via CTranslate2),  **Moonshine**  (27M–245M, 5x faster than Whisper via ONNX), or  **tstt**  (\~300 KB C99 binary using mmap int8 weights at 138 MiB peak RAM). On 4 GB hosts where the LLM and STT cannot comfortably stay resident simultaneously, the STT worker can be mmap-paged or unloaded between turns.  
* **Text-to-Speech (TTS)** : As the LLM streams tokens, N.A.D.I.A. synthesizes audio sentence-by-sentence using ultra-lightweight CPU TTS models—such as  **Chotu-TTS**  (0.99 MB ONNX file, \~5 ms first audio, \~100x real time on 1 CPU core),  **Paradee**  (8M params in an 8.5 MB int8 ONNX file, \~62x real time on 1 CPU thread),  **Piper TTS**  (5–20 MB voice models), or  **Pocket TTS**  (100M params, \~6x real time on 2 CPU cores)—or unifies the entire audio pipeline inside  **speech.cpp**  (ggml C++ runtime) and  **Pipecat**  orchestration.

##### 6.3 Phased Build Hypothesis: How to Create N.A.D.I.A.

Creating N.A.D.I.A. does not require writing every kernel from scratch; it can be built iteratively by composing existing open-source building blocks across five engineering phases:  
Build Phase,Primary Objective,Core Codebases to Compose,Target Milestone & Validation  
Phase 1: Static Runtime Core,"Create a single-binary, zero-bloat CLI \+ OpenAI-compatible local server (openset-llm / BeeBit pattern) with auto hardware-tier detection (4 / 8 / 16 GB).",ik\_llama.cpp (or Rust BeeBit/Frink core) \+ T-MAC LUT kernels \+ bitnet.cpp ternary kernels,Run BitNet b1.58 2B4T (0.4 GB) and Llama 3.2 3B Q4\_K\_M on a 4 GB Linux host with zero swap collapse at  \$\\ge\$  6–15 tok/s.  
Phase 2: Unified Speculation & KV Budget,Eliminate speculative rollback stalls and cap context RAM growth.,SubTernary unified arena \+ scratchpad KV isolation \+ quant.cpp / kvtc-poc,Achieve  \$\\ge\$  2.5–3.9x speculative speedup over baseline llama.cpp and 5–20x smaller saved session states on disk.  
Phase 3: Generic MoE Streaming & Chipset Offload,Break the RAM capacity wall for unmodified GGUF models and tap iGPU/NPU silicon.,ik\_llama.cpp ClassLRU \+ Janas/Colibrì SSD streaming \+ ToRc / Vulkan / OpenVINO,Run Qwen3 30B-A3B or Gemma 4 26B A4B on an 8–16 GB laptop at  \$\\ge\$  8–15 tok/s with prefill offloaded to iGPU/NPU.  
Phase 4: Dynamic Optical Recall & Voice I/O,Add infinite cross-session visual context recall (zero idle RAM) and natural STT/TTS voice interaction.,Indra OCR / Myna OCR / franken\_ocr (skill-invoked) \+ silero-vad \+ whisper.cpp / Moonshine / tstt \+ Chotu-TTS / Paradee / Piper / speech.cpp,Recall facts from archived conversation images on demand with  \$\\le\$  200 MB transient OCR RAM spike; achieve \<1 s voice-to-first-audio turnaround on CPU.  
Phase 5: Decentralization & Model Forge,Enable multi-node pooling on legacy hardware and optional QAT/MoE model distillation.,Cascadia (OpenVINO multi-node pooling) \+ BitDistiller / EfficientQAT,Pool two or more 4–8 GB discarded machines over LAN for larger workloads; optionally distill custom 1.58-bit/MoE models.

##### 6.4 Falsifiability and Success Criteria

As a technical hypothesis, N.A.D.I.A.'s viability should be evaluated against six measurable thresholds on real 4–16 GB hardware:

1. **4 GB Usability Threshold** : Sustained text generation  \$\\ge\$  6 tokens/sec (human silent reading pace) with zero OS out-of-memory kills or swap-induced stalls over a 30-minute thermal window.  
2. **Storage Efficiency** : Complete runtime \+ capable baseline model \+ voice/OCR sidecars \+ compressed session state fitting comfortably within a  **\$\\le**\$  **2–5 GB disk footprint**  on Tier A/B models.  
3. **Hot-Expert Cache Hit Rate** : On 8–16 GB MoE streaming runs, maintaining high enough hot-expert RAM residency that SSD cache misses do not drag generation below interactive speeds.  
4. **Speculative Net Gain** : Positive net speedup from unified-graph speculation across realistic multi-turn prompts—confirming that unified memory arenas avoid the dual-context regression observed in unoptimized CPU engines.  
5. **Zero-Residency Optical Recall Overhead** : Invoking the on-disk OCR skill over archived conversation images must reclaim 100% of OCR worker RAM after returning the extracted text, without evicting pinned LLM weights or hot MoE experts.  
6. **Real-Time Voice Loop** : Combined silero-vad \+ STT (whisper.cpp/Moonshine/tstt) \+ TTS (Chotu-TTS/Paradee/Piper) must operate faster than real time on CPU without pushing total resident RAM past the host's 4 GB, 8 GB, or 16 GB ceiling.

#### 7\. Reference Repository Directory

The table below catalogs the open-source repositories and codebases referenced in this hypothesis, grouped by their primary role in building  **N.A.D.I.A.**  across a 4–16 GB CPU, chipset-offloaded, MoE-streaming, optical-recall, and voice-enabled inference stack.

##### 7.1 Core Inference Engines, Chipset Backends, & MoE Streamers

Project / Repository,GitHub URL,Language / Stack,Primary Role & Useful Code Components  
llama.cpp,https\://github.com/ggml-org/llama.cpp,C / C++,"Baseline GGUF loader, mmap weight streaming, Flash Attention, and cross-vendor  Vulkan / SYCL / OpenVINO  iGPU backends."  
ik\_llama.cpp,https\://github.com/ikawrakow/ik\_llama.cpp,C / C++,"High-speed llama.cpp fork with IQ\_K/trellis/ternary quants, AVX-512/AVX2/NEON repacking, \--estimate-imatrix, FlashMLA, Q4\_0/Q8\_KV caches, and  dynamic MoE expert caching (  ClassLRU  ) ."  
Microsoft T-MAC,https\://github.com/microsoft/T-MAC,C++ / Python / TVM,Lookup-table (LUT) GEMM kernels  (int1/2/3/4  \$\\times\$  int8/fp16/fp32) eliminating dequantization overhead on  CPUs and NPUs .  
Microsoft BitNet (  bitnet.cpp  ),https\://github.com/microsoft/BitNet,C++ / Python,Official 1.58-bit ternary inference stack (BitNet b1.58) using multiplication-free addition/subtraction kernels for ultra-low RAM and energy usage.  
openset-llm,https\://github.com/opensetlabs/openset-llm,C++ / Python,"CPU-only engine enforcing 2/4/8 GB RAM floors with custom AVX-512/AVX2 ternary kernels, MTP speculative decoding, compact KV caches (--kv8/--kv6/--kv5), and prefix-state resume."  
ToRc,https\://github.com/Rendeverance/ToRc,Rust,"From-scratch MoE CPU engine (AVX2/AVX-512-VNNI, ARM NEON/dotprod/i8mm) with  Snapdragon NPU prompt reading and Vulkan iGPU attention offload ."  
Janas,https\://github.com/prabanta-dev/janas,C,"Dependency-free MoE engine that  streams expert weights from NVMe SSD  while caching hot experts in RAM, with optional  Vulkan GPU and Intel NPU offload ."  
BeeBit,https\://github.com/layer8labs8/beebit,Rust,"Single-file (\~2.6 MB) GGUF engine with AVX2/AVX-512/NEON kernels, BitNet 1.58-bit support, and  disk-based MoE expert streaming  when RAM is constrained."  
Colibrì,https\://github.com/JustVugg/colibri,C,"Pure C, zero-dependency engine treating  disk, RAM, and VRAM as one hierarchy  to stream MoE experts on demand."  
BigMoeOnEdge,https\://github.com/Helldez/BigMoeOnEdge,C++ (llama.cpp),Lossless disk-offloading approach for running MoE models larger than physical RAM on stock llama.cpp.  
llama-modchip,https\://github.com/synchopate/llama-modchip,C++ (llama.cpp),Zero-GPU llama.cpp derivative with AVX-512/AVX2/NEON kernels and RouteCrack 2.0 speculative decoding for large MoE models in CPU RAM.  
kvtc-poc,https\://github.com/bet0x/kvtc-poc,Python,KV-cache transform coding  pipeline (RoPE removal  \$\\rightarrow\$  PCA projection  \$\\rightarrow\$  variable quantization  \$\\rightarrow\$  DEFLATE) yielding  5–20x KV compression  for offload/storage.  
quant.cpp,https\://github.com/quantumaikr/quant.cpp,C,"Pure C, zero-dependency LLM engine featuring  6.4x lossless KV-cache compression  for long-context execution on tight RAM."  
PyTorch ExecuTorch,https\://github.com/pytorch/executorch,C++ / Python,"On-device runtime with XNNPACK and ggml CPU backends, TorchAO quantization,  partitioned hardware acceleration , tool calling, and  static scratch-buffer memory planning ."  
Alibaba MNN (  MNN-LLM  ),https\://github.com/alibaba/MNN,C++ / Assembly,"Lightweight (\~800 KB core) edge runtime with hand-tuned ARM/x64 assembly, CPU Flash Attention, KV-cache quantization, and mmap/disk-cache support."  
OpenNMT CTranslate2,https\://github.com/OpenNMT/CTranslate2,C++ / Python,"Production Transformer runtime with MKL/oneDNN/OpenBLAS/Accelerate backends, layer fusion, INT8/INT16/AWQ-INT4 serialization, Whisper/TTS/VAD support, and caching allocators."  
OxiBonsai,https\://github.com/cool-japan/oxibonsai,Rust,Zero-FFI pure-Rust engine for PrismML's 1-bit and ternary Bonsai (Qwen3) models with runtime-dispatched AVX2/AVX-512/NEON kernels.  
Frink,https\://github.com/antonellof/frink,Rust,"Pure-Rust GGUF engine (dense and MoE) with quantized kernels, continuous batching, and  paged KV cache  without llama.cpp bindings."  
MemVanta,https\://github.com/sauravsingla/MemVanta,C++20,"Low-memory GGUF runtime featuring mmap-backed weights, paged KV cache, and Q4/Q8 CPU kernels."  
HyMT2Sharp,https\://github.com/sdcb/HyMT2Sharp,C\#,Pure C\# engine with hand-written AVX2/AVX-512/NEON kernels supporting  1.25-bit GGUF quantization  (\~440 MB for 1.8B).  
BitDistiller,https\://github.com/DD-DuDa/BitDistiller,Python / PyTorch,QAT distillation framework (supported by T-MAC) for training accurate 2-bit/ultra-low-bit small models without PTQ collapse.  
EfficientQAT,https\://github.com/OpenGVLab/EfficientQAT,Python / PyTorch,Efficient quantization-aware training framework (supported by T-MAC) for producing compact 2-bit checkpoints.  
Awesome AI Projects for CPU,https\://github.com/wprudencio/awesome-ai-cpu,Curated List,"Actively maintained index of CPU-only inference engines, small models, quantization formats, OCR, voice tools, and tuning guides."

##### 7.2 Dynamic Optical Recall (OCR) & Voice Interaction (STT / VAD / TTS) Repositories

Project / Repository,GitHub URL,Language / Stack,Primary Role & Useful Code Components  
Indra OCR,https\://github.com/datalab-to/indra,ONNX Runtime,"1M-parameter document OCR  model (no PyTorch/GPU); reads 80+ languages, handwriting, and rotated scans at \~44 pages/s on 32 CPU cores."  
Myna OCR,https\://github.com/BevinV/myna-ocr,ONNX Runtime,"CPU-first document OCR pipeline built from  \<1M-parameter ONNX networks  covering layout, tables, math-to-LaTeX, and 26 scripts (2.41 pages/s single-threaded)."  
franken\_ocr,https\://github.com/Dicklesworthstone/franken\_ocr,Rust,"Pure-Rust, CPU-only OCR engine  for Baidu Unlimited-OCR with custom int8 SIMD kernels, zero Python, and zero GPU dependency."  
RapidOCR,https\://github.com/RapidAI/RapidOCR,Python / C++ (ONNX / OpenVINO),"Fast, lightweight OCR toolkit built on  ONNX Runtime and OpenVINO  for CPU-first text detection and recognition."  
PaddleOCR,https\://github.com/PaddlePaddle/PaddleOCR,Python / C++,"Production-grade lightweight OCR toolkit supporting 100+ languages, layout, and table recognition on CPU."  
whisper.cpp,https\://github.com/ggml-org/whisper.cpp,C / C++ (ggml),"Fastest CPU Whisper STT implementation with ARM NEON, AVX, and quantization support (Whisper Tiny 39M / Base 74M)."  
Faster Whisper,https\://github.com/SYSTRAN/faster-whisper,Python / C++ (CTranslate2),Up to 4x faster than original Whisper on CPU using CTranslate2 INT8/INT16 acceleration.  
Moonshine,https\://github.com/moonshine-ai/moonshine,ONNX / Python / C,Ultra-low-latency STT (27M–245M params) beating Whisper accuracy at  5x the speed  on CPU via ONNX.  
tstt,https\://github.com/spelabs-ai/tstt,C99,\~300 KB dependency-free STT engine running mmap int8 weights (NEON/AVX2/AVX-VNNI) at  138 MiB peak RAM .  
silero-vad,https\://github.com/snakers4/silero-vad,ONNX / PyTorch,"Tiny, fast CPU Voice Activity Detection gatekeeper preventing Whisper-style pipelines from hallucinating on silence."  
Chotu-TTS,https\://github.com/zhu-j-faceonlive/Chotu-TTS,ONNX / WASM / Python,0.99 MB single-file ONNX  streaming English TTS running \~100x faster than real time on 1 CPU core (\~5 ms first audio).  
Paradee,https\://github.com/sahilmahendrakar/paradee,ONNX / WASM,8M-parameter multilingual TTS distilled from Kokoro-82M into an  8.5 MB  int8  ONNX file  (\~62x real time on 1 CPU thread).  
Piper TTS (  piper1-gpl  ),https\://github.com/OHF-Voice/piper1-gpl,C++ / ONNX,Maintained Open Home Foundation fork of Piper for fast local CPU TTS with  5–20 MB voice models .  
Pocket TTS,https\://github.com/kyutai-labs/pocket-tts,Python / CPU,100M-parameter CPU-first TTS running \~6x faster than real time on 2 CPU cores with \~200 ms streaming latency and voice cloning.  
speech.cpp,https\://github.com/nyosegawa/speech.cpp,C++ (ggml),"Unified ggml speech runtime combining TTS, ASR, Silero VAD, and denoising from GGUF files on CPU or Vulkan with no Python."  
Pipecat,https\://github.com/pipecat-ai/pipecat,Python,"Open-source voice agent orchestration framework pairing whisper.cpp, Piper, and local LLMs for an all-CPU voice assistant."  
VibeVoice,https\://github.com/microsoft/VibeVoice,C++ (BitNet) / Python,Microsoft's unified ASR \+ TTS framework featuring VibeASR.cpp (7B ASR compressed to 1.58 GB running real-time on 3+ CPU threads).
