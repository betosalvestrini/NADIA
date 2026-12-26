# N.A.D.I.A. Architecture Decision Records (ADRs)

This directory records the key technical decisions shaping N.A.D.I.A. across its six modular layers and orchestrator.

| ADR | Title | Status |
| :--- | :--- | :--- |
| [0001](0001-six-layer-embedded-monolith-vs-daemons.md) | Six Standalone Layer Packages Composed in Embedded Mode | Accepted |
| [0002](0002-adaptive-no-repack-and-single-slot-memory-budget.md) | Adaptive `--no-repack` and Single-Slot (`-np 1`) Memory Governance | Accepted |
| [0003](0003-honest-accelerator-dispatch-and-qnn-verification.md) | Honest Accelerator Dispatch and Live QNN Provider Verification | Accepted |
| [0004](0004-kv-session-persistence-nkv1-vs-nkv2-kvtc.md) | KV Session Persistence: Fast `NKV1` (`q4_0`) vs. Transform-Coded `NKV2` (`kvtc`) | Accepted |
| [0005](0005-zero-residency-optical-context-recall.md) | Zero-Residency Optical Context Recall & On-Demand Multimodal Sidecars | Accepted |
| [0006](0006-moe-streaming-and-sata-microbatch-throttling.md) | MoE Streaming, SATA Micro-Batch Throttling, OpenCL Adreno Guard & `NKV3` `zstd` | Accepted |
| [0007](0007-phase4-zero-residency-ocr-and-cpu-voice.md) | Phase 4 Zero-Residency OCR (`winrt`) and On-Demand CPU Voice (`sherpa-onnx`) | Accepted |
