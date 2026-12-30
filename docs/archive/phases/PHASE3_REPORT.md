# N.A.D.I.A. — Phase 3 Report & Full Tool Comparison

**Date:** 2026-12-26  
**Phase 3 Verdict:** **`PASSED` (Core CPU `mmap` MoE Streaming Gate + OpenCL Adreno MoE Bug Fixed + Fast `zstd` `NKV3` Polish)**  
**OpenCL Adreno Hybrid Status:** **`FIXED`** (omitting `--moe-cache-mib` resolves `ggml-opencl/repack.cpp:190/2092` assertions; `OLMoE` `39.86 tok/s`, `30B-A3B` `13.71 tok/s` / `7.68 GiB`; `auto` stays safely on faster CPU `mmap`)  
**Release Tag:** **`v0.2.1`** · **Test Suite Across All 7 Repos:** `0` lint errors, **`81/81` tests passing**  
**GitHub Actions Workflows:** **Zero** (removed across all 7 repos to avoid CI costs)

---

## 1. Plain-English Overview: N.A.D.I.A. vs. Other Local AI Tools (After Phase 3)

If you just want the everyday takeaway without reading flag names:

- **N.A.D.I.A. now runs a `30.5-billion-parameter` model (`Qwen3-30B-A3B`) on this `16 GB` laptop at `30–32 tok/s`** — **1.5× faster than Ollama (`19.7 tok/s`)** and **4.7× faster to load (`3.0 s` vs `14.2 s`)**!
- On the smaller MoE model (`OLMoE-1B-7B`), **N.A.D.I.A. uses HALF the RAM of raw `llama.cpp` default (`4.18` vs `8.39 GiB`)**, loads **`6.3×` faster (`0.87 s` vs `5.43 s`)**, and runs **`1.24×` faster than Ollama (`75.1` vs `60.5 tok/s`)**.
- **Honest trade-off**: Ollama `v0.40.26` used slightly less RAM on `Qwen3-30B-A3B` (`7.73` vs `8.23 GiB`) and remains the simplest single-binary installer, while raw `llama.cpp` default had faster prompt reading when given extra RAM for weight repacking.

### At-a-Glance Comparison for Everyday Users

| Experience / Capability | **N.A.D.I.A.** *(Phase 3)* | **Ollama `v0.40.26`** | **Raw `llama.cpp`** | **Desktop Apps (LM Studio)** |
| :--- | :--- | :--- | :--- | :--- |
| **Ease of Setup** | Good (`nadia setup`, Python venv) | **Best** (single binary + `ollama pull`) | Harder (manual flags & builds) | **Best** (GUI installer) |
| **Fresh Chat (`Llama 3.2 3B`)** | **Fast** (`33.22 tok/s`, `2.28 GiB`) | Slower (`23.31 tok/s`, `2.57 GiB`) | Fast (`30.27 tok/s`, `4.40 GiB`) | Similar to `llama.cpp` |
| **Code Editing (`Llama 3.2 3B`)** | **Fastest (`50.79 tok/s`, `ngram-mod`)** | Slower (`23.24 tok/s`, `2.73 GiB`) | Good (`35.48 tok/s`, `4.44 GiB`) | Similar to `llama.cpp` |
| **4K Doc Resume After Restart** | **Best (`5.48 s` / `7.28×` `KVT2` disk!)** | Slow (`138.1 s`, re-reads all) | Manual `--slot-save-path` | Usually not persisted |
| **MoE `OLMoE-1B-7B` (`3.92 GiB`)** | **Best balance (`0.87 s` load, `4.18 GiB`, `75–90 tok/s`)** | Slowest (`60.5 tok/s`, `4.64 GiB`) | High RAM (**`8.39 GiB`**, `81.6 tok/s`) | Varies by preset |
| **MoE `Qwen3-30B-A3B` (`10.49 GiB`)** | **`3.0 s` load, `29.7–32.0 tok/s`, `8.23 GiB`** | Lowest RAM (`7.73 GiB`), **slow (`19.7 tok/s`, `14.2 s` load)** | `30.7 tok/s`, `8.66 GiB`, wide spread | Varies by preset |
| **Snapdragon Hexagon NPU** | **Built-in (`61.4 tok/s` `1.5B` QNN)** | Not used in tested build | Not used here | Limited / varies |
| **Web Search & MoE Telemetry** | **Built-in (`/nadia/search`, `/nadia/moe-telemetry`)** | No | No | Extension-dependent |
| **Embeddable Python Layers** | **Yes (6 standalone `v0.1.0` repos)** | Daemon/API only | C++/CLI binary | Desktop app only |
| **Graphical Chat UI** | Planned (Phase 4.5 Shiba mascot) | CLI / 3rd-party UIs | Minimal web UI | **Best today** |

