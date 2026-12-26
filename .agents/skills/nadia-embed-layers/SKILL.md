---
name: nadia-embed-layers
description: >-
  Use this skill when the user wants to embed one or more individual N.A.D.I.A.
  layer packages (nadia-profiler, nadia-router, nadia-compute, nadia-memory,
  nadia-vision, nadia-voice) inside another Python project without installing
  the full NADIA orchestrator.
---

# Embed Individual N.A.D.I.A. Layers

Every layer installs standalone via `pip install git+https://github.com/betosalvestrini/nadia-<layer>.git` and never imports `nadia`.

## Choose the Right Layer(s)

| Goal in Your App | Package to Install | Extra Deps |
| :--- | :--- | :--- |
| Detect RAM tier, SIMD, GPU/NPU & safe budget | `nadia-profiler` | `pydantic`, `psutil` |
| Route workloads honestly across CPU/GPU/NPU | `nadia-router` | `nadia-profiler` |
| Manage `llama.cpp`/BitNet/QNN backends & installer | `nadia-compute` (`[qnn]` optional) | `nadia-profiler`, `httpx` |
| Plan `mmap`/`mlock`/MoE cache & hold RAM budgets | `nadia-memory` | `nadia-profiler` |
| Zero-residency optical OCR recall index + tool schema | `nadia-vision` | `pydantic` only |
| On-demand VAD/STT/TTS voice contracts & Gate 6 | `nadia-voice` | `pydantic` only |

## Quick Recipes

1. **Profile & Budget (also works via `python -m nadia_profiler`)**:
   ```python
   from nadia_profiler import compute_memory_budget, probe_hardware

   profile = probe_hardware()
   budget = compute_memory_budget(profile)
   print(profile.ram_tier.value, budget.total_model_budget_gb)
   ```

2. **Route a Third-Party Backend (e.g., Ollama or Custom NPU)**:
   ```python
   from nadia_router import plan_dispatch

   decision = plan_dispatch(profile, backend_name="ollama", supports_gpu=True)
   print(decision.device, decision.gpu_layers, decision.reason)
   ```

3. **Reserve Transient Worker Memory Safely**:
   ```python
   from nadia_memory import MemoryReservationManager

   mgr = MemoryReservationManager(budget_gb=budget.total_model_budget_gb)
   with mgr.hold("ocr-worker", 0.25):
       pass  # Automatically released even if an exception occurs
   ```

4. **Verify Zero Orchestrator Coupling**:
   Run your integration test and assert `"nadia" not in sys.modules`.
