# N.A.D.I.A. Quality & Optimization-Regression Benchmarks (`1B` → `30.5B`)

- **Host**: Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` total RAM, Windows 11 ARM64, Balanced power scheme)
- **Suite**: [src/nadia/bench/quality.py](../../src/nadia/bench/quality.py) — **12 deterministic prompts across 7 categories** (`instruction_following`, `factual_recall`, `math_reasoning`, `python_code_exec` executed via `subprocess`, strict `structured_json`, `multilingual`, `abstention`), **`temperature=0.0`**, **`max_tokens=256`**, plus automatic **`is_degenerate_loop()`** detector (every prompt must pass loop check to earn credit).
- **Raw JSON (Schema v1.0)**: [results/snapdragon_x_plus_quality_sweep.json](results/snapdragon_x_plus_quality_sweep.json) · Script: [benchmarks/run_quality_sweep.py](../../benchmarks/run_quality_sweep.py)

## 1. Full Size Ladder (`1B` → `30.5B`, All 9 Local Models)

| Model (`Disk Size`) | Config | Score | Loops | Median `tok/s` | Peak RSS | Verdict |
| :--- | :--- | :---: | :---: | ---: | ---: | :--- |
| **`llama-3.2-1b-q4`** (`0.75 GiB`) | `nadia_q8_norepack` | **`10/12`** | `0` | **`91.29`** | **`0.903 GiB`** | **Great ultra-tiny option** (quoted primes as strings, missed abstention) |
| **`qwen2.5-1.5b-q4`** (`1.04 GiB`) | `nadia_q8_norepack` | **`11/12`** | `0` | **`71.69`** | **`1.054 GiB`** | **Best `< 1.1 GiB` CPU model** (only 24w vs 18w limit) |
| **`qwen2.5-1.5b-qnn`** (`1.40 GiB`) | `hexagon_npu` (QNN HTP) | **`8/12`** | `0` | `58.93` | `1.955 GiB` | **Usable for chat/facts/Spanish**; INT4 NPU missed both code tests |
| **`bitnet-b1.58-2b4t-tq2`** (`1.12 GiB`) | `nadia_q8_norepack` | **`0/12`** | **`10`** | `58.53` | `1.402 GiB` | **NOT usable on `llama.cpp b13721`** — repetition loops caught cleanly (`--chat-template llama3` also looped) |
| **`qwen3.5-2b-mtp-q4`** (`1.24 GiB`) | `nadia_q8_norepack` | **`12/12`** | **`0`** | **`51.55`** | **`1.795 GiB`** | **Best efficiency sweet spot (`100%` pass at `< 1.8 GiB`!)** |
| **`llama-3.2-3b-q4`** (`1.88 GiB`) | `nadia_q8_norepack` | **`12/12`** | **`0`** | `39.59` | `2.169 GiB` | **Best all-around default (`100%` pass!)** |
| **`olmoe-1b-7b-q4`** (`3.92 GiB`, 6.9B/1.3B MoE) | `nadia_p3_sata_ub256` | `10/12` | `1` | **`90.61`** | `4.144 GiB` | Fast MoE; minor `q8_0` loop on `code_merge_sorted` (`11/12` with `f16` KV) |
| **`qwen3-8b-q4`** (`4.68 GiB`) | `nadia_q8_norepack` | **`12/12`** | **`0`** | `17.39` | `4.665 GiB` | **Strong dense 8B (`100%` pass!)** |
| **`qwen3-30b-a3b-q2`** (`10.49 GiB`, 30.5B/3.3B MoE) | `nadia_p3_sata_ub256` | **`12/12`** | **`0`** | `19.88` | `9.339 GiB` | **Best large model on 16 GB (`100%` pass!)** |

## 2. A/B Proof: Do N.A.D.I.A. Optimizations Hurt Quality?

Every optimized config is compared against **unoptimized raw `llama.cpp` `f16` (`-t 8 -fa off -ctk f16 -ctv f16`)** on the exact same GGUF and 12 prompts:

| Model | Baseline (`raw_f16`) | N.A.D.I.A. Optimized Config | Score Delta | Speedup | RSS Delta | Quality Gate |
| :--- | :---: | :--- | :---: | ---: | ---: | :---: |
| **`llama-3.2-3b-q4`** | `12/12` (`4.20 GiB`) | `nadia_q8_norepack` (`-t 6 -fa on q8_0 -np 1 --no-repack`) | **`+0` (`12/12`)** | **`1.13×`** | **`-2.035 GiB`** | **`PASS`** |
| **`llama-3.2-3b-q4`** | `12/12` (`4.20 GiB`) | `nadia_q4_norepack` (`-t 6 -fa on q4_0 -np 1 --no-repack`) | **`+0` (`12/12`)** | **`1.05×`** | **`-2.121 GiB`** | **`PASS`** |
| **`llama-3.2-3b-q4`** | `12/12` (`4.20 GiB`) | `nadia_q8_ngram_mod` (`q8_0 --no-repack --spec-type ngram-mod`) | **`+0` (`12/12`)** | **`1.03×`** | **`-2.018 GiB`** | **`PASS`** |
| **`olmoe-1b-7b-q4`** | `11/12` (`8.19 GiB`) | `nadia_p3_sata_ub256` (`q8_0 --no-repack -ub 256`) | `-1` (`10/12`, `1` loop) | **`1.14×`** | **`-4.045 GiB`** | `FLAGGED` *(1 loop on `code_merge_sorted`)* |
| **`olmoe-1b-7b-q4`** | `11/12` (`8.19 GiB`) | `nadia_opencl_hybrid_f16` (OpenCL Adreno `-ngl 99 --cpu-moe`) | **`+0` (`11/12`)** | `0.50×` | **`-3.605 GiB`** | **`PASS`** |
| **`qwen3-30b-a3b-q2`** | `12/12` (`10.18 GiB`, `-np 1`) | `nadia_p3_sata_ub256` (`q8_0 --no-repack -ub 256`) | **`+0` (`12/12`)** | `0.74×` | **`-0.842 GiB`** | **`PASS`** |

**Plain-English takeaway:**
- On **`Llama 3.2 3B`** and **`Qwen3-30B-A3B`**, N.A.D.I.A.'s memory and speed optimizations preserved **`12/12` (100%) task quality** while cutting RAM by **`0.84` to `2.12 GiB`**.
- The suite **proved its value as a safety net** by catching **`bitnet-b1.58-2b4t-tq2` (`0/12`, `10` loops)** and flagging a minor **`OLMoE` `q8_0` loop (`10/12` vs `11/12` `f16`)**.
- **`qwen3.5-2b-mtp-q4` (`12/12`, `51.6 tok/s`, `1.80 GiB`)** and **`llama-3.2-3b-q4` (`12/12`, `39.6 tok/s`, `2.17 GiB`)** are the standout recommendations for 4–8 GB laptops.

## 3. How to Run It Yourself

```powershell
# Start any model server, then run the 12-prompt quality gate
nadia serve llama-3.2-3b-q4 --port 8080
nadia quality llama-3.2-3b-q4 --url http://127.0.0.1:8080 --min-pass-rate 0.65 --json-out quality.json
```

*Back to [Cross-Size Benchmark Index](../BENCHMARKS.md) · [Raw Data Catalog](results/README.md).*
