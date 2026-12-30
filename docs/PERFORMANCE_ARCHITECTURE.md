# Where N.A.D.I.A.'s Performance Gains Come From

On the reference **Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` RAM, Windows 11 ARM64)** host, N.A.D.I.A. measured:
- **`+34.6%` to `+72.0%` faster decode** than **Ollama `0.40.26`** across `11/11` tested GGUF models
- **`+108.1%` to `+272.2%` faster decode (`2.1×–3.7×`)** than **Raw `llama.cpp` default flags** across `13/13` GGUF models
- **Up to `-3.48 GiB` lower peak RSS** than Raw `llama.cpp` on compact/mid-tier models

Raw benchmark data lives in [docs/benchmarks/v071_all_models.md](benchmarks/v071_all_models.md) and [snapdragon_x_plus_v071_full_comparison.json](benchmarks/results/snapdragon_x_plus_v071_full_comparison.json).

> **Short answer:** N.A.D.I.A. does **not** use magic compiler tricks or hidden cloud APIs. Its speed and memory wins come from **eight concrete systems optimizations** that match the runtime, KV cache, prompt, and sidecars to the exact hardware memory ceiling.

```mermaid
flowchart TD
    Req["User Turn (Chat / Voice / UI)"]
    GW["Gateway Optimizations<br/>• Hot/Cold lazy tools (90% smaller prompt)<br/>• Smart auto-search gating (-45–53% TTFT)<br/>• Threaded search & 15s/600s TTL caches<br/>• enable_thinking: false toggle"]
    Plan["Deployment Planner (nadia-profiler + nadia-memory)<br/>• -np 1 single slot & -fa on Flash Attention<br/>• Bandwidth-matched threads (-t <= 6)<br/>• Adaptive --no-repack & mmap residency<br/>• Optimal ctx (4K–1M) & q4_0 KV (f16 OLMoE guard)"]
    Eng["Native Runtime (nadia-compute)<br/>• MoE hot-expert residency (--cpu-moe + ClassLruTracker)<br/>• Zero-RAM ngram-mod speculation (code)<br/>• NKV1/NKV3 (zstd) KV session persistence (7.28×)"]
    Side["Zero-Residency Sidecars<br/>• nadia-vision transient OCR (0 MB idle)<br/>• nadia-voice Silero VAD + early-phrase TTS"]

    Req --> GW --> Plan --> Eng
    GW -. on demand .-> Side
