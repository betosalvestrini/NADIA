# N.A.D.I.A. Benchmarks & Multi-Tool Comparison

All throughput, latency, memory, and recall numbers below are **real measured runs** on the same host hardware — never formula estimates (`Est tok/s*`).

## 1. Test Environment

| Property | Value |
| :--- | :--- |
| **OS / Arch** | Windows 11 ARM64 (`win_arm64`) |
| **SoC / CPU** | Qualcomm Snapdragon X Plus (`X1P42100`, 8 physical / 8 logical cores, `ARM NEON+dotprod`) |
| **Accelerators** | `Qualcomm(R) Adreno(TM) X1-45 GPU` + `Qualcomm(R) Hexagon(TM) NPU` (`ACPI\QCOM0D0A`) |
| **System RAM** | `15.60 GB` total (`7.59 GB` free at start of 3.2B suite; `3.94 GB` free during earlier 1B/1.5B suite) |
| **Python** | `3.13.13` ARM64 (`.venv`) |
| **Runtimes Tested** | `ggml-org/llama.cpp b13721` (CPU ARM64 & OpenCL Adreno ARM64), `onnxruntime-qnn 2.9.0`, `onnxruntime-genai 0.20.0`, **Portable Ollama `v0.40.26` (`ollama-windows-arm64`)** |
| **Notes** | LM Studio was present only as an uninitialized desktop binary with no CLI/models; no throughput numbers are claimed for it. |

---

## 2. `Llama 3.2 3B Instruct Q4_K_M` (3.2B) — Multi-Mode Execution Matrix

### A. `llama-bench` (`pp128` / `tg32`, `-r 1`) — CPU vs. Mixed vs. GPU-Only & Thread Sweep

| Mode / Profile | Backend & Flags | Elapsed | Prompt (`pp128`) | Decode (`tg32`) |
| :--- | :--- | ---: | ---: | ---: |
| **CPU Untuned** | `llama.cpp` CPU `-t 8 -fa 0 -ctk f16 -ctv f16` | 5.25 s | **161.30 tok/s** | **41.61 tok/s** |
| **CPU NADIA (`-t 4`)** | `llama.cpp` CPU `-t 4 -fa 1 -ctk q8_0 -ctv q8_0` | 5.83 s | 118.38 tok/s | 35.19 tok/s |
| **CPU NADIA (`-t 6` — new default)** | `llama.cpp` CPU `-t 6 -fa 1 -ctk q8_0 -ctv q8_0` | **4.91 s** | **159.88 tok/s** | **38.52 tok/s** |
| **CPU NADIA (`-t 8`)** | `llama.cpp` CPU `-t 8 -fa 1 -ctk q8_0 -ctv q8_0` | 4.89 s | 155.72 tok/s | 33.71 tok/s |
| **Mixed (`-ngl 10`)** | OpenCL Adreno X1-45 + CPU `-t 4 -fa 1 q8_0` | 9.67 s | 124.98 tok/s | 12.57 tok/s |
| **Mixed (`-ngl 14`)** | OpenCL Adreno X1-45 + CPU `-t 4 -fa 1 q8_0` | 9.98 s | 126.75 tok/s | 11.65 tok/s |
| **Mixed (`-ngl 18`)** | OpenCL Adreno X1-45 + CPU `-t 4 -fa 1 q8_0` | 11.41 s | 128.53 tok/s | 9.28 tok/s |
| **GPU-only (`-ngl 99`)** | OpenCL Adreno X1-45 `-t 4 -fa 1 q8_0` | 14.94 s | 135.63 tok/s | 6.58 tok/s |

**Optimization finding**: Switching `IkLlamaAdapter` default CPU threads from `<= 4` to `<= 6` boosted `Llama 3.2 3B` `pp128` by **+35%** (`118.38` → `159.88 tok/s`) and `tg32` by **+9.5%** (`35.19` → `38.52 tok/s`) while staying faster than `-t 8 q8_0` on decode.

*Driver caveat*: `ggml-org/llama.cpp b13721` **Vulkan** (`bin-win-vulkan-arm64`) hung during Adreno X1-45 shader initialization on this Windows driver and remains opt-in; **OpenCL Adreno** ran all tests cleanly.

---

## 3. Full 4K Context Recall (`3,992` Prompt Tokens, 3 Unique Needles) — NADIA vs. Raw `llama.cpp` vs. Ollama vs. Hexagon NPU

