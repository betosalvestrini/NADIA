# Layer 2 Benchmark Profile — `nadia-router`

- **Standalone Repo**: [nadia-router](https://github.com/betosalvestrini/nadia-router)
- **Responsibility**: Capability-aware execution scheduler & honest CPU / iGPU / NPU dispatcher (never fakes unavailable offload).
- **Raw Data Snapshot**: [results/layers/layer2_router.json](../results/layers/layer2_router.json)
- **Re-Run Command**: `python benchmarks/run_layer_baselines.py`

## Phase-over-Phase Progression

| Metric | Phase 1 | Phase 1.5 | Phase 2 Baseline | Next Target (Phase 3) |
| :--- | :--- | :--- | ---: | :--- |
| `plan_dispatch()` median latency | *(not timed)* | *(not timed)* | **`0.00 ms`** (`0.00–0.02`) | `< 1 ms` |
| Honest QNN HTP verification | DLL-only bug | Fixed (`verify_qnn_htp_ep()`) | `htp_ready = true`, `providers = ['qnn']` | Maintain zero false positives |
| Simulated host dispatch (`4/8/16 GB`) | Safe CPU fallback | Safe CPU fallback | `12/12` decisions accurate (`moe-hybrid` added in Phase 3; OpenCL MoE crash **fixed** by omitting `--moe-cache-mib`, safe CPU `auto` default kept) | Automated `ToRc` / NPU prefill offload |

*Back to [Six-Layer Baselines](../LAYER_BASELINES.md) · [Raw Data Catalog](../results/README.md).*
