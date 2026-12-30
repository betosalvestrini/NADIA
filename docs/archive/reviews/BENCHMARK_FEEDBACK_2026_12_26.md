# N.A.D.I.A. — Feedback on the 26 December 2026 Benchmark Update

## Executive summary

The latest benchmark update is a meaningful improvement over the previous release. The strongest progress is not simply higher throughput: the reports increasingly explain the conditions behind the results, isolate configuration trade-offs, and distinguish inference measurements from end-to-end assistant behaviour.

The most convincing new evidence is:

- **1.5B QNN:** a repeated five-run result with a median decode rate of 61.39 tokens/s and a narrow observed range, plus a gateway streaming test.
- **3B:** a controlled five-run ablation that quantifies the memory-versus-prefill trade-off of disabling weight repacking.
- **8B:** a useful demonstration that Qwen3 8B can run on the tested 15.6 GiB Snapdragon X Plus system with approximately 4.825 GiB peak RSS.
- **1B:** further evidence that the fastest backend depends on model size and workload; GPU execution is not automatically preferable.

Overall, the results support continued Phase 1 work and strengthen N.A.D.I.A.'s identity as a hardware-aware local inference and orchestration layer. They do **not** yet validate the complete everyday-assistant vision or the physical 4 GB hardware target.

## 1. Review by model and benchmark

### 1.1 1B — useful routing evidence, but repeat the tests

The reported CPU result reaches approximately 92.38 tokens/s decode, compared with approximately 31.02 tokens/s on Adreno OpenCL.

This supports an important architectural principle: backend selection should be model- and workload-aware. A GPU is not inherently faster than a CPU, particularly for very small models where execution overhead and hardware utilisation can dominate.

**Feedback**
- Keep this result as evidence supporting hardware-aware routing.
- The reported runs use a single repetition (`-r 1`). Repeat the comparison before presenting the numbers as stable performance claims.
- Record the exact model, context, thread count, backend settings, warm/cold state and device power/thermal conditions.

### 1.2 1.5B — strongest NPU evidence in this update

The new QNN report provides a five-run median decode result of approximately **61.39 tokens/s**, with a narrow observed range of approximately 61.33–62.09 tokens/s. It also documents a gateway test with 48 streamed token chunks and approximately 71.2 ms internal time to first token after model loading.

This is substantially more useful than relying on a single measurement. The near-native QNN throughput evidence is encouraging and supports the claim that N.A.D.I.A.'s integration can add orchestration without imposing a large throughput penalty in the tested configuration.

There is, however, an important end-to-end qualification: the gateway Optical Recall test reports **2/3**, while the standalone test reports **3/3**.

**Feedback**
- Preserve the repeated QNN benchmark as a key result.
- Distinguish model-load time, warm inference time, time to first token, and streaming behaviour.
- Investigate why the gateway recall result differs from the standalone result. The gateway path must be tested as a complete workflow, not inferred from component-level success.
- Verify request locking, concurrent requests, cancellation, error propagation and stream termination before describing the gateway as production-ready.
- Reconcile the current Phase 1 summary with the newer report: the detailed report documents SSE streaming, while the Phase 1 report still describes QNN as non-streaming JSON and lists streaming as unfinished.

### 1.3 3B — the most useful controlled experiment

The new five-run ablation is one of the strongest additions because it changes a setting at a time and reports the median and range. It explains a real engineering trade-off rather than simply presenting a winning configuration.

The reported comparison is:

| Metric | Repacking on | Repacking off |
|---|---:|---:|
| Peak RSS | 4.146 GiB | 2.275 GiB |
| Prompt throughput | 176.06 tok/s | 68.52 tok/s |
| Decode throughput | 34.54 tok/s | 34.96 tok/s |
| Model load | 2.31 s | 1.58 s |

In this tested configuration, disabling repacking reduces peak RSS by approximately **1.87 GiB** and slightly improves measured decode throughput, but reduces prompt throughput substantially. This is a valuable result for memory-constrained systems, especially where decode performance matters more than prompt ingestion.

