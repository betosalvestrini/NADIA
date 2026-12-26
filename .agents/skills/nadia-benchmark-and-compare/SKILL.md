---
name: nadia-benchmark-and-compare
description: >-
  Use this skill when the user wants to benchmark local LLM inference speed,
  memory usage, or quality with N.A.D.I.A. and compare it fairly against raw
  llama.cpp, onnxruntime-genai, or other local inference tools.
---

# Benchmark and Compare N.A.D.I.A.

## Core Rules
- Always run **identical prompts and token limits** across compared tools.
- Never mix formula estimates (`Est tok/s*`) with measured throughput (`pp64`, `tg32`, wall-clock tok/s).
- Only report throughput numbers for tools that actually ran on this host.

## Steps

1. **Record host state before benchmarking**:
   Note total RAM, **available RAM** right before load, OS/arch, CPU cores, and backend binary version.

2. **Measure raw untuned vs. NADIA-tuned `llama.cpp` (`llama-bench`)**:
   ```bash
   # Untuned baseline
   llama-bench -m <model.gguf> -p 64 -n 32 -r 1 -t 8 -fa 0 -ctk f16 -ctv f16

   # NADIA-tuned CPU
   llama-bench -m <model.gguf> -p 64 -n 32 -r 1 -t 4 -fa 1 -ctk q8_0 -ctv q8_0

   # OpenCL Adreno GPU (when available)
   llama-bench -m <model.gguf> -p 64 -n 32 -r 1 -ngl 99 -t 4 -fa 1 -ctk q8_0 -ctv q8_0
   ```

3. **Benchmark the live N.A.D.I.A. gateway gate**:
   ```bash
   nadia bench <model-id> --url http://127.0.0.1:8080 --duration-min 1
   ```
   Accept honest `FAIL` verdicts when decode drops below `6.0 tok/s` or RSS exceeds budget.

4. **Test real prompt quality & live search grounding**:
   Include at least:
   - One concise technical reasoning prompt (offline)
   - One small coding prompt (offline)
   - One factual question requiring live search (`--web-search`) and check citations + answer accuracy

5. **Save and document results**:
   Record measured load time, prompt eval tok/s, decode tok/s, peak RSS GB, and system caveats (e.g., Windows Adreno Vulkan hang) in `docs/BENCHMARKS.md`.
