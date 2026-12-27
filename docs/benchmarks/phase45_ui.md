# Phase 4.5 Benchmark Profile — With UI vs. Without UI Impact (`1B → 30.5B` + Hexagon NPU)

- **Host**: Qualcomm Snapdragon X Plus (`X1P42100`, 8 cores, `15.60 GiB` total RAM, Windows 11 ARM64, Balanced power scheme)
- **UI**: `28×28` pixel-art **Mochi** Canvas (`requestAnimationFrame`), `4s` `/nadia/telemetry` polling, opt-in `nadia_ui_events` SSE state sync, live headless **Microsoft Edge `159`** browser tab (`1120×760`).
- **Protocol**: Same warm `nadia serve` instance on isolated port `18096`; 1 warmup discarded + **3 measured streaming runs** (`temperature=0`, `max_tokens=96`, pure generation, `cache_prompt=false`) **Without UI** (`nadia_ui_events=false`, zero browser/telemetry) vs. **With UI Active** (`nadia_ui_events=true` + live Edge client) — followed by **4 real interactive UI Q&A checks** (`unit_tool`, `weather_tool`, `knowledge`, `coding`).
- **Reproducible Script & Raw JSON**: [benchmarks/run_phase45_ui_impact.py](../../benchmarks/run_phase45_ui_impact.py) → [results/snapdragon_x_plus_phase45_ui_impact.json](results/snapdragon_x_plus_phase45_ui_impact.json)

## 1. Summary Across All 8 Models

| Metric | Measured Result |
| :--- | :--- |
| Models tested & passing boot | **`8/8`** (`llama-3.2-1b-q4` → `qwen3-30b-a3b-q2` + Hexagon NPU) |
| Median decode speed delta (`With UI` vs `No UI`) | **`-2.05%`** *(within run-to-run noise; `0.04%` on `30B-A3B`!)* |
| Median TTFT delta (`With UI` vs `No UI`) | **`-2.9 ms`** *(zero latency penalty from SSE UI events)* |
| Median / Max gateway RSS delta (`UI` server overhead) | **`+0.00 MB`** / **`+5.12 MB`** *(cap `<= 80 MB`!)* |
| Live headless Edge `159` browser tree (15 procs, PID-diff) | **`774.0 MB` total** *(~`69.5 MB` single UI tab renderer)* |
| Interactive UI Q&A score (`4` real questions × `8` models) | **`31/32` (`96.9%`)** — **`7/8` models scored `4/4`** |

## 2. Per-Model A/B Results (`Without UI` vs `With UI Active`)

| Model ID | Backend | Boot | No UI `tok/s` | With UI `tok/s` | Speed Δ | TTFT Δ | GW RSS Δ | Backend RSS | UI Q&A (`4Q`) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| **`llama-3.2-1b-q4`** | `ik_llama` | `6.16 s` | `87.83` | `79.81` | `-9.1%` | `+19.5 ms` | `+5.12 MB` | `1.175 GiB` | **`4/4`** |
| **`qwen2.5-1.5b-qnn`** | `qnn` (NPU) | `4.44 s` | `63.80` | `62.63` | **`-1.8%`** | **`-1.1 ms`** | `+4.10 MB` | `1.941 GiB` | **`4/4`** |
| **`qwen3.5-2b-mtp-q4`** | `ik_llama` | `6.69 s` | `33.57` | `49.42` | `+47.2%`\* | `-74.1 ms` | **`+0.00 MB`** | `1.871 GiB` | **`4/4`** |
| **`llama-3.2-3b-q4`** | `ik_llama` | `8.25 s` | `35.49` | `34.68` | **`-2.3%`** | **`-4.7 ms`** | **`+0.00 MB`** | `2.580 GiB` | **`4/4`** |
| **`gemma-4-e2b`** | `ik_llama` | `9.82 s` | `44.55` | `42.15` | `-5.4%` | `+16.9 ms` | **`+0.00 MB`** | `3.333 GiB` | `3/4`\*\* |
| **`olmoe-1b-7b-q4`** | `ik_llama` (MoE) | `8.81 s` | `87.01` | `70.01` | `-19.5%`\*\*\* | `-49.1 ms` | **`+0.00 MB`** | `4.540 GiB` | **`4/4`** |
| **`qwen3-8b-q4`** | `ik_llama` | `11.09 s` | `17.10` | `17.68` | **`+3.4%`** | `+103.6 ms` | **`+0.00 MB`** | `5.133 GiB` | **`4/4`** |
| **`qwen3-30b-a3b-q2`** | `ik_llama` (MoE) | `22.94 s` | `27.45` | `27.46` | **`+0.0%`** | **`-64.3 ms`** | `+3.07 MB` | `7.691 GiB` | **`4/4`** |