The same-client Ollama comparison is also stronger than the older cross-configuration comparison. The tested N.A.D.I.A. configuration reports approximately 34.96 tok/s decode versus 22.01 tok/s for Ollama, with lower peak memory. This is encouraging, but it should remain scoped to the specific model, device, runtime versions and settings tested.

**Feedback**
- Make the memory-versus-prefill trade-off explicit in the benchmark index and project documentation.
- Present repacking as a selectable policy or routing decision where appropriate, rather than assuming one configuration is universally best.
- Keep the comparison with Ollama tightly scoped to equivalent model files, quantisation, context, cache state, parallelism and measurement method.
- Avoid general claims that N.A.D.I.A. is faster than Ollama based on this one workload.
- Update older headline figures in the cross-size index and Phase 1 report so they do not conflict with the new controlled report.

### 1.4 8B — promising feasibility demonstration, not yet a fair superiority comparison

The report demonstrates Qwen3 8B running on the tested Snapdragon X Plus system with approximately:

- 4.825 GiB peak RSS.
- 2.36 seconds model-load time.
- 6.65 tokens/s decode in the long-context recall test.
- 3/3 recall in the N.A.D.I.A. configuration.

This is a useful practical milestone for a 15.6 GiB machine. It shows that the model can be made usable within the memory envelope of the tested host.

The comparison against raw `llama-server` is not yet a clean quality comparison: the N.A.D.I.A. configuration disables Qwen3 thinking output while the raw configuration has thinking enabled. The configurations also differ in memory and execution settings. Those differences can affect both latency and recall.

**Feedback**
- Retain the result as a model-size and usability demonstration.
- Do not present the 3/3 versus 0/3 recall result as evidence of superior retrieval until the prompts, thinking settings, context, tools and evaluation conditions are equivalent.
- Repeat throughput and memory measurements across multiple runs.
- State clearly that this is a 15.6 GiB host result. It does not prove that an 8B model runs within a 4 GB physical memory budget.

## 2. Benchmark methodology — progress and remaining work

The move toward controlled five-run experiments, medians, ranges and one-variable-at-a-time ablations is excellent. This is the direction the entire benchmark suite should follow.

Recommended common benchmark record:

- Device and operating-system details.
- CPU, GPU and NPU identifiers and driver/runtime versions.
- Model name, exact model file, quantisation and file hash.
- Context length, prompt and generated-token counts.
- Backend and all relevant runtime flags.
- Thread count, batch size, parallel slots and KV-cache type.
- Repacking, caching and memory-management settings.
- Cold versus warm state and cache-reset procedure.
- Number of repetitions, individual observations, median and spread.
- Peak RSS and, where available, system-wide memory pressure.
- Temperature, power mode and evidence of thermal throttling.
- Errors, timeouts, OOM events and incomplete runs.

Keep the following measurements separate:

1. **Prompt processing throughput** — prompt tokens processed per second.
2. **Decode throughput** — generated tokens per second.
3. **Time to first token** — measured at the client and, separately, internally where useful.
4. **Model load time** — distinguish process startup from model loading.
5. **Peak memory** — identify whether this is process RSS, peak RSS, allocator usage or system-wide memory.
6. **End-to-end latency** — include routing, retrieval, tool execution and response generation.
7. **Task quality** — correctness and task completion, not just tokens per second.

A short `llama-bench` run, a cold HTTP request, a warm cached request and a long-context recall test are different experiments. The benchmark index should label them clearly and avoid combining their numbers into a single performance narrative.

## 3. Documentation and consistency issues

These are primarily publication and traceability issues, not reasons to dismiss the new results.

### 3.1 Synchronise the Phase 1 report and benchmark index

The detailed 1.5B report now documents SSE streaming, while the Phase 1 report still describes QNN as non-streaming JSON and lists streaming as unfinished. Update the summary to reflect the newer implementation, while retaining any unverified concurrency or reliability work as open items.

The 3B cross-size index and Phase 1 report also retain older figures, including approximately 2.266 GB / 74.36 tok/s. The new controlled report presents a different configuration and results, including 2.275 GiB peak RSS and 68.52 tok/s prompt throughput for the no-repack configuration. Label historical results and current controlled results separately, and identify the configuration associated with each number.

