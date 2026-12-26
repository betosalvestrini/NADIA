# ADR 0004: KV Session Persistence — Fast `NKV1` (`q4_0`) vs. Transform-Coded `NKV2` (`kvtc`)

- **Status:** Accepted
- **Date:** 2026-12-26

## Context
Re-prefilling a `~3,944`-token document after a server restart takes `~46–55 s` on `llama-server` and `138.1 s` on Ollama `v0.40.26`. Live testing showed lossless DEFLATE (`NKV1`) only compresses quantized KV slots `1.035–1.072×`, whereas pairing `-ctk q4_0 -ctv q4_0` with `NKV1` cuts disk size **`-48.9%`** (`113.41 MiB`, `3/3` recall). Transform-coded `NKV2` (`kvtc-slot`) compresses real `432.2 MiB` `f16` slots by **`3.81×` (`113.45 MiB`, `3/3` recall)** at `r=0.50, b=8`, but naive uniform PCA dropped to `0/3` recall at `6.97–22.04×`.

## Decision
Support **both** containers behind `/nadia/sessions/{id}/save`:
- **Production default (`codec=lossless`, `NKV1`)**: SHA-256 verified lossless container with `zlib(L1)` and `shuffle_stride=1` default, paired with opt-in `--kv-quant q4_0` for fast, reliable `3/3` resume.
- **Experimental transform-coded (`codec=kvtc`, `NKV2`)**: Operates on real `llama-server` `qsgg` `f16` slot dumps with asymmetric K/V budgets, sink/recent verbatim protection (`KVT2`), and fast randomized SVD.

## Consequences
- **Positive:** Fast reliable `3/3` cold-restart resume today plus a clean, measurable testbed for advancing calibrated KVTC research.
- **Negative:** `NKV2` requires `-ctk f16 -ctv f16` slots and is intentionally lossy (no exact raw SHA-256 match on restore).
