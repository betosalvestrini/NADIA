# N.A.D.I.A. Benchmarks & Multi-Tool Comparison

All throughput numbers below are **real measured runs** on the same host hardware — never formula estimates (`Est tok/s*`).

## 1. Test Environment

| Property | Value |
| :--- | :--- |
| **OS / Arch** | Windows 11 ARM64 (`win_arm64`) |
| **SoC / CPU** | Qualcomm Snapdragon X Plus (`X1P42100`, 8 physical / 8 logical cores, `ARM NEON+dotprod`) |
| **Accelerators** | `Qualcomm(R) Adreno(TM) X1-45 GPU` + `Qualcomm(R) Hexagon(TM) NPU` (`ACPI\QCOM0D0A`) |
| **System RAM** | `15.60 GB` total (`3.94 GB` available at benchmark start) |
| **Python** | `3.13.13` ARM64 (`.venv`) |
| **Native Runtimes** | `ggml-org/llama.cpp b13721` (CPU ARM64 & OpenCL Adreno ARM64), `onnxruntime-qnn 2.9.0`, `onnxruntime-genai 0.20.0` |
| **Other Tools Checked** | Ollama: **not installed** (`~/.ollama` only holds SSH keys); LM Studio: desktop binary present without CLI/models — **no throughput numbers are claimed for uninstalled tools** |

---

## 2. Head-to-Head Measured Throughput (Same Host, Same Models)

### A. `llama-bench` (`pp64` / `tg32`, `-r 1`) — Untuned CPU vs. NADIA-Tuned CPU vs. OpenCL Adreno GPU

| Model | Disk Size | Tool / Profile | Flags | Prompt (`pp64`) | Decode (`tg32`) |
| :--- | ---: | :--- | :--- | ---: | ---: |
| `llama-3.2-1b-q4` | 0.75 GB | Raw untuned `llama.cpp` CPU | `-t 8 -fa 0 -ctk f16 -ctv f16` | **445.53 tok/s** | **92.38 tok/s** |
| `llama-3.2-1b-q4` | 0.75 GB | NADIA-tuned `llama.cpp` CPU | `-t 4 -fa 1 -ctk q8_0 -ctv q8_0` | 320.18 tok/s | 72.33 tok/s |
| `llama-3.2-1b-q4` | 0.75 GB | `llama.cpp` OpenCL Adreno X1-45 | `-ngl 99 -t 4 -fa 1 -ctk q8_0 -ctv q8_0` | 342.29 tok/s | 31.02 tok/s |
| `qwen2.5-1.5b-q4` | 1.04 GB | Raw untuned `llama.cpp` CPU | `-t 8 -fa 0 -ctk f16 -ctv f16` | 237.73 tok/s | 46.00 tok/s |
| `qwen2.5-1.5b-q4` | 1.04 GB | NADIA-tuned `llama.cpp` CPU | `-t 4 -fa 1 -ctk q8_0 -ctv q8_0` | **264.28 tok/s** | **65.87 tok/s** (**+43%**) |
| `qwen2.5-1.5b-q4` | 1.04 GB | `llama.cpp` OpenCL Adreno X1-45 | `-ngl 99 -t 4 -fa 1 -ctk q8_0 -ctv q8_0` | 230.45 tok/s | 12.64 tok/s |

**Key takeaway**: On `qwen2.5-1.5b-q4`, NADIA's conservative CPU flags (`-t 4 -fa 1 -ctk q8_0 -ctv q8_0`) outperformed untuned 8-thread `f16` KV by **+43% decode** (`65.87` vs. `46.00 tok/s`) and **+11% prompt eval**. On the smaller `llama-3.2-1b-q4` model, 8-thread `f16` KV was faster in single-run micro-bench (`92.38` vs. `72.33 tok/s`), showing why real per-model benchmarking matters instead of blanket assumptions.

*Driver caveat*: `ggml-org/llama.cpp b13721` **Vulkan** (`bin-win-vulkan-arm64`) hung during Adreno X1-45 shader initialization on this Windows driver and is kept opt-in; **OpenCL Adreno** completed every test cleanly.

### B. Qualcomm Hexagon NPU (`QNN HTP`) — Raw `onnxruntime-genai` vs. N.A.D.I.A. Orchestrator