All `Llama 3.2 3B` tests used the **exact same `Llama-3.2-3B-Instruct-Q4_K_M.gguf` file** and deterministic 3-needle technical document haystack (`ZEBRA-7491-DELTA`, port `49283`, `142.7 ms`).

| Runtime / Mode | Model | Load | Prompt (`pp`) | Decode (`tg`) | Peak RSS | Recall |
| :--- | :--- | ---: | ---: | ---: | ---: | :---: |
| Raw `llama-server` default (`f16`, 4 slots, `-t 8`) | `llama-3.2-3b-q4` | 2.36 s | 126.09 tok/s | **15.38 tok/s** | 4.342 GB | **3/3** |
| **NADIA CPU (`-t 6`, `q8_0`, `-fa on`, `-np 1 --no-repack`)** | `llama-3.2-3b-q4` | **1.59 s** | **74.36 tok/s** | **12.51 tok/s** | **2.266 GB** (**-48%**) | **3/3** |
| NADIA CPU (`-t 6`, `q8_0`, `-fa on`, `-np 1`, repack) | `llama-3.2-3b-q4` | 3.88 s | 120.53 tok/s | 12.50 tok/s | 4.137 GB | **3/3** |
| NADIA CPU (`-t 4`, `q8_0`, `-fa on`, `-np 1 --no-repack`) | `llama-3.2-3b-q4` | 1.78 s | 59.26 tok/s | 9.71 tok/s | **2.266 GB** | **3/3** |
| NADIA Mixed CPU+GPU (`-ngl 14`, `q8_0`, `-np 1`) | `llama-3.2-3b-q4` | 5.31 s | **135.86 tok/s** | 1.69 tok/s | 2.929 GB | **3/3** |
| NADIA GPU-only OpenCL (`-ngl 99`, `q8_0`, `-np 1`) | `llama-3.2-3b-q4` | 7.71 s | 79.48 tok/s | 0.94 tok/s | 2.879 GB | **3/3** |
| **Ollama `v0.40.26` (identical GGUF, `num_ctx: 4096`)** | `llama32-3b-local` | 1.60 s | 31.27 tok/s | 8.02 tok/s | 2.495 GB | **3/3** |
| **Hexagon NPU full-context** (`3,974` tok, 4096 ctx cap) | `qwen2.5-1.5b-qnn` | 0.00 s *(cached)* | 437.64 tok/s | 30.32 tok/s | 2.127 GB | 2/3 *(truncated at 4012)* |
| **Hexagon NPU + Layer 5 Optical Recall** (`111` tok!) | `qwen2.5-1.5b-qnn` | 0.00 s *(cached)* | **871.41 tok/s** | **62.12 tok/s** | **1.925 GB** | **3/3** |

