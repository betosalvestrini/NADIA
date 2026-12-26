# Phase 2 Benchmark Profile — Speculative Decoding & KV-Cache Persistence

- **Host**: Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` total RAM, Windows 11 ARM64)
- **Runtime**: `ggml-org/llama.cpp b13721` (CPU ARM64) + `nadia-compute` + `nadia-memory`
- **Reproducible Script & Raw JSON**: [benchmarks/run_phase2.py](../../benchmarks/run_phase2.py) → [results/snapdragon_x_plus_phase2.json](results/snapdragon_x_plus_phase2.json)

## 1. Controlled 5-Run Speculative Decoding (`1` Warm-Up + `5` Measured Runs)

| Case | Prompt Workload | Peak RSS | Decode Median (min–max) | vs. Baseline |
| :--- | :--- | ---: | ---: | :---: |
| `3B_fresh_baseline` | Fresh technical | `2.275 GiB` | `37.94 tok/s` (`36.16–38.45`) | `1.00×` |
| `3B_fresh_draft_1B` | Fresh technical | `3.195 GiB` (`+0.92`) | `21.16 tok/s` (`19.67–21.32`) | **`0.56×`** *(slower)* |
| `3B_fresh_ngram` | Fresh technical | `2.284 GiB` (`+0.01`) | `30.87 tok/s` (`27.98–43.96`) | `0.81×` *(peak `1.16×`)* |
| `3B_code_baseline` | Code editing | `2.298 GiB` | `33.15 tok/s` (`30.76–37.22`) | `1.00×` |
| `3B_code_draft_1B` | Code editing | `3.226 GiB` (`+0.93`) | `22.45 tok/s` (`21.28–27.30`) | **`0.68×`** *(slower)* |
| **`3B_code_ngram`** | Code editing | **`2.305 GiB`** (`+0.007`) | **`35.35 tok/s`** (`34.42–47.25`) | **`1.07×`** *(peak `1.43×`)* |
| `8B_code_baseline` | Code editing (`64` tok) | `4.816 GiB` | `16.04 tok/s` (`15.12–18.25`) | `1.00×` |
| **`8B_code_ngram`** | Code editing (`64` tok) | **`4.826 GiB`** (`+0.010`) | **`17.05 tok/s`** (`8.84–20.00`) | **`1.06×`** *(peak `1.25×`)* |

**Honest takeaway**:
- **Draft-model speculation (`Llama 1B` → `3B`) regressed (`0.56–0.68×`)** and added `+0.92 GiB` RSS on this bandwidth-bound unified-RAM CPU because draft and target contend for the same memory bus.
- **Zero-RAM `ngram-cache` speculation** helped on **code-editing prompts** (`+6–7%` median, up to **`+43%` peak** on `3B`!) with virtually zero RAM overhead (`+7–10 MiB`), while fresh prose should stay at `spec=none`.
- *Roadmap comparison*: The Phase 2 target of `>= 2.5–4.24×` speedup requires true fused/MTP/SubTernary graph speculation — not separate CPU draft models.

## 2. Live KV-Cache Slot Save, Compression & Cold-Restart Resume (`Llama 3.2 3B`, `3,992` Tokens)

| Metric | Measured Result |
| :--- | ---: |
| Cold `3,992`-token prefill wall time | **`51,005.4 ms`** (`51.0 s`) |
| Cold fresh server + restored `.nkv` session wall time | **`5,078.8 ms`** (`5.08 s`) |
| **Session resume speedup** | **`10.04×` faster** |
| **3-needle recall accuracy after cold restart** | **`3/3`** |
| Raw `q8_0` slot file size | `229.64 MiB` |
| Lossless `zlib` (`stride=1`) | `1.034×` |
| Lossless `byte_shuffle(2) + zlib` | **`1.036×`** |

**Honest takeaway**: Restoring a saved KV slot across cold server restarts delivers a genuine **`10.04×` resume speedup** with `3/3` recall. Plain lossless DEFLATE barely compresses already-quantized `q8_0` KV (`1.036×`) because quantized mantissas are high-entropy — achieving **`5–20×+`** requires transform coding (`kvtc` PCA + quantization) inside the KV codec path.

## 3. Synthetic `kvtc` Transform-Coded Tensor Eval (`(2048, 128)` float32, Rank `12`)

*Synthetic tensor-level validation — distinct from live `llama-server` `.bin` slot files above.*

| `rank_ratio` | Quant Bits | Compression Ratio | Cosine Similarity |
| ---: | ---: | ---: | ---: |
| `0.25` | `8`-bit | **`31.17×`** | **`0.99992`** |
| `0.25` | `4`-bit | **`50.45×`** | `0.95465` |
| `0.125` | `4`-bit | **`64.99×`** | `0.98019` |

*Back to [Cross-Size Benchmark Index](../BENCHMARKS.md).*
