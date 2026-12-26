# ADR 0001: Six Standalone Layer Packages Composed in Embedded Mode

- **Status:** Accepted
- **Date:** 2026-12-26

## Context
N.A.D.I.A. targets constrained 4–16 GB RAM machines, yet external contributors and downstream projects also want to reuse individual layers (hardware probing, routing, runtime adapters, KV memory, optical recall, voice) without pulling in the entire orchestrator.

## Decision
Split the architecture into **six standalone MIT-licensed Python repositories** (`nadia-profiler`, `nadia-router`, `nadia-compute`, `nadia-memory`, `nadia-vision`, `nadia-voice`) plus `NADIA` as the orchestrator. Compose all six layers **in-process (embedded mode)** by default, avoiding separate background daemon processes on 4–8 GB hosts.

## Consequences
- **Positive:** Zero extra inter-process RAM or serialization overhead; each package can be embedded independently via `v0.1.0` tags.
- **Negative:** Requires coordinating versions and CI checks across 7 repositories.