### 3.2 Explain units and measurement definitions

Use consistent units and define them. In particular:
- Distinguish GB from GiB.
- State whether memory means process RSS, peak RSS, virtual memory or system-wide usage.
- State whether throughput is prompt processing or token generation.
- Avoid comparing measurements produced by different tools or measurement boundaries without explaining the difference.

### 3.3 Make claims match the evidence

Use scoped language such as:
- “Near-native QNN throughput in the tested configuration.”
- “Reduced peak RSS in the tested 3B no-repack configuration.”
- “Qwen3 8B ran on the tested 15.6 GiB host.”

Avoid broader claims such as “zero overhead,” “always faster,” or “8B runs on 4 GB” unless the evidence directly establishes them.

## 4. Physical 4 GB objective remains a separate milestone

The original low-memory goal is important enough that it should have its own explicit validation gate.

Simulating memory pressure on a 15.6 GiB host is useful for investigating behaviour, but it is not equivalent to running on a physical 4 GB Linux device. Differences include kernel memory, filesystem cache, drivers, reserved memory, allocator behaviour, swap configuration and competing services.

The physical-device test should record:
- Actual installed and usable RAM.
- Kernel and system memory overhead.
- Swap configuration and swap-in/swap-out activity.
- Peak process and system memory.
- OOM events and stalls.
- Sustained decode throughput and latency over the target duration.
- Thermal behaviour and stability.
- Whether the assistant remains responsive while other household services are running.

Keep the 4 GB target marked as **not yet physically validated** until the agreed test passes on actual hardware. The previously stated gate of at least 6 tok/s over 30 minutes without OOM or severe swap stalls is a useful measurable acceptance criterion, provided the exact model, quantisation and workload are specified.

## 5. Recommended next steps

Prioritise these before expanding the scope of Phase 1:

1. **Reconcile documentation.** Update the benchmark index and Phase 1 report with the new QNN and 3B results, clearly marking superseded figures and configurations.
2. **Repeat single-run tests.** Apply the five-run methodology to the 1B and 8B measurements.
3. **Complete gateway validation.** Investigate the 2/3 Optical Recall result and test streaming, concurrency, cancellation and error handling end to end.
4. **Standardise benchmark records.** Use a consistent machine-readable record format and preserve raw run outputs.
5. **Validate the physical 4 GB target.** Treat this as a distinct hardware milestone, not an extrapolation from memory-pressure simulation.
6. **Add an assistant-level benchmark.** Measure successful task completion across inference, memory retrieval and tool execution, including answer quality and end-to-end latency.

## 6. Strategic takeaway

The strongest emerging idea behind N.A.D.I.A. is not that one backend or one configuration is always fastest. It is that a runtime can make better decisions for the hardware and task available.

The new 3B ablation demonstrates why this matters: a configuration can save nearly 1.87 GiB while preserving decode speed, but it pays for that with much slower prompt processing. The 1B results show that CPU can beat GPU for a small model, while the 1.5B QNN results show that an NPU can provide strong throughput when the workload and hardware are suitable.

That points toward a more distinctive product proposition:

> N.A.D.I.A. adapts model execution, memory use and available hardware to provide the best practical local-AI experience for a given device and task.

The next proof point should therefore be an end-to-end household or everyday workflow that uses local inference, hardware-aware routing, memory retrieval and a tool, and then measures whether the task was completed correctly, reliably and quickly.

## Final verdict

**The latest benchmark release is materially stronger than the previous one.** The 1.5B QNN repeated test and 3B controlled ablation are particularly valuable. They provide better evidence for N.A.D.I.A.'s hardware-aware runtime approach and show useful engineering trade-offs.

The results justify continuing and completing the current Phase 1 work. They do not yet establish production-grade reliability, consistent end-to-end memory retrieval, or the physical 4 GB target.

The recommended course is to consolidate and validate Phase 1 rather than rush into a wider feature set. N.A.D.I.A. is moving in a promising direction; the next step is to make the evidence as repeatable and end-to-end as the architecture is becoming.
