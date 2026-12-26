# ADR 0002: Adaptive `--no-repack` and Single-Slot (`-np 1`) Memory Governance

- **Status:** Accepted
- **Date:** 2026-12-26

## Context
Controlled single-variable ablation on `Llama 3.2 3B Q4_K_M` (`15.60 GiB` Snapdragon X Plus) showed that default `llama-server` flags (`-t 8 -fa off -ctk f16 -np 4`, repack ON) consumed `4.40 GiB` peak RSS. Passing `--no-repack` dropped peak RSS to **`2.28 GiB` (`-48%`)** while keeping decode flat (`34.96` vs `34.54 tok/s`), trading `-61%` prompt eval (`176.06` → `68.52 tok/s`).

## Decision
Default `nadia` to `-np 1 -fa on -ctk q8_0 -ctv q8_0` with `-t min(physical_cores, 6)`, and expose `--repack auto|on|off`. In `auto` mode, pass `--no-repack` whenever `model.disk_gb > 1.25` and `model.disk_gb * 2.5 > available_ram_gb`.

## Consequences
- **Positive:** Prevents silent swap collapse on tight-RAM hosts and enables `Qwen3 8B` 4K recall at `4.87 GiB` RSS (where repacked `8.12 GiB` failed).
- **Negative:** Users on roomy hosts trade prefill speed unless `--repack on` is selected (which `auto` enables automatically when free RAM permits).
