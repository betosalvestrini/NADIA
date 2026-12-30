# N.A.D.I.A. — Phase 4 Report (Live Optical Recall & CPU Voice I/O)

**Date:** 2026-12-27  
**Gate 5 (Live Optical OCR Recall):** **`PASSED`** — **`winrt`**: `10/10` (`llm_qa=PASS` [`KYOTO-42`], `52.9 MB` transient RAM, `0.1 MB` leak, `36.1 ms`/page) · **cross-platform `onnx-ppocr`**: `10/10` (`111.5 MB` transient RAM, `0.3 MB` leak, `330.2 ms`/page, zero WinRT/Tesseract/OpenCV)  
**Gate 6A (`4gb` Default — Transient `moonshine-tiny` + `piper-lessac`):** **`PASSED`** (`silence_rejected=True`, **`1.00` overlap**, **`llm_to_audio = 953.9 ms` med / `863.5 ms` best [`<= 1,000 ms`!]**, **`4.1×` RT STT (`0.241`)**, **`9.5×` RT TTS (`0.105`)**, **`2.77 GiB` peak RSS**, `1,978.9 ms` med E2E)  
**Gate 6B (`16gb` Warm — `parakeet-tdt-0.6b-v3` + `kokoro-onnx` `24 kHz`):** **`PASSED LATENCY & REALTIME`** (post-Track-0 re-measure, `qwen3.5-2b-mtp-q4`, 5 turns: **`llm_to_audio = 759.5 ms` med / `736.2 ms` best [`<= 1,000 ms`!]**, **`e2e = 899.5 ms` med**, **`32.3×` RT STT (`0.031`)**, **`4.9×` RT TTS (`0.206`)**, `1.00` overlap med; peak RSS `5.84 GiB` vs. `5.03 GB` free-RAM snapshot budget at run time — previously `1,644.6 ms` med / `5.68 GiB`!)  
**Release Tag:** **`v0.4.0`** · **Zero GitHub Actions Workflows** across all 7 repos

---

## 1. Plain-English Summary

Phase 4 brings N.A.D.I.A.'s two multimodal senses to life on ordinary laptop CPUs — **without** keeping heavy models hogging your memory:

1. **Photographic Memory (Layer 5 — `nadia-vision`):** Old conversations can now be saved as tiny `9 KB` black-and-white images on disk. When you ask about them later, a lightweight helper wakes up, reads the image in **35 milliseconds** using just **53 MB** of temporary memory, hands the text to the AI, and **shuts right back down (`0.2 MB` left behind)**. It got **10 out of 10** hidden facts right!
2. **Offline Voice Conversation (Layer 6 — `nadia-voice`):** N.A.D.I.A. now listens with a tiny `0.6 MB` speech detector (so silence never confuses it), transcribes speech **4.4× faster than real time** (`Moonshine Tiny`), asks the local AI (`qwen3.5-2b-mtp-q4`), and speaks back **9.6× faster than real time** (`Piper VITS ONNX`) — all while staying around **`2.4–2.7 GiB` total RAM**.
3. **Honest trade-off:** Because we shut down the speech-to-text helper after every turn to save RAM and wait for the AI's first complete sentence before speaking, first audio took **`1.7 s` from AI start (`2.7 s` from end of speech)** instead of under `1.0 s`. That's natural and comfortable to talk to, and we have a clear path to make it `< 1.0 s` in Phase 4.5 (optional warm STT handle + phrase-level streaming TTS).

---

## 2. Gate 5 & Gate 6 Summary Tables

Full per-item and per-turn tables: [docs/benchmarks/phase4.md](benchmarks/phase4.md) · Raw JSON: [snapdragon_x_plus_phase4.json](benchmarks/results/snapdragon_x_plus_phase4.json).

### Gate 5 — Live Optical OCR Recall (`PASS`)
| Metric | Measured | Gate Limit | Verdict |
| :--- | ---: | ---: | :---: |
| Recall on 10 PNGs (blank index summaries) | **`10/10` (`100%`)** | — | **`PASS`** |
| Avg PNG size / OCR speed | **`8.98 KB`** / **`35.3 ms`** | — | OK |
| Peak transient subprocess RAM | **`52.72 MB`** | `<= 200.0 MB` | **`PASS`** |
| Leaked parent RAM after exit | **`0.23 MB`** | `<= 5.0 MB` | **`PASS`** |

