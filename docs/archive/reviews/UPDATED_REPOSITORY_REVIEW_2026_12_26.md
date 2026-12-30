# N.A.D.I.A. — Updated Repository Review

**Review date:** 2026-12-26  
**Repository:** https://github.com/betosalvestrini/NADIA  
**Reviewed branch:** `main`  
**Latest benchmark artifact commits visible in the reviewed files:** Phase 2 closure `a7d1c45`; Phase 1/2 final `95a33c2`; Phase 3 `39b835d`.

## Executive verdict

N.A.D.I.A. has made substantial progress. The current repository supports three meaningful claims on the documented Windows 11 ARM64 Snapdragon X Plus host (15.60 GiB RAM):

1. **Phase 2 real-slot KV compression:** a KVT2 asymmetric, sink-protected transform compressed a real 432.2 MiB F16 `llama-server` KV slot to 59.36 MiB (**7.28×**) with 3/3 seeded fact recall in the direct slot experiment.
2. **Phase 3 CPU MoE streaming:** Qwen3-30B-A3B Q2_K reached **31.99 tok/s** at **8.209 GiB** process-tree RSS; OLMoE-1B-7B reached **89.97 tok/s** at **4.158 GiB**.
3. **BitNet efficiency:** BitNet b1.58 2B4T TQ2_0 reached **59.00 tok/s** on fresh prose and **57.34 tok/s** on code at approximately **1.41–1.43 GiB** RSS.

The most important qualification is that **the 7.28× KVT2 result is a direct real-slot experiment, while the full gateway save/restart/restore E2E test in the same closure artifact is still the earlier 3.81× configuration**. The report's statement that the KV compression gate passed at 7.28× is defensible as a direct slot codec/restore gate, but it should not be read as proof that the 7.28× configuration has passed the full gateway E2E path or broad quality validation.

The project is also explicit that Phase 2's general-prose speculative speedup target remains open, Phase 3 OpenCL MoE offload is blocked by upstream assertions, and the physical 4 GB Linux soak is still pending.

This review is based on current repository documentation, raw JSON artifacts, and the benchmark catalog. I did not execute the benchmarks, tests, or runtime.

## 1. Phase 2: real KV compression — major progress, precise scope matters

### 1.1 KVT2 result on a real KV slot

The final Phase 1/2 artifact records a 432.2 MiB F16 slot and the following KVT2 asymmetric sink-protected configurations:

| K/V configuration | Stored size | Ratio | Compression | Decompression | Seeded recall |
|---|---:|---:|---:|---:|---:|
| K 0.50 / 8-bit, V 0.25 / 4-bit | 84.85 MiB | 5.09× | 20.0 s | 2.08 s | 3/3 |
| K 0.35 / 8-bit, V 0.20 / 4-bit | 65.12 MiB | 6.64× | 15.7 s | 1.62 s | 3/3 |
| **K 0.50 / 4-bit, V 0.25 / 4-bit** | **59.36 MiB** | **7.28×** | **20.6 s** | **1.87 s** | **3/3** |
| K 0.25 / 8-bit, V 0.125 / 4-bit | 48.93 MiB | 8.83× | 10.6 s | 1.48 s | 2/3 |

This is a real milestone: the transform is applied to an actual `llama-server` KV slot, not just a synthetic tensor. KVT2 preserves 8 sink tokens and 64 recent tokens verbatim and applies asymmetric K/V budgets with randomized SVD.

### 1.2 Do not conflate direct codec validation with gateway E2E

The same closure JSON has a separate `gateway_e2e_kvtc` object:
- Codec: NKV2/KVTC, rank ratio 0.50, 8-bit.
- Original slot: 432.2 MiB.
- Stored file: 113.45 MiB (**3.81×**).
- Save API wall time: 62.06 s.
- Restore API wall time: 3.15 s.
- Warm restored query: 7.51 s.
- Recall: 3/3.
- Session deletion: verified.