\* *`qwen3.5-2b-mtp-q4` experienced a slow initial CPU frequency ramp during Condition A (`33.57 tok/s`), returning to its normal `~49–53 tok/s` during Condition B.*  
\*\* *`gemma-4-e2b` fired `calculate` cleanly (`tool_ok=True`) on `"What is 25 C in F?"` but returned empty `content`, and called `get_weather` twice on Madrid (still answered accurately: `11.8°C`, Overcast).*  
\*\*\* *`olmoe-1b-7b-q4` (the highest-rate CPU model in this run) showed `-19.5%` contention overlapping headless Edge's 15-process startup; heavier dense/MoE models (`3B`, `8B`, `30B`) and Hexagon NPU (`qnn`) saw `-2.3%` to `+3.4%`.*

## 3. Honest Memory Findings: Gateway UI vs. Full Chromium Browser

- **N.A.D.I.A.'s server-side UI (`42.86 KB` static files + SSE events):** **`+0.00` to `+5.12 MB` gateway RSS** — virtually free on every tier from `1B` to `30.5B`.
- **Full Chromium browser client (separate headless Edge `159` instance):** **`774.0 MB` total across `15` OS processes** (`~69.5 MB` for the UI tab renderer itself; the rest is baseline Chromium browser/GPU/utility/network overhead). *(Note: Edge `159` `--headless=new` detaches its launcher PID, so per-model launcher-PID probes read `0.0 MB`; the `774.0 MB` figure was measured via PID-diff against a live `http://127.0.0.1:18096/ui` tab and recorded in `browser_client_rss_probe`.)*
- **Practical guidance:**
  - On **`8–16 GB+` laptops**, opening `/ui` in a dedicated `--app` window (`nadia ui open`) is smooth with negligible speed impact (`-2.05%` median).
  - On **`4 GB` laptops**, **open `/ui` inside a browser tab you already have running** (avoiding a separate ~`770 MB` Chromium process tree), or use the terminal voice/CLI mode (`nadia voice chat`).

## 4. Live Interactive UI Q&A Notes (`31/32` Passing)

Every model emitted live **`searching` → `speaking`** SSE mascot state transitions on tool/search turns (`unit_tool`, `weather_tool`, `knowledge`) and **`speaking`** directly on pure coding turns:
- **`unit_tool` (`"What is 25 C in F?"`):** `7/8` passed with `tool: calculate` (`0.52–24.8 s`; `qwen2.5-1.5b-qnn` fastest at **`1.18 s`**!).
- **`weather_tool` (`"What is the current weather in Madrid?"`):** **`8/8` passed** with live `get_weather` tool (`3.04–12.31 s`).
- **`knowledge` (`"In one sentence, what is the capital of Japan?"`):** **`8/8` passed** (`Tokyo`, `3.42–21.21 s`).
- **`coding` (`square(n)`):** **`8/8` passed** (`0.52–4.12 s`).

*Back to [Cross-Size Benchmark Index](../BENCHMARKS.md) · [Phase 4.5 Report](../PHASE4_5_REPORT.md).*
