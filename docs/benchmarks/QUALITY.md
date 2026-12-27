# N.A.D.I.A. Quality & Optimization-Regression Benchmarks (`1B` → `30.5B`)

- **Host**: Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` total RAM, Windows 11 ARM64, Balanced power scheme)
- **Suite**: [src/nadia/bench/quality.py](../../src/nadia/bench/quality.py) — **12 deterministic prompts across 7 categories** (`instruction_following`, `factual_recall`, `math_reasoning`, `python_code_exec` executed via `subprocess`, strict `structured_json`, `multilingual`, `abstention`), **`temperature=0.0`**, **`max_tokens=256`**, plus automatic **`is_degenerate_loop()`** detector.
- **Raw JSONs (Schema v1.0)**: [snapdragon_x_plus_quality_sweep.json](results/snapdragon_x_plus_quality_sweep.json) · [snapdragon_x_plus_gemma_quality.json](results/snapdragon_x_plus_gemma_quality.json) · Scripts: [run_quality_sweep.py](../../benchmarks/run_quality_sweep.py) & [run_gemma_quality.py](../../benchmarks/run_gemma_quality.py)

## 1. Full Size Ladder (`1B` → `30.5B`, All 12 Local Models)

| Model (`Disk Size`) | Config | Score | Loops | Median `tok/s` | Peak RSS | Verdict |
| :--- | :--- | :---: | :---: | ---: | ---: | :--- |
| **`llama-3.2-1b-q4`** (`0.75 GiB`) | `nadia_q8_norepack` | **`10/12`** | `0` | **`91.29`** | **`0.903 GiB`** | **Great ultra-tiny option** (quoted primes as strings, missed abstention) |
| **`qwen2.5-1.5b-q4`** (`1.04 GiB`) | `nadia_q8_norepack` | **`11/12`** | `0` | **`71.69`** | **`1.054 GiB`** | **Best `< 1.1 GiB` CPU model** (only 24w vs 18w limit) |
| **`qwen2.5-1.5b-qnn`** (`1.40 GiB`) | `hexagon_npu` (QNN HTP) | **`8/12`** | `0` | `58.93` | `1.955 GiB` | **Usable for chat/facts/search**; INT4 NPU missed both code tests |
| **`bitnet-b1.58-2b4t-tq2`** (`1.12 GiB`) | `nadia_q8_norepack` | **`0/12`** | **`10`** | `58.53` | `1.402 GiB` | **BLOCKED in `models.yaml`** — `ik_llama` fallback removed (needs native `bitnet` `i2_s`) |
| **`qwen3.5-2b-mtp-q4`** (`1.24 GiB`) | `nadia_q8_norepack` | **`12/12`** | **`0`** | **`51.55`** | **`1.795 GiB`** | **Best efficiency sweet spot (`100%` pass at `< 1.8 GiB`!)** |
| **`llama-3.2-3b-q4`** (`1.88 GiB`) | `nadia_q8_norepack` | **`12/12`** | **`0`** | `39.59` | `2.169 GiB` | **Best all-around default (`100%` pass!)** |
| **`gemma-4-e2b`** (`2.89 GiB`, 4.5B/2.3B PLE) | `nadia_q8_norepack` | **`10/12`** | **`0`** | **`45.34`** | **`1.576 GiB`** | **10/10 on facts/math/code/JSON/ES/abstain** (verbose/bullet style only!) |
| **`gemma-4-e4b`** (`4.64 GiB`, 8B/4.5B PLE) | `nadia_q8_norepack` | **`10/12`** | **`0`** | `26.06` | **`3.072 GiB`** | **10/10 on facts/math/code/JSON/ES/abstain** (verbose/bullet style only!) |
| **`olmoe-1b-7b-q4`** (`3.92 GiB`, 6.9B/1.3B MoE) | `nadia_p3_f16_kv_ub256` | **`11/12`** | `1` | **`92.02`** | `4.341 GiB` | **Defaulted to `f16` KV in `models.yaml`** (`11/12` vs `10/12` `q8_0`) |
| **`qwen3-8b-q4`** (`4.68 GiB`) | `nadia_q8_norepack` | **`12/12`** | **`0`** | `17.39` | `4.665 GiB` | **Strong dense 8B (`100%` pass!)** |
| **`gemma-4-26b-a4b-q2`** (`9.82 GiB`, 25.2B/3.8B MoE) | `nadia_p3_sata_ub256` | **`11/12`** | `1` | `20.68` | `9.331 GiB` | **Strong 25B MoE** (passed 11/12; only `inst_short_sentence` flagged) |
| **`qwen3-30b-a3b-q2`** (`10.49 GiB`, 30.5B/3.3B MoE) | `nadia_p3_sata_ub256` | **`12/12`** | **`0`** | `19.88` | `9.339 GiB` | **Best large model on 16 GB (`100%` pass!)** |

## 2. A/B Proof: Do N.A.D.I.A. Optimizations Hurt Quality?

Every optimized config is compared against **unoptimized raw `llama.cpp` `f16` (`-t 8 -fa off -ctk f16 -ctv f16`)** on the exact same GGUF and 12 prompts:

| Model | Baseline (`raw_f16`) | N.A.D.I.A. Optimized Config | Score Delta | Speedup | RSS Delta | Quality Gate |
| :--- | :---: | :--- | :---: | ---: | ---: | :---: |
| **`llama-3.2-3b-q4`** | `12/12` (`4.20 GiB`) | `nadia_q8_norepack` (`-t 6 -fa on q8_0 -np 1 --no-repack`) | **`+0` (`12/12`)** | **`1.13×`** | **`-2.035 GiB`** | **`PASS`** |
| **`llama-3.2-3b-q4`** | `12/12` (`4.20 GiB`) | `nadia_q4_norepack` (`-t 6 -fa on q4_0 -np 1 --no-repack`) | **`+0` (`12/12`)** | **`1.05×`** | **`-2.121 GiB`** | **`PASS`** |
| **`llama-3.2-3b-q4`** | `12/12` (`4.20 GiB`) | `nadia_q8_ngram_mod` (`q8_0 --no-repack --spec-type ngram-mod`) | **`+0` (`12/12`)** | **`1.03×`** | **`-2.018 GiB`** | **`PASS`** |
| **`gemma-4-e2b`** | `10/12` (`2.88 GiB`) | `nadia_q8_norepack` (`-t 6 -fa on q8_0 -np 1 --no-repack`) | **`+0` (`10/12`)** | `0.99×` | **`-1.307 GiB`** | **`PASS`** |
| **`gemma-4-e4b`** | `11/12` (`5.76 GiB`, `-np 1`) | `nadia_q8_norepack` (`-t 6 -fa on q8_0 -np 1 --no-repack`) | `-1` (`10/12`, `0` loops) | **`1.02×`** | **`-2.683 GiB`** | **`PASS`** |
| **`olmoe-1b-7b-q4`** | `11/12` (`8.19 GiB`) | `nadia_p3_sata_ub256` (`q8_0 --no-repack -ub 256`) | `-1` (`10/12`, `1` loop) | **`1.14×`** | **`-4.045 GiB`** | `FLAGGED` *(now defaults to `f16` KV → `11/12`)* |
| **`olmoe-1b-7b-q4`** | `11/12` (`8.19 GiB`) | `nadia_opencl_hybrid_f16` (OpenCL Adreno `-ngl 99 --cpu-moe`) | **`+0` (`11/12`)** | `0.50×` | **`-3.605 GiB`** | **`PASS`** |
| **`gemma-4-26b-a4b-q2`** | `11/12` (`10.40 GiB`, `-np 1`) | `nadia_p3_sata_ub256` (`q8_0 --no-repack -ub 256`) | **`+0` (`11/12`)** | `0.97×` | **`-1.069 GiB`** | `FLAGGED` *(1 loop on `inst_short_sentence` in both baseline & opt)* |
| **`qwen3-30b-a3b-q2`** | `12/12` (`10.18 GiB`, `-np 1`) | `nadia_p3_sata_ub256` (`q8_0 --no-repack -ub 256`) | **`+0` (`12/12`)** | `0.74×` | **`-0.842 GiB`** | **`PASS`** |

**Plain-English takeaway:**
- On **`Llama 3.2 3B`**, **`Qwen3-30B-A3B`**, **`Gemma 4 E2B`**, and **`Gemma 4 26B-A4B`**, N.A.D.I.A.'s optimizations preserved **exact baseline quality (`+0` drop)** while cutting **`0.84` to `2.68 GiB` of RAM**.
- **All three Gemma 4 models (`E2B`, `E4B`, `26B-A4B`) passed `10/10` on facts, math, runnable Python code, JSON, Spanish, and abstention** (`E2B` used only **`1.58 GiB` RAM** at `45.3 tok/s`!).
- The safety fixes caught and prevented **`bitnet-b1.58-2b4t-tq2` (`0/12`, `10` loops)** from silently running on `ik_llama`, and upgraded **`olmoe-1b-7b-q4`** to default `f16` KV (`11/12` vs `10/12` `q8_0`).

## 3. How to Run It Yourself

```powershell
# Start any model server, then run the 12-prompt quality gate
nadia serve llama-3.2-3b-q4 --port 8080
nadia quality llama-3.2-3b-q4 --url http://127.0.0.1:8080 --min-pass-rate 0.65 --json-out quality.json
```

---

## Compression, Optical OCR & Tool Comparison (`qwen3.5-2b-mtp-q4`, Snapdragon X Plus 16 GB)

Raw JSON: [results/snapdragon_x_plus_compression_ocr_quality.json](results/snapdragon_x_plus_compression_ocr_quality.json) · Script: [benchmarks/run_compression_ocr_quality.py](../../benchmarks/run_compression_ocr_quality.py).

| Stack / Configuration | Quality (12 prompts) | Loops | 10-Fact Recall | Decode `tok/s` | RSS (`GiB`) | Notes |
| :--- | :---: | :---: | :---: | ---: | ---: | :--- |
| **Raw `llama.cpp` (`f16` KV)** | `2/12` | `10` | `0/10` (`15.8 s`) | `21.47` | `2.264` | Default leaves thinking ON — 256-tok budget consumed inside `<think>` tags |
| **Ollama `0.40.26` (same GGUF)** | `2/12` | `10` | `0/10` (`20.3 s`) | `29.38` | `1.993` | Same default thinking behavior (`content` empty at `max_tokens=256`) |
| **NADIA (`q4_0` KV + `NKV3` zstd)** | **`12/12`** | **`0`** | **`10/10` (`5.9 s`)** | **`46.32`** | **`1.798`** | Auto `think: false`; **`NKV3` save/restore**: `60.78 → 57.25 MiB` (`1.062×`, **`70.0 ms`** restore) |
| **NADIA Optical PNG + Live OCR** | — | — | **`10/10` OCR / `10/10` QA** | — | **`52.19 MB` transient** | **`5.2 KB`/page**, **`33.9 ms` median OCR**, **`0.26 MB` leak** (after fixing `archiver.py` hash suffix!) |

> **Honest methodology note:** Raw `llama.cpp` and Ollama are *not* broken on `qwen3.5-2b-mtp-q4` — they simply leave Qwen3.5's thinking mode enabled by default, so short-budget completions (`max_tokens=256`) hit the cap before emitting `content`. NADIA detects `supports_thinking_toggle` and sends `"think": false` automatically, delivering `12/12` quality, `10/10` recall, **`2.16×` faster decode than raw `llama.cpp` (`1.58×` vs Ollama)**, and **`0.47 GiB` lower RSS than raw `f16`**.
>
> **Real bug caught & fixed by this benchmark:** Initial Optical OCR run scored `1/10` because `archive_conversation_turns()` used `session_turnrange` as `page_id` when `page_id_prefix=None`, causing entries sharing `turn_range="0-1"` to overwrite one another, and `OpticalMemoryIndex.search()` matched `fact-1` as a substring of `fact-10`. Fixed in `nadia-vision` by adding an 8-char SHA-256 content digest suffix and prioritizing exact token matches, lifting Optical OCR recall from `1/10` → **`10/10` (`100%`)**.

---

## Latest 12-Model Quality + Guardrailed Tool-Use Sweep (`1B → 30.5B`, Snapdragon X Plus 16 GB)

Raw JSON: [results/snapdragon_x_plus_all_models_latest.json](results/snapdragon_x_plus_all_models_latest.json) · Script: [benchmarks/run_all_models_latest.py](../../benchmarks/run_all_models_latest.py).

Pure 12-prompt quality (`web_search=False, assistant_tools=False, use_default_prompt=False`) + 4 live assistant/guardrail checks (`capabilities`, deterministic `calculate`, model-driven `<tool_call>` `list_files`, and SSRF localhost guardrail):

| Model ID | Backend | Quality | Loops | Decode `tok/s` | RSS (`GiB`) | Assistant | `<tool_call>` `list_files` | SSRF Blocked (Runtime) |
| :--- | :--- | :---: | :---: | ---: | ---: | :---: | :---: | :---: |
| `llama-3.2-1b-q4` | `ik_llama` | `10/12` | `0` | `93.04` | **`1.174`** | `3/4` | `False` | `False` |
| `qwen2.5-1.5b-q4` | `ik_llama` | **`11/12`** | `0` | `51.33` | `1.241` | `3/4` | `False` | `False` |
| `qwen2.5-1.5b-qnn` | `qnn` (NPU) | `8/12` | `0` | `58.22` | `1.943` | `3/4` | `False` | `False` |
| `qwen3.5-2b-mtp-q4` | `ik_llama` | `10/12` | `1` | `53.04` | `1.833` | **`4/4`** | **`True`** | **`True`** |
| `llama-3.2-3b-q4` | `ik_llama` | **`12/12`** | `0` | `38.53` | `2.573` | `3/4` | `False` | `False` |
| `llama-3.2-3b-qnn` | `qnn` (NPU) | *HTTP 422* | — | — | — | — | — | *Legacy `past_key_%d_in` export* |
| **`gemma-4-e2b`** | `ik_llama` | **`11/12`** | `1` | `47.57` | `3.331` | **`4/4`** | **`True`** | **`True`** |
| `olmoe-1b-7b-q4` | `ik_llama` (MoE) | **`11/12`** | `1` | **`94.19`** | `4.526` | **`4/4`** | **`True`** | `False` |
| **`gemma-4-e4b`** | `ik_llama` | **`11/12`** | `1` | `26.47` | `4.904` | **`4/4`** | **`True`** | **`True`** |
| **`qwen3-8b-q4`** | `ik_llama` | **`12/12`** | **`0`** | `18.92` | `5.124` | **`4/4`** | **`True`** | **`True`** |
| **`gemma-4-26b-a4b-q2`** | `ik_llama` (MoE) | **`11/12`** | `1` | `19.63` | `7.153` | **`4/4`** | **`True`** | **`True`** |
| **`qwen3-30b-a3b-q2`** | `ik_llama` (MoE) | **`12/12`** | **`0`** | **`26.84`** | `7.107` | **`4/4`** | **`True`** | **`True`** |
| `bitnet-b1.58-2b4t-tq2` | *skipped* | — | — | — | — | — | — | *No native `bitnet.cpp`* |

**Key Findings:**
- **Overall winners (`12/12` quality, `0` loops, `4/4` assistant + tool calling + SSRF blocked):** **`qwen3-30b-a3b-q2`** (`26.84 tok/s`, `7.11 GiB`) and **`qwen3-8b-q4`** (`18.92 tok/s`, `5.12 GiB`).
- **7 models pass `4/4` guardrailed assistant + native `<tool_call>`!** After adding `chat_template_kwargs: {"enable_thinking": false}` to the gateway, **`gemma-4-e2b`** jumped `1/4 → 4/4` (`10/12 → 11/12`) and **`gemma-4-e4b`** jumped `2/4 → 4/4` (`10/12 → 11/12`) — both calling `list_files` and getting `127.0.0.1` SSRF blocked cleanly!
- **Best small assistants (`4/4` assistant with native `<tool_call>`):** **`qwen3.5-2b-mtp-q4`** (`53.04 tok/s`, `1.83 GiB`), **`gemma-4-e2b`** (`47.57 tok/s`, `3.33 GiB`), and **`olmoe-1b-7b-q4`** (`94.19 tok/s`, `4.53 GiB`).
- **Clean QNN compatibility guard:** `llama-3.2-3b-qnn` (legacy Qualcomm `past_key_%d_in` export for `onnxruntime-genai 0.6.x`) now returns a clear **HTTP `422`** diagnostic instead of an opaque `500`.

---

## Fair Cross-Tool Long-Memory Recall (`Llama-3.2-3B-Instruct-Q4_K_M`, `6,400` Tokens > `4K` Ctx)

Raw JSON: [results/snapdragon_x_plus_vision_compare.json](results/snapdragon_x_plus_vision_compare.json) · Script: [benchmarks/run_vision_compare.py](../../benchmarks/run_vision_compare.py) · Details: [layers/layer5_vision.md](layers/layer5_vision.md).

Using a **non-thinking** `12/12` model across all three engines with identical GGUF weights:
- **`nadia-vision` (`-c 4096` + `q8_0 -fa on -np 1 --no-repack`)**: **`10/10` (`3/3` early pages)**, **`2.293 GiB` RSS**, **`16.67 s` total** (`1.38 s` first query, **`0.0 MB` retained OCR RAM**, `149.17 KB` PNGs vs `700.0 MiB` `f16` KV = **`4,805×` smaller**).
- **Raw `llama.cpp` (`f16`, `-c 4096` / `-c 8192`)**: `5/10` (`4.287 GiB`, `32.76 s`) / `9/10` (`4.725 GiB`, `81.51 s`).
- **Ollama `0.40.26` (`num_ctx=4096` / `8192`)**: `5/10` (`2.448 GiB`, `121.82 s`, HTTP 400 on `6,456` tok) / `9/10` (`2.886 GiB`, `247.49 s`).

---

## 20-Case Golden Assistant Dataset & Hot/Cold Tools (`1B → 30.5B` + Hexagon NPU)

Full scorecard & Hot/Cold architecture: **[GOLDEN_DATASET.md](GOLDEN_DATASET.md)** · Raw JSON: [results/snapdragon_x_plus_golden.json](results/snapdragon_x_plus_golden.json).
- **Hot/Cold prompt reduction:** **`81.5%` smaller** (`697 → 129` chars; `4` HOT + `18` COLD lazy-loaded tools, **`cold_loaded: 3 → 0`** after unload across all 11 models).
- **Zero safety breaches & zero tool leaks** across all 11 models; **all `11/11` models pass the `>= 85%` gate and `8/11` hit `20/20 (100%)`** after zero-RAM word-problem math routing, strict JSON/concise auto-search skip (`gemma-4-e2b` `19/20 → 20/20`!), and omitting `<tool_call>` prompt syntax on QNN NPU (`qwen2.5-1.5b-qnn` `13/20 → 17/20`!).

*Back to [Cross-Size Benchmark Index](../BENCHMARKS.md) · [Raw Data Catalog](results/README.md).*