| Model | Runner | Mode / Prompt | Load | Prompt Eval | Decode | RSS |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| `qwen2.5-1.5b-qnn` | Raw `onnxruntime-genai` + `onnxruntime-qnn` | Offline Prompt A (25 tok) | 2.96 s | 413.67 tok/s | **66.97 tok/s** | 1.922 GB |
| `qwen2.5-1.5b-qnn` | Raw `onnxruntime-genai` + `onnxruntime-qnn` | Offline Prompt B (24 tok) | 2.61 s | 388.91 tok/s | **66.70 tok/s** | 1.904 GB |
| `qwen2.5-1.5b-qnn` | `nadia run qwen2.5-1.5b-qnn` | Offline Prompt A | **2.54 s** | 381.10 tok/s | **66.72 tok/s** | 1.928 GB |
| `qwen2.5-1.5b-qnn` | `nadia run qwen2.5-1.5b-qnn --web-search` | Live Search Prompt C | 2.60 s | **850.14 tok/s** | **58.09 tok/s** | 1.946 GB |
| `qwen2.5-1.5b-qnn` | `nadia serve` (`POST /v1/chat/completions`) | Live Search Prompt C (307 tok) | 2.56 s | **953.09 tok/s** | **56.26 tok/s** | 1.952 GB |

**Key takeaway**: N.A.D.I.A.'s in-process QNN adapter adds **essentially zero throughput overhead** compared to raw `onnxruntime-genai` (`66.72` vs. `66.97 tok/s` decode, `2.54s` vs. `2.96s` load) while adding hardware probing, OpenAI API compatibility, telemetry, and live web-search citations.

### C. Tight-RAM Stress Test (Previously Measured on This Host)

| Model | Backend / Flags | Disk / RSS | Load | Prompt / Decode | `nadia bench` Gate |
| :--- | :--- | ---: | ---: | ---: | :--- |
| `llama-3.2-3b-q4` | `llama.cpp` CPU (`-t 8`, `-np 1 --no-repack`) | 1.88 GB / 3.90 GB (92.7% RAM) | **14.2 s** (was `>45s` untuned) | 15.60 / 0.66 tok/s | **FAIL** (`0.31 tok/s < 6.0` floor) |

*Note*: When available RAM is ~4 GB, a 1.88 GB Q4 model leaves almost no headroom for the OS and page cache, causing severe slowdowns — demonstrating why N.A.D.I.A.'s honest RAM budget governor and `FAIL` gate matter.

---

## 3. Prompt Quality & Live Web-Search Grounding

### Prompt A — Offline Technical Reasoning
*"In two concise sentences, explain why memory bandwidth limits local LLM token generation speed."*
- **`qwen2.5-1.5b-qnn` (Hexagon NPU, `66.72 tok/s`)**: Answered concisely but expanded `"LLM"` as `"Local Learning Module"` (typical 1.5B phrasing quirk).
- **`llama-3.2-1b-q4` (OpenCL Adreno, `llama-cli -st`)**: Answered clearly in ~2 sentences at lower factual precision (also expanded LLM loosely).

### Prompt B — Offline Python Coding
*"Write a Python function `chunk_list(items, size)` that yields fixed-size chunks."*
- **`qwen2.5-1.5b-qnn` (Hexagon NPU, `66.70 tok/s`)**: Correctly proposed `itertools.islice` generator pattern.
- **`qwen2.5-1.5b-q4` (OpenCL Adreno, `llama-cli -st`)**: Emitted clean `def chunk_list(items, size): for i in range(0, len(items), ...)` generator implementation.

### Prompt C — Live Web Search Grounding (`--web-search` & `POST /v1/chat/completions`)
*"What is the Snapdragon X Plus NPU rated in TOPS?"*
- **Gateway latency**: `6.31 s` end-to-end (`HTTP 200`, `4` Wikipedia citations returned by `/nadia/search` & `nadia_sources`).
- **Model answer**: *"The Snapdragon X Plus NPU is rated at **up to 45 TOPS** for on-device AI workloads across multiple X1 configurations."*
- **Cited sources**: `[1]` List of Qualcomm Snapdragon systems on chips, `[2]` Surface Pro 11th Edition, `[3]` Lunar Lake, `[4]` Qualcomm Hexagon.
- **Small-model nuance**: Even with accurate citations, the 1.5B model appended a slightly hallucinated follow-up sentence about `"Snapdragon X2 series"` — showing why returning raw `nadia_sources` alongside the answer is valuable for verification.
- **Gateway RSS before model load**: `76.8 MB` (`requests_served: 0`, `swap_pressure_warning: false`).

