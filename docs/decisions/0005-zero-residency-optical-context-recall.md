# ADR 0005: Zero-Residency Optical Context Recall & On-Demand Multimodal Sidecars

- **Status:** Accepted
- **Date:** 2026-12-26

## Context
Keeping OCR, STT, and TTS models permanently resident in RAM alongside an LLM exhausts 4–8 GB systems immediately.

## Decision
Isolate Layer 5 (`nadia-vision`) and Layer 6 (`nadia-voice`) behind **zero-residency / on-demand contracts**:
- `OpticalMemoryIndex` stores compact JSON metadata and summaries on disk with `0 MB` resident model overhead when idle (`recall@3 = 1.000`, `abstention = 1.000`, `0.11 ms` lookup in 20Q text-index evaluation).
- Future Phase 4 OCR and STT workers spawn as transient subprocesses and exit immediately after returning text so 100% of worker RAM is reclaimed by the OS.

## Consequences
- **Positive:** Preserves nearly the entire RAM budget for LLM weights and KV cache on 4–8 GB hardware.
- **Negative:** Adds subprocess startup latency on turns that invoke OCR or STT (mitigated by tiny CPU-first models).