That gateway test is not the 7.28× KVT2 configuration. Thus:
- **Direct real-slot KVT2:** 7.28×, 3/3.
- **Gateway save/restore E2E:** 3.81×, 3/3.

The roadmap and Phase 2 report should make this distinction prominent. The roadmap currently says the 7.28× KV disk-reduction gate passed, which is fair if the gate is explicitly the direct real-slot compression/restore test. It should not imply that the 7.28× setting has already passed the gateway cold-restart workflow.

### 1.3 There is a sharp quality cliff above the successful point

In the NKV2 closure sweep:
- 3.81×: 3/3 recall.
- 6.97×: 0/3.
- 12.03×: 0/3.
- 22.04×: 0/3.

In the KVT2 final sweep:
- 5.09×, 6.64×, and 7.28×: 3/3.
- 8.83×: 2/3.

The KVT2 improvement is real, but the result is still based on only three seeded facts. The 7.28× point is the best demonstrated operating point in this narrow sweep, not yet proof of broad semantic retention across long conversations.

**Recommendation:** Keep 7.28× as a measured direct-slot result. Add a full gateway E2E run at the exact KVT2 7.28× parameters, then broaden quality evaluation with many facts at different context positions, multi-turn conversations, summaries, structured outputs, and answer comparisons against uncompressed F16.

### 1.4 Compression cost is material

The 7.28× KVT2 operation takes 20.6 seconds to compress and 1.87 seconds to decompress. Earlier NKV2 direct-slot cases took much longer (including a 3.81× run at about 205.7 seconds). This is not a negligible synchronous operation.

For a personal assistant, checkpoint compression could run in the background. The runtime should expose progress, cancellation, atomic writes, crash recovery, and a user-visible latency budget. Measure CPU contention and the time during which a conversation is blocked.

### 1.5 Production-default conclusion is sensible

The Phase 2 report notes that q4_0 + NKV1 produced approximately the same stored size as NKV2 at 3.81×, with much faster save time and 3/3 recall. Its recommendation to keep **q4_0 + NKV1 as the practical default** while treating KVT2 as an advanced compression path is sensible. Do not make the most aggressive codec the default until it has stronger quality and reliability evidence.

## 2. Speculative decoding: useful workload-specific gains, general target still open

### 2.1 `ngram-mod` is the strongest measured CPU win

The current Phase 2 report's controlled 3B comparison uses the same host, model, context, output length, one warm-up and five measured runs:
- Fresh prose baseline (Phase 1.5, no speculation): 33.22 tok/s.
- Fresh prose with `ngram-mod`: 28.66 tok/s (`q8_0`) or 27.22 tok/s (`q4_0`).
- Code editing baseline: 32.86 tok/s.
- Code editing with `ngram-mod q8_0`: **50.79 tok/s**, a **1.55× / +54.6%** improvement, with 115/115 draft tokens accepted and about 0.073 GiB additional RSS.

This supports workload-aware routing: keep speculation off for fresh prose and enable `ngram-mod` for the tested repetitive code-editing workload. The 100% acceptance result is prompt-specific, so broaden the prompt set before generalizing.

### 2.2 Native MTP is integrated but slower on the tested CPU

The Phase 2 closure artifact reports Qwen3.5-2B-MTP:
- `spec=none`: 46.58 tok/s fresh and 46.16 tok/s code.
- `draft-mtp n=2`: 30.59 tok/s fresh and 34.85 tok/s code.
- `draft-mtp n=4`: 23.21 tok/s fresh and 27.65 tok/s code.

The MTP path runs, but it regresses throughput on this unified-memory CPU. This is a useful negative result: more draft computation does not necessarily reduce end-to-end latency when memory bandwidth is the bottleneck.

### 2.3 The original speculation gate remains open