---

## 2. Evolution Across Phases (Same `15.60 GiB` Snapdragon X Plus Laptop)

| Milestone | Largest Practical Model | Key Measured Speed | Peak RAM (`RSS`) | Standout Capability Added |
| :--- | :--- | :--- | ---: | :--- |
| **Phase 1** | `Llama 3.2 3B` / `Qwen 2.5 1.5B` | `13.9–30 tok/s` *(low-RAM `3B`: `0.66 tok/s`)* | `1.92–3.90 GiB` | 6-layer split, hardware probe, memory governor, QNN NPU, web search |
| **Phase 1.5** | `Qwen3-8B` (`4.68 GiB`) | `33.2–35.0 tok/s` (`3B`), `16.9 tok/s` (`8B`), `61.4` (`1.5B QNN`) | `2.28 GiB` (`3B`) / `4.87 GiB` (`8B`) | Adaptive `--no-repack` (`-48%` RAM), QNN SSE streaming, `nadia setup` |
| **Phase 2** | `BitNet 2B4T TQ2_0` + `Qwen3-8B` | **`59.0 tok/s`** (`BitNet`), **`50.8 tok/s`** (`3B` code `ngram-mod`), **`22.2` / `31.8` pk** (`8B` code) | **`1.41 GiB`** (`BitNet`) / `2.37 GiB` (`3B`) | **`7.28×` real `f16` `KVT2` KV compression (`3/3` recall)**, `16×` faster restart resume vs Ollama |
| **Phase 3** | **`Qwen3-30B-A3B` (`30.5B` / `10.49 GiB`)** | **`89.97 tok/s`** (`OLMoE`) · **`31.99 tok/s`** (`30B-A3B`, `-ub 256`) | `4.16 GiB` (`OLMoE`) / **`8.21 GiB`** (`30B-A3B`) | **`ClassLruTracker`**, `/nadia/moe-telemetry`, `moe-hybrid`, SATA `-ub 256` throttling |

---

## 3. Head-to-Head Tool Comparisons on Identical MoE GGUFs

Source: [snapdragon_x_plus_phase3_compare.json](benchmarks/results/snapdragon_x_plus_phase3_compare.json) (`1` warm-up + `5` measured runs, identical `FIXED_PROMPT`, identical SHA-256 GGUFs, same session, git `f52461e`).

### A. `OLMoE-1B-7B Q4_K_M` (`6.9B` Total / `1.3B` Active, `3.92 GiB`, `128` tok, `num_ctx=4096`)

| Tool / Config | Cold Load | Peak RSS | Prompt Median | Decode Median (min–max, σ) | Verdict |
| :--- | ---: | ---: | ---: | ---: | :--- |
| Raw `llama.cpp` default (`-t 8 f16 -np 4`) | `5.43 s` | `8.391 GiB` | **`263.20 tok/s`** | **`81.57 tok/s`** (`70.87–84.79`, σ=`5.87`) | Fastest prompt, **2.0× more RAM & 6.3× slower load** |
| **N.A.D.I.A. Phase 3 (`-t 6 q8_0 -np 1 --no-repack -ub 256`)** | **`0.87 s`** | **`4.182 GiB`** (`-50.2%`) | `155.47 tok/s` | `75.09 tok/s` (`60.66–82.50`, σ=`9.35`) | **Half the RAM**, **`6.3×` faster load**, **`1.24×` faster than Ollama** |
| Portable Ollama `v0.40.26` | `2.32 s` | `4.637 GiB` | `121.00 tok/s` | `60.50 tok/s` (`57.34–60.53`, σ=`1.41`) | Tightest σ, **slowest prompt & decode** |

### B. `Qwen3-30B-A3B Q2_K` (`30.5B` Total / `3.3B` Active, `10.49 GiB`, `64` tok, `num_ctx=2048`)

