# N.A.D.I.A. Offline Handbook — Overview & Architecture

## What is N.A.D.I.A.?
N.A.D.I.A. (*Nano Assistant for Decentralized Intelligence and Autonomy*) is a private, local-first AI assistant designed specifically for everyday laptops and older computers with **4 GB to 16 GB of RAM** (plus scaling to 32–64 GB+ workstations). Its mission is to help people get fast, helpful, private AI—and keep older hardware useful instead of throwing it away.

## Privacy & Zero Hidden Telemetry
- Everything runs **on your own device** by default. Your chats, memories, documents, recipes, calendars, and smart-home actions stay in local files under `~/.nadia/` (or `NADIA_STATE_DIR`).
- **Zero hidden telemetry:** N.A.D.I.A. does not secretly upload usage stats, prompts, or feedback to any cloud server.
- Optional features—like **local feedback capture**, **adaptive tool promotion**, **idle memory consolidation**, **live web search**, and **cloud frontier LLM providers**—are clearly disclosed and controlled by you in initial setup and Settings.

## How the Six Lightweight Layers Work Together
1. **`nadia-profiler` (Layer 1):** Detects RAM tier (4/8/16/32/64 GB+), CPU cores/SIMD, disk class (NVMe/SATA/HDD), battery/thermals, and GPUs/NPUs so N.A.D.I.A. never overloads your machine.
2. **`nadia-router` (Layer 2):** Chooses the best device (CPU, iGPU, dGPU, or Qualcomm Hexagon NPU) with honest CPU fallbacks whenever an accelerator is unavailable or slower.
3. **`nadia-compute` (Layer 3):** Runs proven native engines (`llama.cpp`/`ik_llama`, `onnxruntime-genai` QNN NPU, `BitNet`, `openset`, `BeeBit`) with single-slot `-np 1`, Flash Attention (`-fa on`), and optional `--mmproj` vision projectors.
4. **`nadia-memory` (Layer 4):** Uses `mmap`, adaptive `--no-repack`, MoE hot-expert residency (`ClassLruTracker`), and `NKV1`/`NKV3` (`zstd`) compressed KV-cache session persistence (`7.28x` compression).
5. **`nadia-vision` (Layer 5):** Zero-RAM-idle optical context memory—archives older chat turns into tiny grayscale PNGs (`5-9 KB`) and runs transient OCR (`winrt` or cross-platform `onnx-ppocr`) only when recalling them.
6. **`nadia-voice` (Layer 6):** Hardware-tiered CPU voice (`silero-vad` + `Moonshine Tiny`/`Piper` on 4 GB, `Whisper Base` on 8 GB, `Parakeet TDT`/`Kokoro ONNX` on 16 GB+), plus optional wake-word and barge-in.
