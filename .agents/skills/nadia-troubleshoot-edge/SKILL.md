---
name: nadia-troubleshoot-edge
description: >-
  Use this skill when diagnosing N.A.D.I.A. runtime failures on small or edge
  hardware, including tight-RAM OOM/swap stalls, Qualcomm Hexagon NPU QNN
  execution provider errors, Adreno Vulkan hangs, Windows PDH errors, or
  PowerShell JSON quoting issues.
---

# Troubleshoot N.A.D.I.A. on Small & Edge Hardware

## Quick Checklist

1. **QNN Hexagon NPU error (`QNN execution provider is not supported in this build.`)**
   - `onnxruntime-qnn >= 2.9` + `onnxruntime-genai >= 0.20` use the ORT plugin EP architecture.
   - Ensure `og.register_execution_provider_library("QNNExecutionProvider", path_to_onnxruntime_providers_qnn_dll)` is called (`QnnHtp.dll` is the wrong DLL to pass here).
   - Verify with `python -c "from nadia_compute import verify_qnn_htp_ep; print(verify_qnn_htp_ep())"`.

2. **Windows ARM64 Adreno GPU hang (`llama-bench` / `llama-server` never exits)**
   - Kill lingering `llama-bench.exe` / `llama-server.exe` processes.
   - Do not use `--gpu-backend vulkan` on Windows Adreno X1-45 drivers; install and use `--gpu-backend opencl-adreno` instead.

3. **Severe slow decode (`< 1 tok/s`) or long load time**
   - Run `nadia probe` and compare `available_ram_gb` against model disk size.
   - Confirm `-np 1` and `--no-repack` are active for models >1.25 GB when `disk_gb * 2.0 > available_ram_gb`.
   - Prefer `llama-3.2-1b-q4` (`0.75 GB`), `qwen2.5-1.5b-qnn` (`1.40 GB`, ~1.95 GB RSS on NPU), or ternary `BitNet b1.58 2B4T`.

4. **Windows PDH error (`PdhAddEnglishCounterW failed`)**
   - Occurs when `psutil.swap_memory()` runs in restricted environments. Guard calls with `try/except (RuntimeError, OSError)`.

5. **Windows sandbox `TestClient` hang**
   - `fastapi.testclient.TestClient` can hang on `anyio` `socketpair()`. Test endpoints via in-process Starlette `Request` coroutines.

6. **PowerShell JSON error (`500 JSONDecodeError`)**
   - `curl.exe -d $json` strips double quotes in PowerShell 5.1. Use `Invoke-RestMethod` or Python `httpx`.

7. **Linux Vulkan GPU missing on Fedora / RHEL / minimal hosts**
   - `libvulkan.so.1` lives at `/usr/lib64/libvulkan.so.1` on Fedora/RHEL. Install `sudo dnf install vulkan-loader mesa-vulkan-drivers` (or `apt install libvulkan1 mesa-vulkan-drivers` on Debian/Ubuntu) and run `nadia backend install ik_llama --prebuilt --gpu-backend vulkan`.

8. **`llama.cpp >= b13852` `--mlock` error or nested tarball layout**
   - `nadia-compute >= v0.5.1` flattens nested top-level directories (e.g. `llama-b13852/`) and probes `--help` to emit `--load-mode mmap+mlock` on `llama.cpp >= b13852` while keeping `--mlock` on older builds.

9. **CPU run accidentally launching Vulkan binary (`backends.json` override)**
   - Fixed in `nadia-compute >= v0.5.4`: GPU installs no longer overwrite the default `ik_llama` override in `~/.nadia/backends.json`. Verify with `BackendManager().resolve_binary("ik_llama", prefer_gpu=False)`.

10. **AMD XDNA 1 (`1022:1502`) falling back to CPU when `--offload npu` is passed**
    - Expected and honest: Linux `FastFlowLM` / `Lemonade` LLM runtimes require **XDNA 2 (`1022:17f0`, Strix/Krackan/Halo)** plus AMD `XRT` and the `amdxdna` driver. XDNA 1 (Phoenix/Hawk Point, e.g. Ryzen 5 8600G) is detected honestly and routed to Zen 4 AVX-512 CPU.
