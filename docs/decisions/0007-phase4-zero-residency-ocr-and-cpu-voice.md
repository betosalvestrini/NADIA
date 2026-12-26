# ADR 0007: Phase 4 Zero-Residency OCR (`winrt`) and On-Demand CPU Voice (`sherpa-onnx`)

- **Status:** Accepted
- **Date:** 2026-12-26
- **Applies To:** `nadia-vision`, `nadia-voice`, `NADIA`

## Context

Phase 4 replaces the Layer 5 text-index stub and Layer 6 contracts with real end-to-end Optical Context Recall (PNG archival + transient OCR) and CPU-first Voice I/O (`VAD → STT → LLM → TTS`), without adding C++ compiler requirements or bloated core dependencies on Windows ARM64 (`15.60 GiB` Snapdragon X Plus).

## Decision

1. **Optional-Dependency Extras (Zero Core Bloat)**:
   - `nadia-vision` keeps `pydantic>=2.7` as its sole mandatory dependency; `pillow`/`psutil` (`[ocr]`), `winrt-*` (`[winrt]`), and `onnxruntime`/`numpy` (`[onnx]`) are opt-in.
   - `nadia-voice` keeps `pydantic>=2.7` as its sole mandatory dependency; `sherpa-onnx`/`numpy`/`psutil`/`httpx` live in `[audio]`.
2. **Layer 5 Optical Recall — Native WinRT OCR Subprocess + Tesseract Fallback**:
   - `rapidocr` was avoided on Windows ARM64 because its `pyclipper` dependency has no `win_arm64` wheel.
   - `ConversationPageRenderer` renders compact grayscale PNGs (`~9 KB`/page), and `SubprocessOcrWorker` spawns an isolated child process using offline `Windows.Media.Ocr` (`winrt-ocr`) on Windows (with `tesseract` CLI fallback on Linux/macOS), exiting immediately after returning extracted text so 100% of worker RAM is reclaimed.
3. **Layer 6 Voice I/O — Unified `sherpa-onnx 2.0.4` + `lexicon-en-us.txt`**:
   - One prebuilt `win_arm64` wheel (`sherpa-onnx 2.0.4`) powers **Silero VAD** (`0.6 MB`), **Moonshine Tiny EN int8** transient STT subprocess (`107.6 MB`), and **Piper VITS EN-US Lessac Low int8** TTS (`21.1 MB` + `6.3 MB` `lexicon-en-us.txt`, required because `sherpa-onnx 2.0.4` omits bundled GPL `espeak-ng`).
   - `unload_stt_between_turns=True` keeps `0 MB` of STT RAM resident when idle.

## Measured Evidence (`snapdragon_x_plus_phase4.json`)

- **Gate 5 (Live Optical OCR Recall, 10 PNGs with blank summaries)**: **`PASS`** — **`10/10` (`100%`) recall**, **`52.72 MB` peak transient RAM** (vs `200 MB` limit), **`0.23 MB` max leaked RAM** (vs `5 MB` limit), **`35.3 ms` median OCR latency**, avg PNG **`8.98 KB`**.
- **Gate 6 (Live 5-Turn Voice Loop, `qwen3.5-2b-mtp-q4`)**: **Partial (`RTF`/`RAM`/`silence` `PASS`; `first_audio_ms` over `1 s` ceiling)** — silence rejected (`100%`), transcript word overlap **`1.00` median**, **`stt_rtf = 0.226`** (`4.4×` RT), **`tts_rtf = 0.104`** (`9.6×` RT), combined peak RSS **`2.70 GiB`**, `llm_to_first_audio_ms` **`1,019.4 ms` best / `1,715.7 ms` median** (`end_to_end` `2,111.8–3,315.4 ms`).

## Consequences

- Layer 5 achieves real zero-residency PNG archival and OCR recall at `< 53 MB` transient peak and `0.23 MB` leak.
- Layer 6 achieves real-time+ offline CPU voice I/O (`4.4×` STT, `9.6×` TTS) with `~2.4–2.7 GiB` combined RSS. Reaching `< 1,000 ms` end-to-end first audio will require keeping a lightweight warm STT handle (opt-in on 8–16 GB hosts) and/or clause-level TTS splitting before sentence completion.