```

---

## 1. Single-Slot Serving & Flash Attention (`-np 1`, `-fa on`)
- **What Raw `llama.cpp` does:** allocates multiple parallel KV-cache slots by default (`-np 4`) and does not guarantee Flash Attention is active for quantized KV caches.
- **What N.A.D.I.A. does:** configures `-np 1` (single-user edge default) and `-fa on` inside `IkLlamaAdapter` (`nadia-compute`).
- **Why it helps:** eliminates `3/4` of idle KV buffer overhead and cuts attention bandwidth on long contexts (`32K–131K`).

## 2. Memory-Bandwidth-Matched Thread Capping (`-t <= 6`)
- **Why more threads can be slower:** LLM token generation is **memory-bandwidth bound**, not compute bound. Saturating all 8 cores on a unified-RAM laptop causes cache contention and thread-sync overhead without adding memory bandwidth.
- **What N.A.D.I.A. does:** caps default CPU decode threads to the measured sweet spot (`<= 6` on the 8-core Snapdragon X Plus) in `src/nadia/deploy/planner.py`.

## 3. Hardware & Model-Aware KV Cache Quantization (`q4_0` KV + Optimal Context)
- **Where:** `compute_optimal_context()` in [src/nadia/catalog/recommender.py](../src/nadia/catalog/recommender.py) and empirical sweeps via `nadia bench-ctx` ([src/nadia/bench/context_bench.py](../src/nadia/bench/context_bench.py)).
- **How it works:**
  - Uses **`q4_0` KV cache** (`~0.28×` the memory of `f16` KV!) alongside Flash Attention so models scale far beyond `4K` without blowing RAM.
  - Preserves model-specific invariants (e.g., **`olmoe-1b-7b-q4`** stays at `f16` KV and `4K` native max to prevent repetition loops).
  - Measured live on `15.6 GiB` RAM ([phase5_context_scaling.md](benchmarks/phase5_context_scaling.md)): **`gemma-4-e2b`** scaled from `4K → 128K` with **only `+211 MB` extra RSS** and **`46.30 tok/s`**.
  - On `32 GB / 64 GB+` workstations and `24 GB+` dGPUs, context automatically scales up to **`1,048,576` (`1M`) tokens** for 1M-native models.

## 4. Adaptive Weight Repacking (`--no-repack`) & `mmap` Residency (`nadia-memory`)
- **What Raw `llama.cpp` does:** eagerly repacks weights in RAM (`repack`), doubling memory footprint during load (`2.0×–2.5×` disk size).
- **What N.A.D.I.A. does:** passes `--no-repack` automatically whenever `disk_gb > 1.25` and `disk_gb * 2.5 > available_ram_gb`, keeping the model mapped directly from disk via `mmap`.
- **Measured gain:** on `llama-3.2-3b-q4` (`3B`), `--no-repack` saved **`1.87 GiB` peak RSS** (`4.146 → 2.275 GiB`) and cut load time (`2.31 → 1.58 s`) with flat decode speed (`34.54 → 34.96 tok/s`). In the `v0.7.1-opt` comparison, **`qwen3.5-2b-mtp-q4`** used **`-3.48 GiB` less RAM** than Raw `llama.cpp`.

## 5. MoE Hot-Expert Residency (`--cpu-moe` + `ClassLruTracker`)
- **Where:** `nadia-memory` (`ClassLruTracker`) and `src/nadia/deploy/planner.py`.
- **Why big MoE models fly:** a sparse MoE like `qwen3-30b-a3b-q2` has `30.5B` total parameters but only activates **`3.3B` per token**. Keeping the hot expert layers resident in RAM avoids repeated SSD page faults.
- **Measured gain:** **`27.54 tok/s`** vs. Raw `llama.cpp`'s **`7.40 tok/s`** (**`+272.2%` / `3.7×` faster!**) and **`17.80`** vs. **`6.58 tok/s`** on `gemma-4-26b-a4b-q2` (**`+170.5%`**).

## 6. Zero-RAM Speculative Decoding & KV Session Persistence (`nadia-memory`)
- **Speculation (`ngram-mod`):** reuses matching token sequences already in the prompt/output without loading a second draft model into RAM — **`1.29×` median / `1.61×` peak** speedup on `3B` coding (`115/115` tokens accepted).
- **KV Session Store (`NKV1`/`NKV3`):** persists quantized KV slots compressed with `zstd` (`zlib` fallback) — **`7.28×` real compression**, **`-49.0%` disk** (`q4_0`), and **`8.38×` faster query resume** (`5.30×` incl. restore).

## 7. Gateway & UI Optimizations (`v0.7.1-opt`)
- **Hot/Cold Lazy Tool Lifecycle** ([src/nadia/tools/lifecycle.py](../src/nadia/tools/lifecycle.py)): keeps only `4` core HOT tools in the system prompt and promotes COLD tools (calendar, recipes, budget, Home Assistant, service connectors) **only when query keywords match** — **`90.0%` smaller idle prompt** and **`0` leaked COLD tools** (`cold_loaded_after_unload == 0` across all 10 GGUF models).
- **Smart Auto Web-Search Gating** ([src/nadia/tools/assistant_prompt.py](../src/nadia/tools/assistant_prompt.py)): skips live DuckDuckGo searches on timeless conceptual/creative prompts (`"Explain ..."`, `"Write ..."`, `"Refactor ..."`), keeping search active for current-events/factual/entity queries.
- **Non-Blocking Async & TTL Caches** ([src/nadia/server/app.py](../src/nadia/server/app.py), [src/nadia/server/routes_ui.py](../src/nadia/server/routes_ui.py)): runs `search_web_live()` in a worker thread (`anyio.to_thread.run_sync`), caches `calendar_next` for `15s`, and caches weather for `600s` so `4s` Full UI polling never stalls token streaming.
- **Thinking Toggle (`enable_thinking: false`):** prevents reasoning models like `Gemma 4 E2B/E4B` from burning CPU tokens on hidden thought monologues (lifted tool calling from `1/4–2/4` → **`5/5`**).
- **Measured impact (`v0.7.1-opt`):** cut Full UI TTFT by **`45–53%`** and boosted `llama-3.2-3b-q4` Lite UI from `16.12 → 27.77 tok/s` (`+72%`) and `qwen3.5-2b-mtp-q4` Lite UI from `31.62 → 47.58 tok/s` (`+50%`).

## 8. Zero-Residency Multimodal Sidecars (`nadia-vision` & `nadia-voice`)
- **Optical Memory (`nadia-vision`):** archives old chat turns as tiny `5–9 KB` PNGs instead of stuffing the KV cache. OCR runs in a **transient subprocess** (`winrt` `36 ms`/page, `onnx-ppocr` `330 ms`/page) that exits immediately — **`0 MB` idle RAM**, **`0.1–0.3 MB` leak**.
- **Voice I/O (`nadia-voice`):** `silero-vad` skips silence before invoking STT, and sentence/word-boundary early TTS begins playback on the first phrase (`953.9 ms` median LLM→audio on `4 GB` tier).

---

## Honest Trade-Offs (Nothing Hidden)

| Optimization | Benefit | Honest Cost / Caveat |
| :--- | :--- | :--- |
| **`--no-repack`** | Saves `1.87–3.48 GiB` RAM, faster load | Slower prompt prefill (`-61% pp` on `3B` cold uncached prompts) |
| **`q4_0` KV cache** | `4×` smaller KV, unlocks `32K–1M` ctx | `qwen2.5-1.5b-q4` loops under `q4_0` KV (pass `--kv-quant q8_0` or use `qwen3.5-2b-mtp-q4`) |
| **`32K–131K` auto-ctx vs. Ollama `4K`** | Huge working memory without manual flags | Higher base RSS than Ollama's `4K` default on `1B–3B` models (on `qwen3-8b-q4`, N.A.D.I.A. still uses `-0.17 GiB` less RAM) |
| **MoE hot-expert residency** | **`2.7×–3.7×` faster** than Raw `llama.cpp` | Uses `+4.9–5.5 GiB` more RAM than raw `llama.cpp`'s cold-paged baseline |
| **Full UI (`4s` polling) vs. Headless** | Live widgets, calendar, tools, voice | Minor CPU sharing during uncached prompts; **Lite vs. Full** perform nearly identically |

## Post-`v0.7.2` Cross-Layer & Small-Model Optimizations (Measured on Snapdragon X Plus, 15.6 GB)

All 6 standalone layers and the main `NADIA` orchestrator were profiled and tuned for faster startup, lower per-turn overhead, and snappier `1B–4B` inference:

| Optimization | Layer / Component | Before | After (Measured) | Gain |
| :--- | :--- | :---: | :---: | :---: |
| **One-shot batched Windows CIM/PnP probe** | `nadia-profiler` (`probe_hardware`) | `6,627.3 ms` | **`3,206.3 ms`** | **`2.07×` faster cold** |
| **In-process TTL probe cache** | `nadia-profiler` (`probe_hardware_cached`) | `6,627.3 ms` | **`0.011 ms`** | **Instant warm reuse** |
| **Cached `models.yaml` + `mtime_ns` custom catalog** | `NADIA` (`load_catalog`) | `44.3 ms` | **`0.030 ms`** | **`1,477×` faster warm** |
| **Adaptive compact system prompt** | `NADIA` (`build_nadia_system_prompt`) | `2,647 chars` | **`745 chars`** | **`71.9%` smaller** |
| **Compact prompt live TTFT (`llama-3.2-1b-q4`)** | `NADIA` + `llama.cpp` | `2,324.6 ms` | **`668.3 ms`** | **`3.48×` faster TTFT** |
| **Turn-2 `--cache-reuse 256` TTFT (`llama-3.2-1b-q4`)** | `nadia-compute` (`IkLlamaAdapter`) | `2,324.6 ms` | **`292.6 ms`** | **`7.94×` faster TTFT** |
| **Tighter `kokoro-onnx` early clause + ORT tuning + producer queue** | `nadia-voice` (`SherpaOnnxTts`) | `1,644.6 ms` med | **`587.5 ms` (`af_heart`) / `594.0 ms` (`am_michael`)** | **`2.80×` faster** (`< 1.0 s`!) |
| **Zero-regex fast path for short everyday prompts** | `nadia-router` (`classify_prompt_task`) | regex scan | direct return | Zero regex overhead |
| **Cached `psutil.Process` handle + `4gb` `-ub 256`** | `nadia-memory` (`ClassLruTracker` / `plan_residency`) | reopened handle/poll | cached handle | Lower poll overhead |
| **`mtime_ns` cache + atomic `.tmp` save** | `nadia-vision` (`OpticalMemoryIndex`) | full JSON parse/turn | single `stat()` | Lower per-turn I/O |

### Live Verification Snapshot (Snapdragon X Plus, 15.6 GB RAM)
- **Phase 6A (2 concurrent models live):** `llama-3.2-1b-q4` (`general`, boot `2,045 ms`) + `qwen2.5-1.5b-q4` (`coding`, boot `2,583 ms`), combined RSS **`2,366.4 MB`**, `"model": "auto"` routed general → `llama-3.2-1b-q4` and coding → `qwen2.5-1.5b-q4` via `X-NADIA-Slot-Model` / `X-NADIA-Slot-Role`; unload cleanly freed the coding slot.
- **Phase 6B (peer auth live):** `GET /nadia/peer/info` returned `401` unauthenticated and `200` with valid `X-NADIA-Peer-Token`.
- **Phase 6C (forge binaries live):** `llama-imatrix.exe` and `llama-quantize.exe` resolved under `~/.nadia/bin/ik_llama/`.
- **Gate 6B (`kokoro-onnx` streaming, warm `llama-3.2-1b-q4` replies):** `af_heart` **`587.5 ms` med** (`RTF=0.289`) and `am_michael` **`594.0 ms` med** (`RTF=0.260`). *(Text-to-audio streaming check; full mic/STT+LLM+TTS `benchmarks/run_phase4.py` remains separate.)*

## Pre-Phase 8 UI `tok/s`, Zero-Copy SSE & Invariant KV Prefix Cache (`v0.8.0`)

- **Pause polling while streaming + single endpoint (`app.js`, `routes_ui.py`):** `pollWidgets()` skips polling while `state.busy === true`, merges `/nadia/telemetry` into `GET /nadia/ui/widgets` (cutting HTTP/`psutil` calls in half), and caches `ui_prefs.json` & `assistant_state.json` by `(mtime_ns, st_size)` for zero disk I/O between edits.
- **Low-bandwidth mascot canvas (`mascot.js`):** skips hidden mirrors (`offsetParent === null`) and `document.hidden`; replaces permanent 60 Hz `requestAnimationFrame` with paced `setTimeout` (`3–4 FPS`, accelerating to `80 ms` only during live lip-sync).
- **`rAF`-coalesced streaming DOM (`app.js`):** batches SSE token deltas and `scrollTop` reads/writes once per animation frame instead of forcing synchronous reflow on every token.
- **Zero-copy SSE passthrough & tool-call bypass (`chat_proxy.py`, `app.py`):** streams raw byte chunks (`aiter_bytes()`) once non-`<tool_call` output begins, skips `<tool_call>` buffering on pure conceptual/coding or already-handled tool turns, and retries once in plain text if a `1B` model emits an empty/malformed `<tool_call>`.
- **Invariant static system prompt prefix (`assistant_prompt.py`):** keeps `build_nadia_prompt_parts()` static prefix identical across turns and injects dynamic hints/context before the last user turn even on Turn 1:
  - **`llama-3.2-1b-q4` (`web_search="off"`, `cache_prompt=True`):** Turn 1 `655.5 ms` → **Turn 2 `246.2 ms` (`-62.4%`, `2.66×` faster)**!
  - **`gemma-4-e2b` (`web_search="off"`, `cache_prompt=True`):** Turn 1 `677.8 ms` → **Turn 2 `396.0 ms` (`-41.6%`, `1.71×` faster)**!
- **Small-model & NPU streaming fixes (`models.yaml`, `recommender.py`, `chat_proxy.py`):** `deepseek-r1-1.5b-q4` (`supports_thinking_toggle: true` + `q8_0` KV) and `qwen2.5-1.5b-q4` (`q8_0` KV) both jumped from **`0/5 → 5/5` QA**; single-thread queued QNN streaming cured `qwen2.5-1.5b-qnn` (`incomplete chunked read` → **`64.73 / 62.51 / 62.41 tok/s`, `4/5` QA**).
- **Full `v0.8.0` sweep vs. `v0.7.2`:** Full UI improved **`+7.4%` to `+176.1%`** across all 13 GGUFs (`gemma-4-e2b` `31.8 → 43.3 tok/s`, `llama-3.2-1b-q4` `62.8 → 81.8 tok/s`, `olmoe-1b-7b-q4` `52.3 → 67.4 tok/s`, `qwen3-30b-a3b-q2` `10.6 → 29.3 tok/s`). See [v080_all_models.md](benchmarks/v080_all_models.md).

## `v1.0.0` Zero-Overhead Verification (Phases 8–15)

Phases 8–15 keep all new capabilities (`SQLite FTS5` RAG, MCP client/server, `~1–2 KB` persona agents, guided Docker Compose ops, outbound PII redactor, `NKV3` hibernate, FIM `/v1/completions`, `.nadia-pack`, and A/B `eval`) **lazy-loaded or stdlib-backed with zero resident ML models**. Re-measuring the full 14-model sweep in [v100_all_models.md](benchmarks/v100_all_models.md) confirmed **`14/14` OK**, **`cold_loaded_after_unload == 0` on all 14**, **`11/14` Full UI faster than `v0.8.0` (`+1.1%` to `+10.1%`)**, and **Full UI TTFT `-32.0%` to `-54.6%` faster** across 11 models (e.g., `olmoe-1b-7b-q4` **`92.31 / 71.04 / 74.24 tok/s`**, `llama-3.2-1b-q4` **`86.01 / 67.53 / 86.17 tok/s`**, `gemma-4-e2b` **`44.02 / 41.81 / 42.09 tok/s`**, `440.7 ms` Full UI TTFT).

## `v1.2.0` Adaptive Learning, `a2ui/v1`, Web Cache, Offline Handbook & `--serve-only`

Phases 16–17 preserve **`0 MB` idle overhead**: empty `learned_memory.sqlite3` stores are skipped via a single `is_file()` check before opening SQLite, the Hot web cache holds at most `32` items in memory (`Cold` FTS5 capped at `20 MiB`), the Offline Handbook only loads on self-help queries, and `--serve-only` omits `/ui` routes and widget polling completely. Full 14-model sweep in [v120_all_models.md](benchmarks/v120_all_models.md): **`14/14` OK, `67/70` (`95.7%`) live QA (new record)**, `13/13` GGUFs **`+112.4%` to `+347.3%`** vs. raw `llama.cpp`, `cold_loaded_after_unload == 0` on all 14. In the dedicated **`--serve-only` vs. Full UI** 14-model run ([snapdragon_x_plus_v120_serve_only_compare.json](benchmarks/results/snapdragon_x_plus_v120_serve_only_compare.json)), `--serve-only` cut gateway RSS on **`14/14` models (`-3.27 MB` med, `-16.47 MB` max)** at parity decode speed (`+0.15%` med `tok/s` Δ) while freeing the entire **`~774 MB`** local browser tree on offloaded headless hosts.
