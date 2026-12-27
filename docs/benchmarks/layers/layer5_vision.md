# Layer 5 Benchmark Profile — `nadia-vision`

- **Standalone Repo**: [nadia-vision](https://github.com/betosalvestrini/nadia-vision)
- **Responsibility**: Zero-residency `OpticalMemoryIndex` disk store, `ConversationPageRenderer` PNG archiver, transient `SubprocessOcrWorker` (`winrt` / `tesseract` auto-select), `recall_archived_context` tool schema, and Gate 5 evaluator.
- **Raw Data Snapshots**: [results/layers/layer5_vision.json](../results/layers/layer5_vision.json) · [results/snapdragon_x_plus_vision_compare.json](../results/snapdragon_x_plus_vision_compare.json)
- **Re-Run Commands**: `python benchmarks/run_layer_baselines.py` · `python benchmarks/run_vision_compare.py`

## 1. Phase-over-Phase Progression (Index Retrieval & Live PNG OCR)

| Metric | Phase 1 | Phase 1.5 | Phase 2 Baseline | Phase 4 Live OCR (Latest) |
| :--- | :--- | ---: | ---: | :--- |
| `recall@3` (15 answerable) / Live OCR | *(standalone demo only)* | `1.000` | **`1.000`** | **`10/10` (`100%`)** PNG OCR & QA *(blank summaries)* |
| `precision@3` | — | `0.682` | **`0.714`** | Exact-token ranking ahead of substring matches |
| `abstention_accuracy` (5 unanswerable) | — | `1.000` | **`1.000`** | `1.000` |
| Median lookup / OCR latency | — | `0.12 ms` | **`0.11 ms`** | **`33.9–38.1 ms`/page**, **`51.4–52.2 MB` peak**, **`0.0–0.26 MB` leak** |

## 2. Fair Cross-Tool Long-Memory Recall: `nadia-vision` vs Raw `llama.cpp` vs Ollama

- **Model**: `Llama-3.2-3B-Instruct-Q4_K_M.gguf` (`1.88 GiB`, **non-thinking** model — zero thinking-token skew!)
- **Workload**: 10 engineering subsystem log pages (**`6,400` tokens total**, exceeding standard `-c 4096`), 10 exact alphanumeric codes (`pages 1–3` oldest, `4–7` mid, `8–10` newest).
- **Integrity**: For `nadia_vision_ctx4096`, index `summary` fields contain **zero** authorization codes — `SubprocessOcrWorker` reads every code live from PNG pixels.

| Stack / Configuration | Recall (`10Q`) | Early (`p1–p3`) | Steady RSS | Cold Prefill (`p1`) | Median / Total (`10Q`) | Notes |
| :--- | :---: | :---: | ---: | ---: | ---: | :--- |
| Raw `llama.cpp` (`f16`, `-c 4096`) | `5/10` | `0/3` | `4.287 GiB` | `25.93 s` | **`0.78 s`** / `32.76 s` | Tail-truncated to `3,459` tok (oldest 5 pages lost) |
| Raw `llama.cpp` (`f16`, `-c 8192`) | `9/10` | `2/3` | `4.725 GiB` | `68.99 s` | `1.42 s` / `81.51 s` | `page_02` typo (`BORERAL-209`); `+448.5 MiB` RSS vs 4K |
| Ollama `0.40.26` (`num_ctx=4096`) | `5/10` | `0/3` | `2.448 GiB` | `109.33 s` | `1.46 s` / `121.82 s` | HTTP 400 on `6,456` tok; retried tail-truncated `3,470` tok |
| Ollama `0.40.26` (`num_ctx=8192`) | `9/10` | `2/3` | `2.886 GiB` | `224.58 s` | `2.57 s` / `247.49 s` | `page_02` typo (`BORERAL-209`); `+448.5 MiB` RSS vs 4K |
| **`nadia-vision` (`-c 4096` + `q8_0 -fa on -np 1 --no-repack`)** | **`10/10`** | **`3/3`** | **`2.293 GiB`** | **`1.38 s`** | `1.68 s` / **`16.67 s`** | **`10/10` live PNG OCR**, **`0.0 MB` retained OCR RAM** |

> **Methodology note:** An initial `nadia_vision_ctx4096` probe mistakenly ran `-ctk q4_0 -ctv q4_0` *without* `-fa on -np 1 --no-repack`, inflating RSS to `4.021 GiB` and causing `7/10` QA even though OCR was `10/10`. Switching to N.A.D.I.A.'s real production defaults (`-t 6 -fa on -ctk q8_0 -ctv q8_0 -np 1 --no-repack`) restored **`10/10` QA**, **`2.293 GiB` steady RSS**, and **`16.67 s` total wall time** (`2.0×` faster than Raw `4K`, **`4.9×` faster than Raw `8K`**, **`14.8×` faster than Ollama `8K`**!).

## 3. OCR Residency Trade-Off: Subprocess Zero-Residency vs Persistent In-Process

Both modes execute the same offline Windows `Windows.Media.Ocr` (`winrt`) engine across all 10 PNGs (*`tesseract` is not installed on this host, and `pyclipper`/PaddleOCR lack `win_arm64` wheels*):

| Mode | Exact OCR | OCR Latency / Page (med) | 10-Page Wall Time | Peak Child / Proc RAM | **Permanently Retained Parent RAM** | Gate 5 |
| :--- | :---: | ---: | ---: | ---: | ---: | :---: |
| **`nadia-vision` Subprocess (`SubprocessOcrWorker`)** | **`10/10`** | `38.09 ms` | `2,832.2 ms` *(incl. 10 spawns)* | `51.43 MB` *(transient)* | **`0.0 MB`** *(`0.64 MB` max/call)* | **`PASS`** |
| Persistent In-Process (`winrt` kept loaded) | `10/10` | **`12.21 ms`** | **`183.3 ms`** | `49.19 MB` | **`+13.42 MB`** *(stays resident after `gc` + idle)* | — |

**Honest trade-off:** Keeping `winrt` in-process saves ~`265 ms` per recall call in Python/WinRT startup overhead, **at the cost of permanently keeping `13.42 MB` resident** (and far more with heavier OCR backends like PaddleOCR/EasyOCR). On `4–8 GB` machines, `nadia-vision` spawns a transient subprocess so idle memory stays flat at **`0.0 MB`**.

## 4. Storage & KV Cache Footprint (`6,400` Tokens, `Llama-3.2-3B`)

| Representation | Size | Notes |
| :--- | ---: | :--- |
| Plaintext UTF-8 log archive | `27.58 KB` | Raw text on disk |
| Archived PNG pages (`10` PNGs) | **`149.17 KB`** (`14.92 KB`/page) | Zero RAM residency on disk |
| Theoretical `q4_0` KV cache (`6,400` tok) | `196.88 MiB` | Live RAM while loaded |
| Theoretical `f16` KV cache (`6,400` tok) | **`700.00 MiB`** | **`4,805.3×` larger than PNG disk archive!** |
| Measured `8K − 4K` RSS delta (`raw_llamacpp` / `ollama`) | **`+448.5 MiB` / `+448.5 MiB`** | Matches exact theoretical `448.0 MiB` (`+4,096` tok `f16`) |

*Back to [Six-Layer Baselines](../LAYER_BASELINES.md) · [Raw Data Catalog](../results/README.md).*
