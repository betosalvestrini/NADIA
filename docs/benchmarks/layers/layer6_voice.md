# Layer 6 Benchmark Profile — `nadia-voice`

- **Standalone Repo**: [nadia-voice](https://github.com/betosalvestrini/nadia-voice)
- **Responsibility**: On-demand CPU-first voice pipeline contracts (`silero-vad`, STT, streaming sentence TTS) and Gate 6 evaluator. *(Currently contracts & sidecar selection only; no live audio loop yet.)*
- **Raw Data Snapshot**: [results/layers/layer6_voice.json](../results/layers/layer6_voice.json)
- **Re-Run Command**: `python benchmarks/run_layer_baselines.py`

## Phase-over-Phase Progression

| Metric | Phase 1 | Phase 1.5 | Phase 2 Baseline | Phase 4 Tiered Live Voice (Latest) |
| :--- | :--- | :--- | ---: | :--- |
| `recommend_full_stack()` median latency | *(not timed)* | *(not timed)* | **`22.59 ms`** (`22.46–27.21`) | `< 50 ms` |
| Tier coverage (`4 / 8 / 16 GB`) | Catalog recommendations | Catalog recommendations | `silero-vad` + `tstt` + `chotu-tts` | **`4gb`**: `moonshine-tiny` (`0.076` RTF) + `piper-lessac` (`16 kHz`, `0.112` RTF) · **`8gb`**: `whisper-base` (`0.147`) + `piper-kristin-medium` (`22.05 kHz`, `0.142`) · **`12–16gb+`**: `parakeet-tdt-0.6b-v3` (`0.946` overlap, `0.177` RTF) + `kokoro-onnx` (`24 kHz`, `0.271` RTF, `0` OOV) |
| Mascot companion sync | — | — | Planned in Phase 4.5 | `<= 80 MB` animated Shiba UI synced to speaking state |

*Back to [Six-Layer Baselines](../LAYER_BASELINES.md) · [Raw Data Catalog](../results/README.md).*