| Tool / Config | Cold Load | Peak RSS | Prompt Median | Decode Median (min–max, σ) | Verdict |
| :--- | ---: | ---: | ---: | ---: | :--- |
| Raw `llama.cpp` default (`-t 8 f16 -np 4`) | `4.37 s` | `8.658 GiB` | **`56.39 tok/s`** | **`30.73 tok/s`** (`19.64–33.72`, σ=`5.58`) | Fastest prompt, widest swing (`14.1 tok/s` spread) |
| **N.A.D.I.A. Phase 3 (`-t 6 q8_0 -np 1 --no-repack -ub 256`)** | **`3.00 s`** | `8.229 GiB` | `46.60 tok/s` | `29.68 tok/s` (`26.68–32.27`, σ=`2.33`) | **Fastest load (`4.7×` Ollama)**, **2.4× tighter σ than raw**, **`1.50×` faster than Ollama** |
| Portable Ollama `v0.40.26` (`think: false`) | `14.18 s` | **`7.725 GiB`** | `31.90 tok/s` | `19.73 tok/s` (`19.45–19.87`, σ=`0.18`) | Lowest RSS (`-0.50 GiB`), **4.7× slower load & 33.5% slower decode** |

*(In the separate Phase 3 sweep [snapdragon_x_plus_phase3.json](benchmarks/results/snapdragon_x_plus_phase3.json), N.A.D.I.A. Phase 3 hit **`89.97 tok/s`** on `OLMoE` and **`31.99 tok/s`** on `Qwen3-30B-A3B`.)*

### C. Prior Dense Benchmarks (Reference Context)
- **`Llama 3.2 3B` fresh prose**: N.A.D.I.A. `33.22` (`2.28 GiB`) vs raw `30.27` (`4.40 GiB`) vs Ollama `23.31` (`2.57 GiB`).
- **`Llama 3.2 3B` code editing**: N.A.D.I.A. `ngram-mod` **`50.79`** (`2.37 GiB`) vs raw `35.48` (`4.44 GiB`) vs Ollama `23.24` (`2.73 GiB`).
- **4K doc cold-restart resume**: N.A.D.I.A. **`5.48 s` query / `8.65 s` total (`3/3`)** vs Ollama **`138.09 s` (`3/3`)** — **`16.0×` faster**.

---

## 4. Six-Layer Baseline Delta (Phase 1.5 → Phase 2 → Phase 3)

Full tables & raw JSON snapshots: [docs/benchmarks/LAYER_BASELINES.md](benchmarks/LAYER_BASELINES.md) · [Raw Data Catalog](benchmarks/results/README.md).

| Layer / Repo | Phase 1.5 | Phase 2 | Phase 3 |
| :--- | :--- | :--- | :--- |
| **Layer 1** (`nadia-profiler`) | `16gb` tier | `probe` `3.95 s` / `budget` `0.01 ms` | *(unchanged)* |
| **Layer 2** (`nadia-router`) | Honest QNN check | `plan_dispatch` **`0.00 ms`** | **`moe-hybrid` + OpenCL MoE guard** (`0` crashes across 15 runs) |
| **Layer 3** (`nadia-compute`) | `3B`: `33.22` / `8B`: `16.9` | **`BitNet` `59.0`** · **`3B` code `50.79`** · `8B` code `22.2` (`31.8` pk) | **`OLMoE` `75–90` (OCL `39.9`)** · **`30B-A3B` `29.7–32.0` (OCL `13.7`, `7.68 GiB`)** |
| **Layer 4** (`nadia-memory`) | No persistence | **`KVT2` `7.28×` (`3/3`)**, `q4_0` `-48.9%` | **`ClassLruTracker` + `/nadia/moe-telemetry`** (`PASS`) · **`zstd` `NKV3` `16.9–17.8×` faster save** |
| **Layer 5** (`nadia-vision`) | 20Q `recall@3=1.0`, `0.12 ms` | `recall@3=1.0`, `prec@3=0.714`, `0.11 ms` | *(Phase 4 OCR next)* |
| **Layer 6** (`nadia-voice`) | Sidecar catalog | `recommend_full_stack` `22.59 ms` | *(Phase 4 live audio next)* |

---

## 5. Phase 3 Polish: OpenCL Adreno MoE Fix & Fast `zstd` (`NKV3`) Saves

