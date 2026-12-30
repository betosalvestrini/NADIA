# N.A.D.I.A.: Project and Testing Feedback

*26 December 2026, commit `9ded11c`. Speed and memory figures are from the repo's `BENCHMARKS.md`; I did not run models or use Snapdragon hardware. I checked parts of the code and ran the main repo's unit tests (34 passed).*

## Overall view

**An early prototype that runs on one machine, but is not yet validated.** The direction is sound. The testing is not yet strong enough to support several of the "NADIA wins" claims.

## What is working well

- **Orchestrating existing engines** is far more achievable than building a new inference stack.
- **Defaulting to CPU over the integrated GPU** is supported by your own results.
- **NPU overhead is negligible:** 66.72 tok/s through NADIA vs 66.97 raw.
- **Testing is improving:** a thread sweep and an Ollama run with the same model file were added.
- **The Phase 1 report lists its own gaps,** such as QNN streaming and the missing BitNet test.

## Project feedback

- **Phase 1 is not complete by your own roadmap.** The gate is 6 tok/s or more with BitNet 2B4T or Llama 3.2 3B, on a 4 GB Linux host, for 30 minutes, with no out-of-memory kills or swap stalls. It has not been run.
- **The ambition is ahead of the evidence.** Measured models are about 1B to 3B. Nothing yet shows the 30B-class MoE goal or "frontier AI".
- **Seven repos add maintenance work early on.** At least pin them to tagged versions, as the report suggests.
- **Voice and document recall are early pieces.** Live OCR and speech are still Phase 4.

## How the tests are being conducted

| Problem | Why it matters | Change |
|---|---|---|
| `llama-bench` uses one run (`-r 1`) and 32 output tokens | Small differences may be noise | 5 runs, longer output, report median and range |
| Several settings change together | The cause of a gain is unknown | Change one setting at a time |
| Sessions had 3.94 GB and 7.59 GB free RAM | Results across sessions are not comparable | Record and control free RAM |
| Power mode and temperature are not recorded | Laptops slow down under both | Record them; stay plugged in |
| `llama-bench` figures are compared with API figures | They measure different things | Use one client for every tool |
| Different models are compared | It says nothing about the tool | Same model file, context and settings |
| Scripts for the recall and Ollama tests are not in the reproduce steps | Others cannot check them | Commit the scripts and raw logs |
| The failed 3B low-RAM test was removed | The picture looks better than the record | Restore it or rerun it |

## Claims to correct

### "48% less RAM than raw llama.cpp"

| 4K recall, Llama 3.2 3B | Peak RAM | Load | Prompt tok/s | Decode tok/s |
|---|---:|---:|---:|---:|
| Raw `llama-server` | 4.34 GB | 2.36 s | 126.09 | 15.38 |
| NADIA, repacking on | 4.14 GB | 3.88 s | 120.53 | 12.50 |
| NADIA, `--no-repack` | 2.27 GB | 1.59 s | 74.36 | 12.51 |

The saving comes from `--no-repack`, a standard llama.cpp flag. With repacking on, the saving is about 5%.

### "Raw wins decode because of repacking"

NADIA decodes at the same speed with repacking on or off. The gap has another cause. Test KV type (`f16` vs `q8_0`), threads and slot count.

### "NADIA CPU tuning is faster"

It depends on the model. It was faster on Qwen 1.5B, but slower than untuned on Llama 1B (72.33 vs 92.38 tok/s) and Llama 3B (38.52 vs 41.61 tok/s).

### "Optical recall improves 2/3 to 3/3"

- No OCR is involved in the search: it matches query words against page summaries and tags.
- The 2/3 baseline was truncated, so the model may not have seen everything.
- Call this a text index test until real images and OCR are used.

### "NADIA wins against Ollama"

The 4K test with the same model file is useful. State Ollama's settings. Remove the NPU row (different model) and the short-prompt row (different measuring tools).

## Code points still open

- `htp_ready` becomes true if the NPU library file merely exists.
- QNN results are always labelled as NPU, so the label proves nothing.
- The report proposes enabling prompt caching, but llama.cpp `b13721` already enables it by default. Measure warm prompts before changing anything.
- The unit tests finish in seconds and do not show that real models load and answer.
- Your screenshot showed NPU decode of 13.9 to 24.6 tok/s; the benchmark file shows 56 to 67. Explain the difference.

## Suggested test procedure

1. **Record the setup:** commit, engine and build, model file hash, full command, free RAM, power mode.
2. **Run each case 5 times.** Report cold start separately from warm runs.
3. **Use fixed prompts** at short and 4K lengths, with 256 output tokens.
4. **Compare through one client:** NADIA, raw llama.cpp and Ollama.
5. **Measure:** load time, time to first token, prompt tok/s, decode tok/s, peak RAM.
6. **Check quality** with a set of at least 20 questions with known answers.
7. **Keep every result,** including failures.

Result template:

| Case | Runs | TTFT | Prompt tok/s | Decode median (min–max) | Peak RAM | Correct |
|---|---:|---:|---:|---:|---:|---:|
| | | | | | | |

## Next steps, in order

1. Fix the claims above in the report.
2. Commit a single benchmark script.
3. Rerun the comparisons with it.
4. Verify real NPU use with profiling.
5. Pass the 4 GB Linux gate.
6. Then start Phase 2.