### Standout Wins
1. **NADIA CPU (`-t 6 q8_0 -fa on -np 1 --no-repack`) vs. Raw `llama-server`**: Saves **`2.08 GB` RAM (`-48%`)** and loads **`1.48×` faster** (`1.59s` vs `2.36s`) with the exact same **`3/3`** recall.
2. **NADIA CPU (`-t 6 q8_0 -fa on -np 1 --no-repack`) vs. Ollama `v0.40.26` (identical GGUF)**:
   - **`-229 MB` lower RAM** (`2.266 GB` vs `2.495 GB`)
   - **`2.38×` faster 4K recall prefill** (`74.36` vs `31.27 tok/s`)
   - **`1.56×` faster 4K recall decode** (`12.51` vs `8.02 tok/s`)
   - *(On short repeated prompts, Ollama's prefix cache hit `1,297.45 pp / 24.78 tg` with `1.6s` cold load.)*
3. **NADIA Layer 5 Optical Context Recall (`OpticalMemoryIndex`)**: Cut NPU prompt tokens from `3,974` → **`111` (`-97.2%`)** in **`10.12 ms`**, flipped recall from **`2/3` → `3/3`**, and **doubled decode speed** (`62.12` vs `30.32 tok/s`) at `1.925 GB` RSS.
4. **Mixed CPU+OpenCL Adreno (`-ngl 14`)**: Achieved the **fastest 4K prefill of all GGUF modes (`135.86 tok/s`)**, though decode stayed bandwidth-bound on shared-RAM Adreno X1-45 (`1.69 tok/s`).

---

## 4. Qualcomm Hexagon NPU (`QNN HTP`) — Persistent Cache & 3B Compatibility

| Model | Cold Load | Warm Load (Cached) | Prompt / Decode | RSS | Status |
| :--- | ---: | ---: | ---: | ---: | :--- |
| `qwen2.5-1.5b-qnn` | 2.80 s | **0.00 s (`cached=True`)** | 418.67 / **63.29–66.62 tok/s** | 1.915 GB | **Working cleanly** |
| `llama-3.2-3b-qnn` (`llmware`) | — | — | — | — | **Incompatible binary** (`past_key_0_in` dim mismatch: got `1`, expected `8` on `onnxruntime-genai 0.20.0`) |

*Real bug caught & fixed during testing*: `qnn.py` previously capped `max_length` at `prompt_len + max_tokens`, failing on QNN sliding-window models (`window_size: 128`). Fixed by reading `sliding_window.window_size` from `genai_config.json`.

---

## 5. Earlier 1B / 1.5B Measurements (Low-Headroom Session, `3.94 GB` Free RAM)

| Model | Backend / Silicon | Flags | Prompt (`pp64`) | Decode (`tg32`) |
| :--- | :--- | :--- | ---: | ---: |
| `llama-3.2-1b-q4` | Raw untuned `llama.cpp` CPU | `-t 8 -fa 0 f16` | **445.53 tok/s** | **92.38 tok/s** |
| `llama-3.2-1b-q4` | NADIA CPU | `-t 4 -fa 1 q8_0` | 320.18 tok/s | 72.33 tok/s |
| `llama-3.2-1b-q4` | OpenCL Adreno X1-45 | `-ngl 99 -t 4 q8_0` | 342.29 tok/s | 31.02 tok/s |
| `qwen2.5-1.5b-q4` | Raw untuned `llama.cpp` CPU | `-t 8 -fa 0 f16` | 237.73 tok/s | 46.00 tok/s |
| `qwen2.5-1.5b-q4` | NADIA CPU | `-t 4 -fa 1 q8_0` | **264.28 tok/s** | **65.87 tok/s** (**+43%**) |
| `qwen2.5-1.5b-q4` | OpenCL Adreno X1-45 | `-ngl 99 -t 4 q8_0` | 230.45 tok/s | 12.64 tok/s |
| `qwen2.5-1.5b-qnn` | `nadia serve --web-search` | Hexagon NPU QNN | **953.09 tok/s** | **56.26 tok/s** (`4` citations, `6.31s` E2E) |

---

## 6. Anti-Over-Engineering Refactor & Optimization Summary

- **Removed 8 dead duplicate files (~1,433 lines)** from `NADIA/src/nadia/{hardware,backends}/` (now clean re-exports of standalone `nadia-profiler` and `nadia-compute`).
- **Decoupled `nadia-compute` at runtime** from `nadia-router` and `nadia-memory` using structural `DispatchLike` / `ResidencyLike` protocols (verified importable with both packages blocked in `sys.modules`).
- **Added persistent in-process QNN model caching** (`2.80s` cold → **`0.00s` warm**), **auto-detected Llama-3 / Phi-3 / ChatML templates**, **multi-turn `messages` support**, and **`sliding_window.window_size` handling**.
- **Added first-class `--offload mixed` + `--gpu-layers N`** and automatic GPU/CPU binary selection (`prefer_gpu`) in `BackendManager`.
- **Fixed in-process QNN RSS double-counting** in `GET /nadia/telemetry`.
- **Raised default `IkLlamaAdapter` CPU threads from `<= 4` to `<= 6`** based on the measured 3.2B sweep.

---

## 7. Reproduce These Benchmarks

```powershell
# CPU / Mixed / GPU via NADIA CLI
nadia run llama-3.2-3b-q4 --offload cpu --prompt "Explain memory bandwidth." --max-tokens 64
nadia run llama-3.2-3b-q4 --offload mixed --gpu-layers 14 --prompt "Explain memory bandwidth." --max-tokens 64
nadia run llama-3.2-3b-q4 --offload igpu --prompt "Explain memory bandwidth." --max-tokens 64

# Hexagon NPU + live web search
nadia serve qwen2.5-1.5b-qnn --web-search --host 127.0.0.1 --port 8080
```