The roadmap correctly says the 2.5–4.24× general-prose target is not met. The measured `ngram-mod` gains are 1.53–1.55× on 3B code editing and up to 1.75× peak on 8B code editing; MTP and F16 EAGLE-3 regress in the tested CPU setup. Native C++ SubTernary or a different hardware target remains future work.

## 3. BitNet: very strong efficiency, task quality still needs validation

The Phase 1/2 final artifact (`95a33c2`) records BitNet b1.58 2B4T TQ2_0:
- Fresh prose: 59.00 tok/s median, 148.31 prompt tok/s, 1.413 GiB peak RSS.
- Code workload: 57.34 tok/s median, 152.43 prompt tok/s, 1.429 GiB peak RSS.
- Five measured runs are present for each case.

This is an excellent speed/memory candidate for low-resource assistant workloads. However, the JSON's `sample_text` is truncated, so the artifact itself does not establish answer quality. The prior review's observation of malformed captured code output should be followed up with a dedicated task-quality suite rather than inferred from throughput.

Add tests for instruction following, factual recall, code execution/compilation, structured JSON, multilingual output, and refusal/abstention behavior. Compare against a stronger small-model baseline on the same prompts.

## 4. Phase 3: CPU mmap MoE gate passed on the stated reference host

The Phase 3 report and raw artifact (`39b835d`) show:

| Model/configuration | Median decode | Peak process-tree RSS | Load |
|---|---:|---:|---:|
| OLMoE-1B-7B Q4 CPU mmap | 86.31 tok/s | 4.154 GiB | 1.98 s |
| **OLMoE-1B-7B Q4 SATA `-ub 256`** | **89.97 tok/s** | 4.158 GiB | **0.89 s** |
| Qwen3-30B-A3B Q2_K CPU mmap | 30.70 tok/s | 8.317 GiB | 5.14 s |
| **Qwen3-30B-A3B Q2_K SATA `-ub 256`** | **31.99 tok/s** | **8.209 GiB** | **2.95 s** |

The Qwen3-30B-A3B model has 30.5B total parameters and 3.3B active parameters. The 31.99 tok/s result exceeds the stated 8–15 tok/s Phase 3 target on the 15.60 GiB Snapdragon X Plus. OLMoE reaches 89.97 tok/s.

The storage-aware `-ub 256` configuration improves the medians and reduces Qwen3-30B-A3B variance (σ 3.52 to 1.53). The report records 76/76 tests passing across seven repositories and zero lint errors; this remains a repository-reported test result, not independently reproduced here.

### Important limitations

- 8.209 GiB process RSS does not mean the 30B model fits comfortably on an 8 GiB machine; OS and other application memory are additional.
- The raw benchmark JSON records `temperature_c: null`. The current evidence is repeated benchmark validation, not a sustained thermal soak.
- Both OpenCL MoE hybrid cases fail in upstream `ggml-opencl/repack.cpp` assertions. The CPU fallback is the correct behavior; GPU MoE offload remains blocked/unvalidated.
- The results do not prove dense-30B-equivalent reasoning quality. Active parameter count and throughput are not quality measures.

**Recommendation:** Keep Phase 3 marked passed for the documented CPU mmap throughput gate and hardware profile. Keep OpenCL offload, sustained thermal testing, and lower-RAM host coverage as explicit open items.

## 5. Current project status and roadmap

The current roadmap records:
- Phase 1 and 1.5 integration-tested, but Phase 1 acceptance is pending a 30-minute soak on a physical 4 GB Linux machine.
- Phase 2 implemented and hardware-validated with the KV compression threshold partial/passed at the documented 7.28× direct real-slot point; general-prose speculation target still pending.
- Phase 3 passed for the CPU mmap MoE gate on the 15.60 GiB Snapdragon X Plus.
- Phase 4 (dynamic optical recall and live voice I/O) remains planned: no real image OCR pipeline and no live STT/TTS pipeline yet.
- Phase 4.5 companion UI remains planned.

