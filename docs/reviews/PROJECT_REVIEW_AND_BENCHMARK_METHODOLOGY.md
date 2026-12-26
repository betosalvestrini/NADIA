# N.A.D.I.A. — Project Review and Benchmark Methodology

**Purpose:** Technical feedback on the project, the reported Phase 1 results, and recommendations for how testing should be conducted and documented.

**Review scope:** This is a documentary review of the project material discussed in this conversation. It is not an independent execution or reproduction of the benchmarks.

---

## 1. Executive summary

N.A.D.I.A. has a credible and valuable technical direction: a modular, hardware-aware local AI runtime and assistant platform intended to make useful local models practical on constrained or older hardware.

The reviewed Phase 1 material shows meaningful progress in:

- Native inference-runtime integration.
- CPU configuration and memory-aware deployment decisions.
- Qualcomm QNN/Hexagon NPU execution.
- Adreno GPU execution through OpenCL.
- A modular package/repository structure.
- An OpenAI-compatible gateway and early web-search/tool integration.
- Early optical-memory and retrieval experiments.

The strongest result is not one headline tokens-per-second figure. It is the evidence that N.A.D.I.A. can add hardware discovery, configuration, model management and an API layer while retaining near-native throughput in the documented QNN comparison.

The evidence supports positioning N.A.D.I.A. around **appropriate hardware selection, memory efficiency, reliability and useful assistant capabilities**—not a blanket claim that it is faster than every native runtime or competitor.

### Overall assessment

- **Phase 1 implementation:** substantial progress.
- **Phase 1 acceptance:** not fully demonstrated by the reviewed evidence.
- **Recommendation:** complete a focused Phase 1.5 validation and hardening milestone before formally closing Phase 1.

A feature can be implemented while its acceptance criterion remains unverified on the required target hardware. The project documentation should make that distinction explicit.

---

## 2. Architecture and service boundaries

The service-oriented direction is sensible. Treating capabilities as separately testable packages/services makes it easier to replace backends, isolate platform-specific dependencies and evolve the system without coupling every feature to the main orchestrator.

The documentation should distinguish five maturity levels:

1. **Package exists:** the module/repository is present and installable.
2. **Contract validated:** its public interface and expected inputs/outputs are tested.
3. **Component validated:** its implementation works against its dependencies.
4. **End-to-end validated:** a real user workflow succeeds through the complete path.
5. **Production-hardened:** failure handling, concurrency, resource cleanup, security and sustained operation have been tested.

An import smoke test is valuable, but it does not prove that a service is complete. For example, a voice package may have a valid interface while speech-to-text and text-to-speech pipelines remain future work. The same applies to vision/OCR and optical memory.

### Architectural recommendations

- Keep hardware-specific code behind explicit backend adapters.
- Define stable, versioned interfaces between services.
- Keep the orchestrator responsible for policy and coordination, not low-level inference implementation.
- Make resource ownership explicit: model handles, accelerator contexts, memory reservations and request queues should have clear owners and cleanup paths.
- Ensure every accelerator backend has a reliable CPU fallback where technically possible.
- Record why a backend was selected, not only which backend was selected.
- Distinguish backend states: `DETECTED`, `AVAILABLE`, `INITIALISING`, `READY`, `BUSY`, `DEGRADED`, `FAILED` and `UNAVAILABLE`.

The router should not consider a provider ready merely because it is installed. It should verify that the provider can initialise and execute a representative workload.

---

## 3. Review of reported benchmark results

The observations below refer to values in the reviewed benchmark/report material. They are not independently reproduced measurements.

### 3.1 CPU configuration

The reviewed report documents a Qwen 2.5 1.5B comparison in which the N.A.D.I.A.-selected CPU configuration achieved approximately **65.87 tokens/s**, versus approximately **46 tokens/s** for a raw configuration.

This is encouraging, but the configurations changed more than one variable, including thread count, Flash Attention and KV-cache settings. The result supports this conclusion:

> The selected N.A.D.I.A. configuration outperformed the particular raw baseline in this workload.

It does not isolate the contribution of any individual tuning parameter.

The reviewed Llama 3.2 1B results also show that the untuned configuration can outperform the selected configuration. This is useful evidence that a universal tuning profile would be inappropriate.

**Recommendation:** build a model/backend/configuration recommender. It should select from measured profiles and hardware constraints, while retaining a safe fallback profile when no reliable measurement exists.

### 3.2 Qualcomm Hexagon NPU / QNN HTP

The documented native ONNX Runtime comparison reports approximately:

