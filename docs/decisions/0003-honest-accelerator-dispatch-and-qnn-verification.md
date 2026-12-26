# ADR 0003: Honest Accelerator Dispatch and Live QNN Provider Verification

- **Status:** Accepted
- **Date:** 2026-12-26

## Context
Early prototypes risked reporting `htp_ready=True` whenever `QnnHtp.dll` existed on disk — even if ONNX Runtime did not actually register `QNNExecutionProvider`. On Windows ARM64, Vulkan (`Adreno X1-45`) also hung during shader init while OpenCL succeeded.

## Decision
1. `nadia-router` (`plan_dispatch`) only selects GPU/NPU offload when **both** host hardware and backend adapter explicitly support it; otherwise it falls back honestly to CPU with a clear warning.
2. `verify_qnn_htp_ep()` requires actual QNN EP registration in ORT (`htp_dll_present` tracked separately), and `inspect_qnn_model_providers()` verifies `genai_config.json` explicitly configures `qnn`.
3. Default Windows ARM64 GPU prebuilts to `opencl-adreno` rather than Vulkan.

## Consequences
- **Positive:** Eliminates silent CPU fallbacks falsely labeled "NPU" and avoids hung Vulkan launches.
- **Negative:** Unsupported NPU packages (such as `llmware/llama-3.2-3b-onnx-qnn` on ORT-GenAI `0.20.0`) are explicitly excluded from `nadia setup`.
