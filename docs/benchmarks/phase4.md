# Phase 4 Benchmark Profile — Live Optical OCR Recall & CPU Voice I/O

- **Host**: Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` total RAM, Windows 11 ARM64, Balanced power scheme)
- **Sidecars**: `winrt-ocr` (native offline Windows OCR) · `silero_vad.onnx` (`0.6 MB`) · `moonshine-tiny-en-int8` (`107.6 MB`) · `vits-piper-en_US-lessac-low-int8` (`21.1 MB` + `6.3 MB` `lexicon-en-us.txt`) · LLM: `qwen3.5-2b-mtp-q4` (`1.24 GiB`, `12/12` quality)
- **Reproducible Script & Raw JSON (Schema v1.0)**: [benchmarks/run_phase4.py](../../benchmarks/run_phase4.py) → [results/snapdragon_x_plus_phase4.json](results/snapdragon_x_plus_phase4.json)

## 1. Gate 5 — Live Optical OCR Recall (`PASS`)

10 multi-turn conversation pages rendered to compact grayscale PNGs with **intentionally blank `summary=""`** in `index.json`, proving recall comes 100% from transient subprocess OCR:

| Metric | Target | Measured | Status |
| :--- | :--- | ---: | :---: |
| OCR Engine | CPU / OS offline | `winrt` (`Windows.Media.Ocr`) | OK |
| Exact Fact Recall (10 PNGs) | High recall | **`10/10` (`100.0%`)** | **`PASS`** |
| Avg Archived PNG Size | Compact | **`8.98 KB`/page** | OK |
| OCR Latency / Page (median / range) | Low | **`35.3 ms`** (`33.6–37.0 ms`, σ=`0.93`) | OK |
| Peak Transient Subprocess RAM | `<= 200.0 MB` | **`52.72 MB`** (`52.0–52.72 MB`) | **`PASS`** |
| Max Parent Leaked RAM After Exit | `<= 5.0 MB` | **`0.23 MB`** | **`PASS`** |

*(Note: live LLM Q&A via `/v1/chat/completions` with `optical_ocr=true` executed in `1.75 s` and pulled text straight from an OCR'd PNG — it matched an older pre-existing `build verification code` page in `~/.nadia/optical_archive` (`ZEBRA-7491-DELTA`) because `session_id` wasn't scoped.)*

## 2. Gate 6 — Live Voice Loop (`Silero VAD → Transient Moonshine STT → Streaming LLM → Piper TTS`)

5 measured end-to-end voice turns + 2.0 s silence-rejection check:

| Metric | Target | Measured (median / min–max) | Status |
| :--- | :--- | ---: | :---: |
| Silence Rejection (`2.0 s` silence WAV) | `has_speech = false` | **`true`** (`silero-vad`, STT skipped) | **`PASS`** |
| STT Transcript Word Overlap | High | **`1.00`** (`0.88–1.00`, 4/5 exact!) | **`PASS`** |
| STT Real-Time Factor (`stt_rtf`) | `< 1.0` | **`0.23`** (`0.21–0.49` — **`4.4×` RT**) | **`PASS`** |
| TTS Real-Time Factor (`tts_rtf`) | `< 1.0` | **`0.10`** (`0.10–0.11` — **`9.6×` RT**) | **`PASS`** |
| Combined Peak RSS (LLM + Voice) | `<= 7.52 GB` | **`2.39–2.70 GiB`** | **`PASS`** |
| `llm_to_first_audio_ms` (sentence #1) | `<= 1,000 ms` | **`1,715.7 ms`** (`1,019.4–2,299.7 ms`) | **`MISS`** *(honest)* |
| `end_to_end_first_audio_ms` (incl. STT spawn) | `<= 1,000 ms` | **`2,724.5 ms`** (`2,111.8–3,315.4 ms`) | **`MISS`** *(honest)* |

**Why `first_audio_ms` exceeded `1,000 ms`:** Piper TTS itself runs at **`9.6×` real time (~`150 ms`/sentence)** and Moonshine STT runs at **`4.4×` real time**, **but** waiting for the `2B` LLM to generate a complete first sentence plus spawning a cold Python+ONNX STT subprocess every turn puts total latency at `1.0–2.3 s` (LLM→audio) / `2.1–3.3 s` (E2E). An opt-in warm STT handle and clause-level TTS splitting are clear follow-ups for Phase 4.5.

*Back to [Cross-Size Benchmark Index](../BENCHMARKS.md) · See [Phase 4 Report](../PHASE4_REPORT.md).*
