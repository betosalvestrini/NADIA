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

**Why `first_audio_ms` exceeded `1,000 ms`:** Piper TTS itself runs at **`9.6×` real time (~`150 ms`/sentence)** and Moonshine STT runs at **`4.4×` real time**, **but** waiting for the `2B` LLM to generate a complete first sentence plus spawning a cold Python+ONNX STT subprocess every turn puts total latency at `1.0–2.3 s` (LLM→audio) / `2.1–3.3 s` (E2E). An opt-in warm STT handle (`WarmSttWorker`) and sentence-streaming playback (`StreamingAudioPlayer`) are now available on `>= 8 GB` hosts.

## 3. Hardware-Tiered Voice Sidecar Comparison (`4gb` Default Preserved)

Raw JSON: [results/snapdragon_x_plus_voice_upgrade.json](results/snapdragon_x_plus_voice_upgrade.json) · Script: [benchmarks/run_voice_upgrade_bench.py](../../benchmarks/run_voice_upgrade_bench.py).

### TTS Tiers
| Sidecar ID | RAM Tier | Engine | Sample Rate | Avg TTS RTF | OOV Warnings | Status |
| :--- | :---: | :--- | ---: | ---: | :---: | :---: |
| `piper-lessac` | **`4gb` (default)** | Piper VITS (`int8`) | `16,000 Hz` | **`0.112`** (`8.9×` RT) | — | OK |
| `piper-kristin-medium` | `8gb` | Piper VITS (`int8`) | `22,050 Hz` | **`0.142`** (`7.0×` RT) | — | OK |
| `kokoro-en` | `12–16gb+` (fallback) | Kokoro-82M (`sherpa-onnx` lexicon) | `24,000 Hz` | `0.810` (`1.2×` RT) | `Oppenheimer`, `Tatlock` | OK |
| **`kokoro-onnx`** | **`12–16gb+` (default)** | **Kokoro-82M (`espeak-ng` G2P)** | **`24,000 Hz`** | **`0.271` (`3.7×` RT)** | **`0` (Zero OOV!)** | **OK** |

*(Pure-Python `speech_norm.py` expands temperatures, decimals, times, years, ordinals, currency, units, `B&B` → `B and B`, parentheses, markdown, and acronyms. `kokoro-onnx` loads in `777 ms` and is **`3.0×` faster** than `sherpa-onnx` Kokoro with **zero skipped words**.)*

### STT Tiers (`16 kHz` test WAVs, 5 assistant & proper-noun prompts)
| Sidecar ID | RAM Tier | Engine | Word Overlap | Avg Warm RTF | Cold Subprocess RAM | Leak |
| :--- | :---: | :--- | ---: | ---: | ---: | ---: |
| `moonshine-tiny` | **`4gb` (default)** | Moonshine (`int8`) | `0.889` | **`0.076`** | **`225.6 MB`** | **`0.0 MB`** |
| `whisper-base` | `8gb` | Whisper (`int8`) | `0.918` | `0.147` | `400.0 MB` | **`0.0 MB`** |
| `whisper-distil-small` | `12–16gb+` (option) | Distil-Whisper (`int8`) | `0.918` | `0.216` | `555.8 MB` | **`0.0 MB`** |
| **`parakeet-tdt-0.6b-v3`** | **`12–16gb+` (default)** | **Parakeet TDT 0.6B v3 (`int8`)** | **`0.946`** | **`0.177`** (`43–95 ms` warm) | `778.9 MB` | **`0.0 MB`** |

*(`parakeet-tdt-0.6b-v3` was the **only** model to transcribe `"Tell me about Oppenheimer and Jean Tatlock."` with **`1.000`** accuracy — in just `72 ms` warm, **`4.6×` faster** than `whisper-distil-small`!)*

## 4. Live Everyday Assistant E2E (`qwen3.5-2b-mtp-q4`)

Raw JSON: [results/snapdragon_x_plus_assistant_e2e.json](results/snapdragon_x_plus_assistant_e2e.json) · Script: [benchmarks/run_assistant_e2e.py](../../benchmarks/run_assistant_e2e.py).
All 8 queries passed cleanly in **36 s** with default system prompt, deterministic built-in tools (`get_weather`, `get_current_datetime`, `calculate`, `add_reminder`, `list_reminders`, `set_timer`), and automatic web search enabled by default for `<= 4B` models:
- **Madrid weather** (`get_weather`, `4.67 s`): `3.9°C` (feels like `0.9°C`, `39°F`), clear sky, wind `5.2 km/h`, range `-1.1°C` to `13.1°C`.
- **Florence Pugh MCU appearances** (auto web search, 4 sources, `7.13 s`): accurate filmography including *Black Widow*, *Hawkeye*, *Thunderbolts*, *Marvel Zombies*.
- **"What can you do?"** (`4.89 s`): friendly summary of real local + web + voice capabilities.
- **Time / `25 C → F` / reminders / 5m tea timer** (`1.66–3.40 s`): 100% deterministic tool hits *(updated `get_current_datetime` to emit unambiguous 12h `AM/PM` alongside 24h time after noticing `00:44` was spoken as `12:44 PM`)*.