| Metric | Native runtime | N.A.D.I.A. |
|---|---:|---:|
| Decode throughput | 66.97 tok/s | 66.72 tok/s |
| Model loading | 2.96 s | 2.54 s |
| Process RSS | 1.922 GB | 1.928 GB |

The throughput difference is approximately **0.37%**. The most defensible description is **near-native throughput parity in this run**.

This is a strong integration result: the additional N.A.D.I.A. layer appears to retain the native runtime's throughput in the tested configuration.

Avoid describing this as proof of zero overhead. A single or small number of runs cannot establish that across different models, prompts, context lengths or concurrent requests.

The separate screenshot reports lower generation figures (approximately **13.9–24.6 tok/s**) for a Qwen 2.5 1.5B QNN workload. This may be a different model, benchmark mode, prompt, generation configuration or measurement method. It should not be compared directly with the approximately 66.7 tok/s result until the workload definitions are reconciled.

**Recommendation:** publish a backend test matrix containing model name and hash, quantisation, runtime/provider version, prompt length, generated token count, warm/cold state and exact measurement method.

### 3.3 Adreno GPU

The reviewed material documents Adreno execution through OpenCL and notes that Vulkan remains opt-in because shader initialisation hangs on the tested driver.

Keeping an unstable backend opt-in is the correct engineering decision. A backend should not be enabled by default merely because a provider exists.

The documented results show that Adreno is not consistently faster than CPU execution for the tested models. This is not necessarily a failure. Integrated GPU performance depends on kernels, quantisation, memory bandwidth, transfer overhead and workload shape.

**Recommendation:** the router should choose the backend based on measured expected performance and resource cost, not a fixed preference order such as NPU → GPU → CPU. It should also account for availability, thermal state, memory pressure and reliability.

### 3.4 N.A.D.I.A. versus Ollama and raw llama.cpp

The reviewed report includes a same-model Llama 3.2 3B Q4, 4K-context comparison:

| Runtime | Decode throughput | Peak process RSS |
|---|---:|---:|
| N.A.D.I.A. | 12.51 tok/s | 2.266 GB |
| Portable Ollama | 8.02 tok/s | 2.495 GB |
| Raw llama.cpp | 15.38 tok/s | 4.342 GB |

For this documented workload, N.A.D.I.A. reports higher throughput than Ollama and lower process RSS than both comparison configurations.

This is encouraging, especially for constrained-memory operation. However, the raw llama.cpp configuration uses different settings, and the report notes that raw llama.cpp can be faster when more memory is available.

The fairest conclusion is:

> N.A.D.I.A. shows a promising throughput/memory trade-off in this particular constrained-memory workload.

Do not claim that N.A.D.I.A. is generally faster or more memory-efficient than Ollama or llama.cpp without a broader, controlled test matrix. The report also notes that Ollama performs better on a warm prefix-cache workload. Keep that result visible because it identifies a real optimisation opportunity.

### 3.5 Low-memory stress testing

The reviewed report describes a 3B Q4 model test under low available-memory conditions, with very high memory pressure and poor generation throughput.

This is a useful negative result. A deployment planner should be able to reject a technically loadable model when remaining memory headroom is inadequate or performance is unusable.

However, reducing available memory on a machine with approximately 15.6 GB total RAM is not equivalent to testing on a physical 4 GB device. The distinction must be explicit.

The material also contains differing decode figures (approximately **0.66 tok/s** in one field and **0.31 tok/s** in a gate result). The measurement definitions and calculation should be reconciled.

**Recommendation:** keep simulated memory-pressure tests, but label them as simulations. Add physical-device validation on a genuine 4 GB Linux machine before claiming the 4 GB acceptance criterion has been met.

### 3.6 Optical memory / retrieval experiment

The reviewed report describes an early retrieval experiment in which prompt size fell from approximately **3,974 tokens to 111 tokens**, while the small test's recall score improved from **2/3 to 3/3**. It also reports retrieval latency of approximately **10.12 ms**.

This is a promising direction. Retrieving relevant information from an indexed history can reduce the need to place entire conversations into the model context.

The current sample is too small to support a broad accuracy claim. Three questions are a smoke test, not a statistically meaningful retrieval evaluation. The report also identifies incomplete integration into the CLI and gateway.

**Recommendation:** create a fixed evaluation set of at least 100–500 questions across different history lengths and difficulty levels. Measure recall@k, precision@k, answer correctness, source fidelity, retrieval latency and token reduction. Include questions for which the correct result is “no relevant information found”.

### 3.7 Web search and grounded answers

The reviewed material demonstrates that the search path can retrieve information and return citations. It also records an example where the small model added an unsupported statement despite receiving relevant sources.