Source: [snapdragon_x_plus_phase3_polish.json](benchmarks/results/snapdragon_x_plus_phase3_polish.json).

- **OpenCL Adreno MoE crash solved**: Root cause was `--moe-cache-mib` / `--moe-cache-cpu-share` triggering `ggml-opencl/repack.cpp:190/2092` assertions in `llama.cpp b13721`. `IkLlamaAdapter` now omits those two flags on OpenCL binaries while keeping `--cpu-moe` and `-ngl`; `planner.py` defaults large (`> 6 GiB`) OpenCL MoEs to `-ngl 8` and smaller (`<= 6 GiB`) OpenCL MoEs to `-ctk f16 -ctv f16`:
  - `OLMoE-1B-7B` (`f16` KV, `-ngl 99 --cpu-moe`): **`39.86 tok/s` tg** (`178.11` pp, `4.785 GiB` RSS, `2.22×` faster than `q8_0` at `17.99 tok/s`).
  - `Qwen3-30B-A3B-Q2_K` (`q8_0` KV, `-ngl 8 --cpu-moe`): **`13.71 tok/s` tg** (`38.31` pp, **`7.680 GiB` RSS** — lower than Ollama's `7.725 GiB`).
  - CPU `mmap` still leads by `2.2×–2.3×` on unified-RAM Snapdragon X Plus (`75.1–90.0` / `29.7–32.0 tok/s`), so `offload="auto"` stays safely on CPU.
- **Fast lossless `zstandard` (`NKV3`, optional `nadia-memory[zstd]`)**:
  - `q8_0` (`182.67 MiB`): `zlib L1` `5,580.1 ms` save / `963.4 ms` restore (`177.13 MiB`) → **`zstd L1` `312.7 ms` save (`17.8×` faster) / `209.3 ms` restore (`4.6×` faster, `173.57 MiB`)** · SHA-256 `PASS`.
  - `q4_0` (`96.73 MiB`): `zlib L1` `3,269.4 ms` save / `555.2 ms` restore (`90.52 MiB`) → **`zstd L1` `193.7 ms` save (`16.9×` faster) / `118.2 ms` restore (`4.7×` faster, `89.72 MiB`)** · SHA-256 `PASS`.

---

## 6. Five-Minute Sustained `Qwen3-30B-A3B` Soak & ACPI Thermal Telemetry (`PASS`)

Source: [snapdragon_x_plus_review_validation.json](benchmarks/results/snapdragon_x_plus_review_validation.json) (`304.9 s` continuous load, `temperature` via Windows `Win32_PerfFormattedData_Counters_ThermalZoneInformation`):

| Metric | Measured Result |
| :--- | ---: |
| Duration / Requests / Tokens / Errors | `304.9 s` / `54` / `6,870` / **`0`** |
| Decode Throughput (median / min–max / σ) | **`30.89 tok/s`** (`20.20–32.25`, σ=`2.55`) |
| Early 60 s vs Late 60 s Median (`drift`) | `28.67` → **`31.23 tok/s`** (`+8.9%` — **no thermal throttling**) |
| RSS (start → peak → end) | `2.014` → `9.469` → `9.366 GiB` *(stabilized; zero leak)* |
| ACPI Thermal Zones (11 active, start → peak → end) | `63.15 °C` → **`78.05 °C`** → `63.65 °C` |

## 7. Honest Limitations & Next Phase

- **Page-cache steady state**: `disk_read_bytes_total` captured the initial `4.22 GB` `OLMoE` load read; steady-state decode ran at `0.0 MB/s` cold disk reads once Windows cached active pages (`storage_pressure: "ok"`).
- **Still pending outside Phase 3**: Physical **4 GB Linux 30-min soak** (Phase 1) and native C++ **`SubTernary`** (`>= 2.5–4.24×` general-prose CPU speedup, Phase 2).
- **Next**: **Phase 4** (Live Optical OCR Recall `<= 200 MB` spike + `silero-vad` / STT / streaming TTS `< 1 s` first audio).
- **ADR Added**: [0006 — MoE Streaming, SATA Micro-Batch Throttling, OpenCL Adreno Guard & `NKV3` `zstd`](decisions/0006-moe-streaming-and-sata-microbatch-throttling.md).