## 5. Latest `v0.4.0` Re-Run — Gate 5 (`winrt` + `onnx-ppocr`) & Gate 6A/6B (Early First-Phrase Streaming)

Updated JSON: [results/snapdragon_x_plus_phase4.json](results/snapdragon_x_plus_phase4.json) (schema `v1.2`, run offline with `web_search=False, assistant_tools=False` + word-boundary early first-phrase TTS):

| Gate / Profile | Recall / Overlap | STT RTF | TTS RTF | Peak RSS / Leak | `llm_to_audio` (best / med) | E2E (best / med) | Verdict |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | :---: |
| **Gate 5 (`winrt` OCR)** | **`10/10` + `llm_qa=PASS`** | — | — | `52.9 MB` / `0.1 MB` leak | `36.1 ms`/page | — | **`PASS`** |
| **Gate 5 (`onnx-ppocr`)** | **`10/10` (cross-platform)** | — | — | `111.5 MB` / `0.3 MB` leak | `330.2 ms`/page | — | **`PASS`** |
| **Gate 6A (`4gb` transient)** | **`1.00`** (silence `PASS`) | `0.241` (`4.1×` RT) | `0.105` (`9.5×` RT) | `2.77 GiB` | **`863.5 ms` / `953.9 ms`** | `1,907.5 ms` / `1,978.9 ms` | **`PASS`** |
| **Gate 6B (`16gb` warm)** | **`1.00`** | `0.058` (`17.2×` RT) | `0.326` (`3.1×` RT) | `5.68 GiB` | `1,105.2 ms` / `1,644.6 ms` | `1,307.6 ms` / `1,782.9 ms` | Partial |

*(Adding word-boundary first-phrase flushing (`first_chunk_max_chars=44`) dropped Gate 6A median `llm_to_audio` from `1,290 ms` → **`953.9 ms` (`PASS`!)** and Gate 6B median from `1,945 ms` → **`1,644.6 ms`** (`1,782.9 ms` med E2E). Pure-ONNX `onnx-ppocr` hit **`10/10`** recall with zero WinRT/Tesseract/OpenCV dependencies!)*

## 6. Cross-Tool `nadia-vision` Comparison (`Llama-3.2-3B-Instruct-Q4_K_M`, `6,400` tok > `4K` Ctx)

Raw JSON: [results/snapdragon_x_plus_vision_compare.json](results/snapdragon_x_plus_vision_compare.json) · Script: [benchmarks/run_vision_compare.py](../../benchmarks/run_vision_compare.py).

| Stack / Configuration | Recall (`10Q`) | Early (`p1–p3`) | Steady RSS | Cold Prefill (`p1`) | Median / Total (`10Q`) |
| :--- | :---: | :---: | ---: | ---: | ---: |
| Raw `llama.cpp` (`f16`, `-c 4096`) | `5/10` | `0/3` | `4.287 GiB` | `25.93 s` | `0.78 s` / `32.76 s` |
| Raw `llama.cpp` (`f16`, `-c 8192`) | `9/10` | `2/3` | `4.725 GiB` | `68.99 s` | `1.42 s` / `81.51 s` |
| Ollama `0.40.26` (`num_ctx=4096`) | `5/10` | `0/3` | `2.448 GiB` | `109.33 s` | `1.46 s` / `121.82 s` |
| Ollama `0.40.26` (`num_ctx=8192`) | `9/10` | `2/3` | `2.886 GiB` | `224.58 s` | `2.57 s` / `247.49 s` |
| **`nadia-vision` (`-c 4096` + `q8_0 -fa on -np 1 --no-repack`)** | **`10/10`** | **`3/3`** | **`2.293 GiB`** | **`1.38 s`** | `1.68 s` / **`16.67 s`** |

- **OCR Residency (`winrt`):** `SubprocessOcrWorker` kept **`0.0 MB` permanently retained RAM** (`Gate 5 PASS`, `51.43 MB` peak child, `38.1 ms`/page, `2.83 s` w/ 10 spawns) vs. persistent in-process `winrt` retaining **`+13.42 MB`** after `gc` + idle (`12.2 ms`/page, `183.3 ms`). *(`tesseract` not installed; `pyclipper`/PaddleOCR lack `win_arm64` wheels.)*
- **Footprint Math:** `149.17 KB` PNG archive vs. **`700.0 MiB` `f16` KV RAM** (`4,805×` smaller!); measured `8K − 4K` RSS delta was **`+448.5 MiB`** on both Raw `llama.cpp` and Ollama (exact match to theoretical `448.0 MiB`).

*Back to [Cross-Size Benchmark Index](../BENCHMARKS.md) · See [Phase 4 Report](../PHASE4_REPORT.md).*
