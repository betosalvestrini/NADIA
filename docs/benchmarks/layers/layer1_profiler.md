# Layer 1 Benchmark Profile — `nadia-profiler`

- **Standalone Repo**: [nadia-profiler](https://github.com/betosalvestrini/nadia-profiler)
- **Responsibility**: Cross-platform hardware probing (`Linux`/`Windows`), deterministic memory governor (`4/8/16 GB` budgets), and OS tuning audit.
- **Raw Data Snapshot**: [results/layers/layer1_profiler.json](../results/layers/layer1_profiler.json)
- **Re-Run Command**: `python benchmarks/run_layer_baselines.py`

## Phase-over-Phase Progression

| Metric | Phase 1 | Phase 1.5 | Phase 2 Baseline | Next Target (Phase 3+) |
| :--- | :--- | :--- | ---: | :--- |
| `probe_hardware()` median latency | *(not timed)* | *(not timed)* | `3,951.55 ms` (`3,768.7–4,031.9`) | `< 500 ms` cached/fast path |
| `compute_memory_budget()` median latency | *(not timed)* | *(not timed)* | **`0.01 ms`** (`0.01–0.02`) | `< 1 ms` |
| Host classification (`15.60 GiB` ARM64) | `16gb` tier | `16gb` tier | `16gb` tier, `8` cores, `sata_ssd`, `7.52 GB` model budget | Add macOS `sysctl` probe (later milestone) |

*Back to [Six-Layer Baselines](../LAYER_BASELINES.md) · [Raw Data Catalog](../results/README.md).*
