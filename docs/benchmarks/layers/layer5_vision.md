# Layer 5 Benchmark Profile — `nadia-vision`

- **Standalone Repo**: [nadia-vision](https://github.com/betosalvestrini/nadia-vision)
- **Responsibility**: Zero-residency `OpticalMemoryIndex` disk store, `recall_archived_context` tool schema, and Gate 5 evaluator. *(Currently text-index retrieval only; no live image OCR yet.)*
- **Raw Data Snapshot**: [results/layers/layer5_vision.json](../results/layers/layer5_vision.json)
- **Re-Run Command**: `python benchmarks/run_layer_baselines.py`

## Phase-over-Phase Progression (20-Question Text-Index Retrieval & Abstention)

| Metric | Phase 1 | Phase 1.5 | Phase 2 Baseline | Phase 4 Live OCR (Latest) |
| :--- | :--- | ---: | ---: | :--- |
| `recall@3` (15 answerable) | *(standalone demo only)* | `1.000` | **`1.000`** | **`10/10` (`100%`)** PNG OCR & QA *(after `archiver.py` digest fix)* |
| `precision@3` | — | `0.682` | **`0.714`** | Exact-token ranking ahead of substring matches |
| `abstention_accuracy` (5 unanswerable) | — | `1.000` | **`1.000`** | `1.000` |
| Median lookup / OCR latency | — | `0.12 ms` | **`0.11 ms`** | **`33.9 ms`/page**, **`5.2 KB`/page**, **`52.19 MB` peak RAM**, **`0.26 MB` leak** |

*Back to [Six-Layer Baselines](../LAYER_BASELINES.md) · [Raw Data Catalog](../results/README.md).*