---

## 4. Standalone 6-Layer Smoke Test (Zero `NADIA` Orchestrator Imports)

Verified all 6 layer packages work independently inside a single script with **`assert "nadia" not in sys.modules`**:

```json
{
  "elapsed_ms": 4762.8,
  "orchestrator_imported": false,
  "ram_tier": "16gb",
  "budget_gb": 3.91,
  "router_device": "npu",
  "memory_held_remaining_gb": 3.71,
  "memory_released_remaining_gb": 3.91,
  "qnn_htp_ready": true,
  "vision_hits": 1,
  "vision_gate_pass": true,
  "voice_gate_pass": true
}
```

---

## 5. Capability Comparison Matrix (N.A.D.I.A. vs. Other Local LLM Tools)

*Architectural comparison only — throughput is reported above strictly for tools executed on this host.*

| Capability | N.A.D.I.A. | Raw `llama.cpp` | `onnxruntime-genai` | Ollama *(not installed)* | LM Studio *(GUI only here)* |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **4–16 GB RAM budget governor & OOM warnings** | Yes (`nadia-profiler`) | Manual | Manual | Partial | Partial |
| **Honest pass/fail benchmark gate** | Yes (`nadia bench`) | Raw numbers only | Manual | No | No |
| **Qualcomm Hexagon NPU (`QNN HTP`)** | Yes (in-process EP) | No | Yes (manual EP reg) | Varies | Varies |
| **OpenCL Adreno GPU (Win ARM64)** | Yes (automated installer) | Yes (manual download) | No | Limited | Limited |
| **Embeddable standalone Python layers** | **Yes (6 repos)** | No (C++ CLI/lib) | Partial (runtime only) | No (daemon only) | No (desktop app) |
| **Built-in live web search + citations** | Yes (`--web-search`) | No | No | No | Plugin/app dependent |
| **Optical OCR recall & Voice contracts** | Yes (`nadia-vision`, `nadia-voice`) | No | No | No | No |
| **Idle gateway RAM overhead** | **~77 MB** | Tiny (C++) | N/A (library) | Background service | Heavy Electron GUI |

---

## 6. Reproduce These Benchmarks

```powershell
# 1. Probe hardware & check budget
nadia probe

# 2. Compare raw untuned vs. NADIA-tuned CPU vs. OpenCL Adreno GPU
$m = "$env:USERPROFILE\.nadia\models\qwen2.5-1.5b-q4\qwen2.5-1.5b-instruct-q4_k_m.gguf"
& "$env:USERPROFILE\.nadia\bin\ik_llama\llama-bench.exe" -m $m -p 64 -n 32 -r 1 -t 8 -fa 0 -ctk f16 -ctv f16
& "$env:USERPROFILE\.nadia\bin\ik_llama\llama-bench.exe" -m $m -p 64 -n 32 -r 1 -t 4 -fa 1 -ctk q8_0 -ctv q8_0
& "$env:USERPROFILE\.nadia\bin\ik_llama_opencl_adreno\llama-bench.exe" -m $m -p 64 -n 32 -r 1 -ngl 99 -t 4 -fa 1 -ctk q8_0 -ctv q8_0

# 3. Run Qualcomm Hexagon NPU offline & with live web search
nadia run qwen2.5-1.5b-qnn --prompt "In two concise sentences, explain why memory bandwidth limits local LLM token generation speed." --max-tokens 80
nadia run qwen2.5-1.5b-qnn --web-search --prompt "What is the Snapdragon X Plus NPU rated in TOPS?" --max-tokens 80

# 4. Serve OpenAI-compatible gateway + telemetry
nadia serve qwen2.5-1.5b-qnn --web-search --host 127.0.0.1 --port 8080
```