This is an important distinction: retrieval success does not guarantee grounded generation.

**Recommendation:** evaluate retrieval and answer generation separately. Check whether factual claims are supported by retrieved passages, whether citations support the adjacent claim, and whether the model appropriately abstains when evidence is missing.

---

## 4. How testing is currently being conducted

Based on the reviewed documentation, testing includes several useful layers:

- Unit and package-level tests.
- Standalone package import/smoke tests.
- Hardware/provider detection and readiness checks.
- Native-runtime versus N.A.D.I.A. comparisons.
- CPU, GPU and NPU inference experiments.
- Model-loading and memory measurements.
- Low-available-memory stress tests.
- OpenAI-compatible gateway and web-search tests.
- Early retrieval/optical-memory experiments.
- Cross-platform/CI work described in the project documentation.

The report records **57 passing tests, zero lint errors and testing across seven repositories**. These are positive software-quality indicators.

They should nevertheless be interpreted carefully:

- A passing unit test does not prove hardware execution.
- Provider readiness does not prove that a particular model executed on that provider.
- A successful inference does not prove sustained stability.
- Process RSS does not necessarily include every accelerator allocation or shared system buffer.
- A simulated memory limit is not a physical low-RAM device.
- A single benchmark repetition is not a robust performance estimate.
- A smoke test for a service contract is not an end-to-end feature test.

The test report should identify which category each result belongs to.

---

## 5. Recommended benchmark methodology

### 5.1 Separate benchmark classes

Keep different questions separate rather than combining all measurements into one leaderboard.

| Benchmark class | Question answered |
|---|---|
| Runtime performance | How fast does a given backend execute this model? |
| Orchestration overhead | What does N.A.D.I.A. add compared with the native runtime? |
| Resource efficiency | How much RAM and accelerator memory does the workload consume? |
| Deployment suitability | Can the workload run within a specified device budget? |
| Reliability | Does it remain healthy under sustained and concurrent use? |
| Assistant quality | Does the complete assistant complete useful tasks correctly? |
| Retrieval quality | Does memory/search retrieve relevant evidence accurately? |

### 5.2 Control the variables

For every direct CPU/GPU/NPU or runtime comparison, hold constant as many variables as possible:

- Exact model file and cryptographic hash.
- Quantisation and model conversion.
- Prompt text and prompt token count.
- Generated token count or stopping condition.
- Context length.
- Sampling parameters.
- Batch size and micro-batch size.
- Thread count where applicable.
- KV-cache type and size.
- Flash Attention setting.
- Runtime and backend versions.
- Power mode and performance profile.
- Warm/cold model and cache state.

If a variable must differ because a backend does not support the same feature, record it and classify the comparison as non-identical.

### 5.3 Repetition and reporting

For routine performance tests:

1. Perform at least one warm-up run.
2. Run at least five measured repetitions; use more for noisy results.
3. Report median, minimum, maximum and standard deviation or interquartile range.
4. Preserve individual run results rather than storing only the average.
5. Record failed, timed-out and OOM runs; do not silently discard them.
6. Use the same test protocol for every runtime in a comparison.

For sustained tests, use a separate protocol with longer duration rather than treating repeated short runs as a substitute.

### 5.4 Record prompt processing and generation separately

Report at least:

- Prompt processing throughput (tokens/s).
- Decode throughput (tokens/s).
- Time to first token.
- Total request latency.
- Prompt tokens and generated tokens.
- Model loading time.
- Warm and cold results.

Prompt processing and decode are different workloads. Do not combine them into one “tokens/sec” figure.

### 5.5 Measure memory properly

Record:

- Process RSS and peak RSS.
- System-wide available memory before, during and after the test.
- Peak system memory pressure.
- Swap use and swap-in/swap-out activity.
- Accelerator-specific memory, when exposed by the driver/runtime.
- Model file size separately from runtime memory.
- Memory before model load, after load and during generation.

State whether GB means decimal gigabytes or GiB. Define the denominator for every memory-pressure percentage.

RSS alone is not a complete measure of total accelerator memory use, particularly where allocations are shared or managed outside the process.

### 5.6 Measure sustained behaviour

Add 10-minute and 30-minute tests, with the 30-minute test used for any acceptance criterion that explicitly requires it.

Capture:

- Throughput over time.
- Temperature and thermal-throttling indicators where available.
- CPU/GPU/NPU utilisation where exposed.
- System memory pressure.
- Power draw or energy per generated token where measurable.
- Errors, restarts, hangs and OOM events.

A short benchmark demonstrates peak capability. A sustained benchmark demonstrates whether the device can deliver that capability reliably.

---

## 6. Proposed standard test matrix