The Phase 2 report is no longer wholly stale: it now includes the KVT2 and BitNet closure evidence in its later sections. However, its opening verdict says the full gate remains open, its older scorecard still describes KVTC as synthetic-only, and the later sections document the new 7.28× real-slot result. This is understandable if the distinction is between the **KV compression sub-gate** and the **overall Phase 2 speculation/compiler gate**, but the report should say that explicitly and update the scorecard to avoid an apparent contradiction.

## 6. Highest-priority changes to make in the repository

1. **Clarify Phase 2 status at the top of `PHASE2_REPORT.md`:** state that the real-slot KV compression sub-gate passed at 7.28× / 3-of-3 seeded recall, while the overall speculation target remains partial/open.
2. **Update the Layer 4 scorecard:** replace “synthetic KVTC only” with the direct real-slot KVT2 result, while preserving the separate gateway E2E figure of 3.81×.
3. **Separate evidence classes everywhere:** direct slot codec test, gateway save/restore E2E, and cold-vs-warm recall timing are three different measurements.
4. **Add KVT2 7.28× to gateway E2E:** exact parameters, cold process restart, restore, recall, session cleanup, failure handling.
5. **Improve KV quality gates:** expand beyond three seeded facts and compare answers against the original F16 slot.
6. **Make compression asynchronous/recoverable:** 20.6 s save time needs progress, cancellation, atomic commit and recovery semantics.
7. **Keep workload-aware speculation:** default `none` for fresh prose; opt into `ngram-mod` only for workload classes with repeatable benefit.
8. **Add BitNet task-quality validation:** throughput and RSS are excellent, but quality is not yet demonstrated.
9. **Add sustained MoE tests and telemetry:** temperature is null in the current raw artifact; include thermal and memory-pressure soak runs.
10. **Keep physical 4 GB Linux acceptance separate:** Snapdragon X Plus results do not satisfy that gate.

## 7. Updated status table

| Area | Assessment |
|---|---|
| Phase 1 / 1.5 | Integration-tested on reference host; physical 4 GB acceptance still pending |
| Phase 2 session persistence (NKV1 q8/q4) | Gateway E2E demonstrated; q4_0 + NKV1 is the sensible practical default |
| Phase 2 KVT2 asymmetric real-slot compression | **7.28× direct real-slot result with 3/3 seeded recall**; 7.28× gateway E2E not yet shown |
| Phase 2 KV quality at higher compression | Clear quality cliff; broader validation required |
| Phase 2 speculation | `ngram-mod` useful for selected code workload; general-prose target not met |
| Native MTP | Integrated/tested, but slower on tested unified-memory CPU |
| BitNet b1.58 2B4T | Excellent speed/RSS; task-level quality suite needed |
| Phase 3 CPU mmap MoE | **Passed for 15.60 GiB Snapdragon X Plus benchmark gate** |
| Phase 3 OpenCL MoE | Blocked by upstream assertions; CPU fallback retained |
| Physical 4 GB Linux soak | Pending |
| Phase 4 OCR / live voice | Planned, not yet implemented as live pipelines |
| Phase 4.5 UI | Planned |

## Sources reviewed

- `docs/ROADMAP.md`
- `docs/PHASE2_REPORT.md`
- `docs/PHASE3_REPORT.md`
- `docs/benchmarks/phase2.md`
- `docs/benchmarks/results/README.md`
- `docs/benchmarks/results/snapdragon_x_plus_phase2_closure.json` (commit `a7d1c45`)
- `docs/benchmarks/results/snapdragon_x_plus_phase1_2_final.json` (commit `95a33c2`)
- `docs/benchmarks/results/snapdragon_x_plus_phase3.json` (commit `39b835d`)

**Scope limitation:** Reviewed current public raw Markdown and JSON artifacts. I did not execute tests, benchmarks, or application code, and did not inspect all implementation source across the seven repositories. Treat test totals and benchmark values as repository-reported until independently reproduced.
