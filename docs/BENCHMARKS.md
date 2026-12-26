# N.A.D.I.A. Benchmarks — Cross-Size Index & Best Configurations

All numbers are **real measured runs** on the same Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, Adreno X1-45 GPU, Hexagon NPU, `15.60 GiB` RAM, Windows 11 ARM64) host — never formula estimates (`Est tok/s*`).

- **Reproducible 5-Run Suite Script**: [benchmarks/run_suite.py](../benchmarks/run_suite.py)
- **Machine-Readable Controlled Results (schema v1.0)**: [docs/benchmarks/results/snapdragon_x_plus_controlled.json](benchmarks/results/snapdragon_x_plus_controlled.json)

## Per-Model-Size Benchmark Files

| Size Class | Detailed Report | Models Tested | Summary of Measured Results |
| :--- | :--- | :--- | :--- |
| **1B** | [docs/benchmarks/1b.md](benchmarks/1b.md) | `llama-3.2-1b-q4` (`0.75 GB`) | CPU `-t 8` (`445.53 pp / 92.38 tg` in `llama-bench`) beat OpenCL GPU (`31.02 tg`) |
| **1.5B** | [docs/benchmarks/1.5b.md](benchmarks/1.5b.md) | `qwen2.5-1.5b-q4`, `qwen2.5-1.5b-qnn` | Near-native QNN parity (`61.39` 5-run median `tg`, `61.33–62.09` range, `providers=['qnn']`, `0.00s` warm cache); live SSE works |
| **3B** | [docs/benchmarks/3b.md](benchmarks/3b.md) | `llama-3.2-3b-q4` (`1.88 GiB`), `llama-3.2-3b-qnn` *(compat issue)* | **5-run ablation** isolates `-np 1`, `q8_0/FA`, `-t 6`, and `--no-repack` (`2.275 GiB` RSS, `34.96` median `tg` vs Ollama `22.01`); **restores simulated low-RAM `FAIL` (`0.31–0.66 tok/s`)** |
| **8B** *(largest tested)* | [docs/benchmarks/8b.md](benchmarks/8b.md) | `qwen3-8b-q4` (`4.68 GiB`) | `--no-repack --no-think` (`4.825 GB` RSS, `6.65 tg`, `3/3` recall) vs raw default (`8.914 GB`, `0/3`) and Ollama (timed out `>240s`) |

## 20-Question Text-Index Retrieval Evaluation (`OpticalMemoryIndex`, NO Image OCR Yet)

Measured via `benchmarks/run_suite.py` over 15 indexed technical summary/tag pages and 20 queries (15 answerable facts + 5 unanswerable abstention queries):

| Metric | Result |
| :--- | ---: |
| `recall@3` | **`1.000`** (`15/15`) |
| `precision@3` | **`0.682`** |
| `abstention_accuracy` | **`1.000`** (`5/5` unanswerable returned `[]`) |
| Median retrieval latency | **`0.12 ms`** |

*Note: This evaluates summary/tag text-index retrieval only; live image archiving and OCR workers remain Phase 4 work.*

## Phase 1 Acceptance Note
- **Status**: `IMPLEMENTED`, `UNIT_TESTED`, and `INTEGRATION_TESTED` (Windows 11 ARM64).
- **Still pending**: Physical **4 GB Linux 30-minute sustained soak** (`>= 6 tok/s`, zero OOM/swap stalls) before marking Phase 1 `ACCEPTANCE_PASSED`.