Start with a small, repeatable matrix and expand it as more hardware becomes available.

| Dimension | Minimum test cases |
|---|---|
| Hardware | Reference Snapdragon X Plus; genuine 4 GB Linux device; one additional x86-64 system |
| Execution | CPU; Adreno/OpenCL where supported; QNN/HTP where supported |
| Models | At least one 1B-class and one 3B-class model |
| Context | 512, 2K and 4K; larger contexts where device memory permits |
| State | Cold start; warm start; repeated requests |
| Load | Single request; concurrent requests |
| Duration | Short benchmark; 10-minute soak; 30-minute acceptance test |
| Memory | Normal operation; constrained-memory simulation; physical low-RAM device |
| API | Non-streaming; streaming; timeout; cancellation; concurrent clients |
| Failure | Backend unavailable; model load failure; OOM; interrupted request |

Not every device supports every backend. Mark unsupported combinations as `N/A` with a reason rather than as failures.

---

## 7. Router evaluation: prove that hardware selection is intelligent

The router is central to N.A.D.I.A.'s identity. It should be evaluated as a decision-making component, not only as a hardware detector.

For every routing decision, log:

- Available backends.
- Backend health/readiness.
- Model compatibility.
- Estimated memory requirement.
- Current memory headroom.
- Expected throughput/latency, if a valid profile exists.
- Power/thermal constraints, if available.
- Selected backend.
- Selection reason.
- Fallbacks attempted and why.
- Actual result: latency, throughput, memory and success/failure.

Then compare router decisions against the best measured eligible backend for that workload.

Useful router metrics include:

- **Selection regret:** how much slower the selected backend was than the best eligible measured backend.
- **Fallback success rate:** percentage of failures successfully recovered by another backend.
- **Prediction error:** difference between predicted and observed latency/throughput.
- **Memory prediction error:** difference between estimated and observed peak memory.
- **Decision latency:** time spent choosing a backend.
- **Stability:** whether equivalent requests cause unnecessary backend switching.

The router should not select an accelerator simply because it is present. It should select the best eligible option under current constraints.

---

## 8. API and service reliability

The reviewed report identifies QNN gateway limitations involving genuine SSE streaming and request locking around the shared model. These should be treated as reliability work, not cosmetic improvements.

Recommended tests:

1. Two or more concurrent requests to the same model.
2. Concurrent requests while another request is cancelled.
3. Client disconnect during generation.
4. Model load failure and recovery.
5. Backend crash or timeout.
6. Repeated requests after a failure.
7. Streaming response correctness and final termination.
8. Resource cleanup after success, cancellation and exception.
9. Gateway shutdown while requests are active.
10. CPU fallback when an accelerator becomes unavailable.

Use explicit per-backend concurrency policies. Some runtimes may support parallel execution; others may require a serial queue or carefully managed session pool. Do not assume one policy works for every backend.

---

## 9. Phase 1 implementation versus Phase 1 validation

The project should report these as separate statuses.

### Implementation status

A feature is implemented when its code and intended interface exist and the relevant implementation tests pass.

### Validation status

A feature is validated when the required target hardware, workload and acceptance criteria have been tested with reproducible evidence.

The reviewed roadmap describes a low-memory gate involving at least **6 tokens/s on a 4 GB Linux machine over 30 minutes**, without OOM kills or swap stalls.

The reviewed Windows ARM64 constrained-memory experiment is useful supporting evidence, but it does not satisfy that physical-device acceptance test.

Suggested release statuses:

- `IMPLEMENTED`: code and required interfaces exist.
- `UNIT_TESTED`: unit/package tests pass.
- `INTEGRATION_TESTED`: dependencies and runtime integration pass.
- `HARDWARE_VALIDATED`: tested on specified hardware.
- `SUSTAINED_VALIDATED`: required soak test passes.
- `ACCEPTANCE_PASSED`: all defined phase criteria are met.

A phase should only be labelled complete when its required acceptance criteria have passed, or when the roadmap explicitly changes those criteria with a documented rationale.

---

## 10. Recommended Phase 1.5 work

A focused stabilization milestone is preferable to an open-ended optimization phase.

### Priority 0 — correctness and evidence

- Reconcile the different QNN throughput figures by documenting the exact workload for each.
- Reconcile the differing low-memory decode figures.
- Standardise benchmark metadata and result formats.
- Add repeated runs and statistical summaries.
- Clarify memory measurement definitions.
- Separate simulated low-memory tests from physical low-RAM validation.

### Priority 1 — reliability