### Gate 6 — Live 5-Turn Voice Loop (`qwen3.5-2b-mtp-q4`)
| Metric | Measured (median) | Gate Limit | Verdict |
| :--- | ---: | ---: | :---: |
| Silence rejection (`2 s` silent WAV) | **`true`** (`silero-vad`) | `true` | **`PASS`** |
| STT word overlap | **`1.00`** (`0.88–1.00`) | — | **`PASS`** |
| STT / TTS real-time factor | **`0.23`** / **`0.10`** | `< 1.0` | **`PASS`** |
| Peak combined RSS (LLM + Voice) | **`2.70 GiB`** | `<= 7.52 GB` | **`PASS`** |
| First audio (LLM→audio / E2E) | `1,715.7 ms` / `2,724.5 ms` | `<= 1,000 ms` | **`MISS`** |

---

## 3. New CLI & Gateway Surface

- **CLI:**
  - `nadia vision archive --session demo --turns "..."`
  - `nadia vision ocr --page-id <id>`
  - `nadia vision recall "query" --run-ocr`
  - `nadia voice setup` · `nadia voice transcribe file.wav` · `nadia voice speak "Hello" --play` · `nadia voice turn file.wav --url http://127.0.0.1:8080 --play`
- **Gateway Endpoints:**
  - `POST /nadia/archive/render`, `POST /nadia/ocr`, `GET /nadia/recall?run_ocr=true`, `POST /v1/chat/completions` (`optical_ocr=true`)
  - `POST /nadia/voice/transcribe`, `POST /nadia/voice/synthesize`, `POST /nadia/voice/turn`
- **ADR Added:** [0007 — Phase 4 Zero-Residency OCR & CPU Voice](decisions/0007-phase4-zero-residency-ocr-and-cpu-voice.md).

## 4. Post-Release Everyday Assistant & Hardware-Tiered Voice Upgrade

- **Default Assistant Prompt, Built-In Tools & Smart Auto Web Search:** Added `nadia.tools.assistant_tools` (Open-Meteo live weather, local/world date & time, AST-safe calculator & unit converter, persistent notes/reminders/timers, device status), `nadia.tools.assistant_prompt` (`build_nadia_system_prompt`, `should_auto_web_search`), Wikipedia extract enrichment in `web_search.py`, and `web_search_mode="auto"` by default for `<= 4B` models in `nadia serve`. All 8 live E2E queries on `qwen3.5-2b-mtp-q4` succeeded (`snapdragon_x_plus_assistant_e2e.json`).
- **Hardware-Tiered Voice (`4gb` Default Unchanged):** Added `select_voice_profile()`, `SherpaOnnxTts` (Piper VITS + Kokoro-82M INT8 `24 kHz`), `WarmSttWorker`, `StreamingAudioPlayer`, and mic gain normalization while keeping `moonshine-tiny` + `piper-lessac` as the default for `4gb` machines (`snapdragon_x_plus_voice_upgrade.json`).
- **Compression & Optical OCR vs Raw `llama.cpp` vs Ollama:** Re-ran full 12-prompt quality + 10-fact recall (`snapdragon_x_plus_compression_ocr_quality.json`): NADIA `q4_0 + NKV3` achieved **`12/12` quality, `10/10` recall, `46.32 tok/s`, `1.798 GiB`** (vs `2/12` / `0/10` on raw `llama.cpp` & Ollama defaults which leave Qwen3.5 thinking ON); Optical OCR caught and fixed a silent `page_id` collision bug in `nadia-vision`, lifting recall from `1/10` → **`10/10` (`5.2 KB`/page, `33.9 ms`, `52.19 MB` transient RAM, `0.26 MB` leak)**.
- **Refactored Orchestrator:** Split `server/app.py` into `routes_sessions.py` + `routes_multimodal.py` + core `app.py`, and split `cli.py` into `cli_vision.py`, `cli_voice.py`, and `cli_tools.py`.

- **Latest Re-Run (Gate 5, Gate 6A `4gb`, Gate 6B `16gb` Warm, Early Clause TTS — [snapdragon_x_plus_phase4.json](benchmarks/results/snapdragon_x_plus_phase4.json)):**
  - **Gate 5 (`PASS`):** `10/10` OCR recall, **`llm_qa=PASS` (`KYOTO-42`)**, `50.3 MB` transient RAM, `0.2 MB` leak, `36.8 ms`/page.
  - **Gate 6A (`4gb` transient, `moonshine-tiny` + `piper-lessac`):** `silence_rejected=True`, `0.88` overlap, `stt_rtf = 0.219`, `tts_rtf = 0.106`, `2.74 GiB` peak RSS, **`llm_to_audio = 910 ms` best / `1,290 ms` med** (`e2e = 2,254 ms` med).
  - **Gate 6B (`16gb` warm, `parakeet-tdt-0.6b-v3` + `kokoro-onnx` `24 kHz`):** **`1.00` overlap**, **`stt_rtf = 0.029` (`34.5×` RT)**, **`tts_rtf = 0.198` (`5.1×` RT, `0` OOV)**, `5.70 GiB` peak RSS, `llm_to_audio = 1,088 ms` best / `1,945 ms` med (`e2e = 1,264 ms` best / `2,042 ms` med).
