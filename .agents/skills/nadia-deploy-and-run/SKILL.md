---
name: nadia-deploy-and-run
description: >-
  Use this skill when the user wants to probe hardware, choose the best local
  LLM or sidecar stack, install a backend runtime (CPU, OpenCL Adreno GPU, or
  Qualcomm Hexagon NPU), or run/serve a model with N.A.D.I.A. including optional
  live internet search.
---

# Deploy and Run Models with N.A.D.I.A.

## Steps

1. **Profile host hardware and check RAM headroom**:
   ```bash
   nadia probe
   ```
   Check `tier`, `available_ram_gb`, `storage_class`, and detected `accelerators` (e.g., `vulkan_igpu`, `snapdragon_npu`).

2. **List compatible models and multimodal sidecars**:
   ```bash
   nadia models list
   nadia sidecars stack
   ```
   Only pick models marked `[OPTIMAL]` or `[COMPATIBLE]` for the current free RAM (treat `Est tok/s*` as a formula estimate, never a measured benchmark).

3. **Install or verify the right backend**:
   - **Windows ARM64 Hexagon NPU**: Verify `onnxruntime-qnn` + `onnxruntime-genai`:
     ```bash
     python -c "from nadia_compute import verify_qnn_htp_ep; print(verify_qnn_htp_ep())"
     ```
   - **Windows ARM64 Adreno GPU**: Install OpenCL Adreno (avoid Vulkan on Adreno drivers):
     ```bash
     nadia backend install ik_llama --prebuilt --gpu-backend opencl-adreno
     ```
   - **Vendor GPU / NPU prebuilts (Linux / Windows x64)**:
     - On minimal Linux hosts, install Vulkan loader & driver first (`sudo dnf install vulkan-loader mesa-vulkan-drivers` on Fedora/RHEL, `sudo apt install libvulkan1 mesa-vulkan-drivers` on Ubuntu/Debian, or `sudo pacman -S vulkan-icd-loader vulkan-radeon` on Arch).
     - Install matching variant: `nadia backend install ik_llama --prebuilt --gpu-backend vulkan|rocm|sycl|openvino|cuda|opencl-adreno`.
     - **AMD XDNA NPU**: `nadia-profiler v0.5.2` distinguishes **XDNA 1 (`1022:1502`, Phoenix/8600G — unsupported for Linux LLM offload, honestly falls back to CPU)** from **XDNA 2 (`1022:17f0`, Strix/300+ — `FastFlowLmAdapter` / `flm`, requires `XRT` + `flm` installed)**.
   - **General CPU (Linux / Windows)**:
     ```bash
     nadia backend install ik_llama --prebuilt
     ```
   Confirm via `nadia backend list`.

4. **Dry-run the deployment plan before launching**:
   ```bash
   nadia deploy <model-id> --dry-run
   ```
   Verify context length, KV quant (`q8_0`), `-np 1`, `--no-repack` (when RAM is tight), and `mlock` status.

5. **Run single-shot or start the OpenAI-compatible gateway**:
   ```bash
   # Single-shot (optional live web search)
   nadia run <model-id> --prompt "..." --max-tokens 80
   nadia run <model-id> --web-search --prompt "..." --max-tokens 80

   # Gateway server
   nadia serve <model-id> --web-search --host 127.0.0.1 --port 8080
   ```

6. **Validate live health**:
   Query `GET http://127.0.0.1:8080/nadia/telemetry` and verify `backend_rss_gb` and `system_available_ram_gb` stay within safe headroom. On PowerShell, use `Invoke-RestMethod` instead of `curl.exe -d` for JSON bodies.