- Implement and test QNN request concurrency protection.
- Complete and validate genuine streaming behaviour.
- Test cancellation, timeout, failure recovery and resource cleanup.
- Validate backend fallback behaviour.
- Add sustained inference and thermal testing.

### Priority 2 — product value

- Integrate Optical Memory into the actual CLI and gateway workflow.
- Expand retrieval evaluation beyond the current small smoke test.
- Improve source-grounded answer evaluation.
- Evaluate adaptive repacking and prefix caching.
- Validate BitNet/ternary execution as a separate experimental track.

### Priority 3 — release readiness

- Tag stable versions of the independent packages.
- Publish installation and compatibility matrices.
- Record known limitations and unsupported hardware combinations.
- Add architecture decision records for significant backend and service-interface decisions.
- Provide a reproducible benchmark command and machine-readable result output.

---

## 11. Recommended machine-readable benchmark record

Every benchmark run should produce a machine-readable record (for example JSON) alongside a human-readable report.

Suggested fields:

```json
{
  "schema_version": "1.0",
  "run_id": "unique-run-id",
  "timestamp_utc": "2026-01-01T12:00:00Z",
  "device": {
    "os": "Windows 11 ARM64",
    "cpu": "Snapdragon X Plus",
    "ram_total_bytes": null,
    "gpu": "Adreno X1-45",
    "npu": "Qualcomm Hexagon"
  },
  "runtime": {
    "name": "onnxruntime-genai",
    "version": "record-exact-version",
    "backend": "QNN HTP",
    "provider_version": "record-exact-version"
  },
  "model": {
    "name": "model-name",
    "quantization": "record-exact-quantization",
    "sha256": "model-file-hash"
  },
  "workload": {
    "prompt_tokens": null,
    "generated_tokens": null,
    "context_length": 4096,
    "warmup_runs": 1,
    "measured_runs": 5
  },
  "results": {
    "prompt_tokens_per_second_median": null,
    "decode_tokens_per_second_median": null,
    "time_to_first_token_ms_median": null,
    "request_latency_ms_median": null,
    "model_load_time_ms_median": null,
    "peak_process_rss_bytes": null,
    "peak_system_memory_pressure_percent": null
  },
  "outcome": {
    "status": "PASS",
    "oom_count": 0,
    "errors": [],
    "notes": []
  }
}
```

This is a schema proposal, not a record of actual measurements. Use `null` for unavailable measurements; do not fill missing values with estimates.

---

## 12. Recommended wording for public project claims

Prefer claims that match the evidence.

| Avoid | Prefer |
|---|---|
| “N.A.D.I.A. is faster than Ollama.” | “N.A.D.I.A. outperformed the tested Ollama configuration in the documented constrained-memory workload.” |
| “Zero NPU overhead.” | “Near-native QNN throughput parity was observed in the documented run.” |
| “Works on 4 GB devices.” | “Low-memory behaviour has been explored; physical 4 GB acceptance validation remains pending.” |
| “Vision and voice are implemented.” | “Vision and voice package interfaces/contracts are present; end-to-end pipelines remain future work where applicable.” |
| “Optical Memory improves recall.” | “An early retrieval experiment improved results on a small three-question test set.” |
| “The router always selects the fastest backend.” | “The router is being developed to select an eligible backend using hardware and workload information.” |

This wording makes the project more credible and gives future improvements a measurable baseline.

---

## 13. Final assessment

N.A.D.I.A. has a credible technical direction and a promising Phase 1 foundation. The combination of hardware-aware orchestration, native accelerator integration, memory-aware configuration and independent service packages is a meaningful basis for a local assistant platform.

The strongest evidence currently supports:

- Working integration with multiple execution paths.
- Near-native QNN throughput in a documented comparison.
- Promising CPU configuration improvements for particular workloads.
- Functional Adreno OpenCL execution.
- Encouraging constrained-memory comparison results.
- A modular package foundation and useful early API/tooling functionality.

The most important remaining gaps are not a lack of advanced AI features. They are the quality and breadth of validation:

- Controlled comparisons.
- Repeated benchmark runs.
- Physical 4 GB Linux validation.
- Sustained thermal and memory testing.
- Gateway concurrency and streaming reliability.
- Larger retrieval and answer-grounding evaluations.

**Recommendation:** complete these focused validation and hardening tasks, formally record which Phase 1 acceptance criteria have passed, and then proceed to Phase 2.

N.A.D.I.A. does not need every advanced optimization to become useful. A dependable local assistant that can run small models, choose suitable hardware, retrieve personal information, use tools and remain within a device's resource limits would already deliver on a compelling vision.

The project's north star should remain practical usefulness on constrained hardware—not benchmark numbers in isolation.