- **Guardrailed General Tool Runtime & 12-Model Sweep ([snapdragon_x_plus_all_models_latest.json](benchmarks/results/snapdragon_x_plus_all_models_latest.json)):** Added path/SSRF sandboxes, `tool_audit.jsonl`, model-callable `<tool_call>` loop, SSE `passthrough` fix, QNN legacy `HTTP 422` guard, and Gemma 4 `enable_thinking: false` fix (**7 models hit `4/4` assistant + native `<tool_call>`**, incl. **`gemma-4-e2b` & `gemma-4-e4b` jumping from `1/4–2/4` → `4/4` and `10/12` → `11/12`!**). See [QUALITY.md](benchmarks/QUALITY.md).
- **`nadia-vision` vs Raw `llama.cpp` vs Ollama ([snapdragon_x_plus_vision_compare.json](benchmarks/results/snapdragon_x_plus_vision_compare.json)):** On identical non-thinking `Llama-3.2-3B-Instruct-Q4_K_M` weights across a `6,400`-token 10-page archive (`> 4,096` ctx) with **zero codes in index metadata**, **`nadia-vision` (`-c 4096`) scored `10/10` (`3/3` early pages, `2.293 GiB` RSS, `16.67 s` total, `0.0 MB` retained OCR RAM)** — beating Raw `llama.cpp` `4K` (`5/10`, `4.29 GiB`, `32.76 s`), Raw `llama.cpp` `8K` (`9/10`, `4.73 GiB`, `81.51 s`), Ollama `4K` (`5/10` after HTTP 400, `2.45 GiB`, `121.82 s`), and Ollama `8K` (`9/10`, `2.89 GiB`, `247.49 s`). See [layer5_vision.md](benchmarks/layers/layer5_vision.md).
- **Project-Wide Refactor & Simplification:** Extracted `benchmarks/_common.py` (removing duplicated helpers across 6 scripts), deleted unused `extensions/cluster.py` & `forge.py` stubs and 13 stale `_*.wav` probe files (`7.6 MB`), and split oversized `NADIA` modules (`cli.py` `1,285 → 606` lines via `cli_models.py` + `cli_ops.py`; `server/app.py` via `server/chat_proxy.py`; `tools/assistant_tools.py` via `personal_tools.py` + `web_tools.py`; `tools/guardrails.py` via `sandbox_tools.py`) — all **107 tests** (`66` `NADIA` + `41` across 6 standalone layer repos) pass with `0` lint errors.

## 5. Status & Remaining Open Items
- **Phase 4.5 — Interactive Companion UI:** **`PASSED`** — See [PHASE4_5_REPORT.md](PHASE4_5_REPORT.md) (`+6.14 MB` UI overhead, 6 synced mascot states, **Mochi** & **Latte**, custom pack hot-load, 8-model UI impact benchmark).
- **Closed in `v0.4.0`:**
  - **Gate 6A (`4gb` default) `PASSED`:** Word-boundary early first-phrase streaming dropped median `llm_to_first_audio` from `1,290 ms` → **`953.9 ms`** (`863.5 ms` best, **`<= 1,000 ms`!**) with `1.00` overlap.
  - **Cross-platform `onnx-ppocr` backend `PASSED`:** Pure `onnxruntime + pillow + numpy` PP-OCRv5 mobile recognizer (`nadia vision setup`) hit **`10/10` recall, `111.5 MB` peak transient RAM, `0.3 MB` leak, `330.2 ms`/page**.
- **Remaining open Phase 4 items:**
  - **Gate 6B (`16gb` `kokoro-onnx`) latency & RT (`PASSED`):** Post-Track-0 early clause streaming + ORT tuning + producer queue dropped median `llm_to_first_audio` from `1,644.6 ms` → **`759.5 ms`** (`736.2 ms` best, **`899.5 ms` med E2E, `5/5 < 1.0 s`**). Re-run peak RSS check (`5.84 GiB` vs. `5.03 GB` free-RAM snapshot) on a fresh boot with `>= 8 GB` free RAM.
  - **Physical `4 GB` Linux host validation:** Gates 5 & 6 are hardware-validated on Windows 11 ARM64 (`15.60 GiB`), not yet on a physical `4 GB` Linux machine.
