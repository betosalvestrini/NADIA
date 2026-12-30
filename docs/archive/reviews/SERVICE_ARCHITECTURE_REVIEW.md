# N.A.D.I.A. — Service-Oriented Architecture Review

**Document type:** Architecture review and development recommendations  
**Review basis:** N.A.D.I.A. Architecture v2 (12-page PDF), the public N.A.D.I.A. GitHub repository, its README, implementation specification, roadmap, hypothesis document, and `pyproject.toml`  
**Status:** Design review — not an implementation audit  
**Date:** 2026-12-26

---

## 1. Executive summary

N.A.D.I.A. is a plausible systems project: a hardware-aware local inference runtime and personal-assistant platform intended to make constrained, older computers useful for private local AI workloads.

The strongest architectural direction is to separate the system into independently defined services with explicit contracts. The services should be independently testable and replaceable, while remaining deployable together on a small machine.

**Important distinction:** independent service boundaries do not require one operating-system process per service. On 4–8 GB machines, multiple processes can add avoidable RAM use, scheduling overhead, IPC costs, and operational complexity. N.A.D.I.A. should therefore use a *logical service architecture* with multiple deployment modes:

- **Embedded mode:** services run as modules in one process, or as a small number of processes.
- **Local multi-process mode:** heavyweight or independently managed components run behind local IPC.
- **Distributed mode:** selected services can run on other LAN nodes when the user explicitly enables it.

The architecture should be modular first, distributed second.

### Overall assessment

| Area | Assessment |
|---|---|
| Hardware discovery and memory budgeting | Strong foundation; make it a shared resource service |
| Hardware-aware execution routing | Plausible; route by measured cost and compatibility, not device presence alone |
| Quantized/LUT/ternary inference | Plausible as multiple backend strategies, not one universal kernel |
| Speculative decoding and transactional KV state | Plausible; keep tightly coupled to the inference backend initially |
| MoE expert streaming | Plausible but the highest-risk subsystem; requires cache-aware scheduling and storage-aware admission |
| Document/OCR retrieval | Strong, independently useful service |
| Voice interaction | Strong, independently useful service |
| Assistant orchestration | Needed as a distinct layer above the six technical services |
| Benchmark claims | Excluded from this review as requested; no performance claim is treated as validated |

**Recommendation:** retain the six technical capabilities from Architecture v2, but introduce a control plane and an assistant/orchestration layer around them. Do not force the six services into a rigid sequential pipeline.

---

## 2. Scope and review limitations

This review intentionally evaluates architectural plausibility and service boundaries. It does not attempt to validate throughput, latency, memory-footprint or quality targets.

The public repository's README, `docs/IMPLEMENTATION_SPEC.md`, `docs/ROADMAP.md`, `docs/NADIA_HYPOTHESIS.md`, and `pyproject.toml` were accessible during this review. The GitHub web view did not expose the `src/nadia` and `tests` directory contents in a form that could be inspected here. Consequently:

- Repository-level product direction, package metadata, documented commands, planned modules and declared milestones were reviewed.
- Individual Python modules, class design, algorithms, test coverage, error handling and implementation correctness were **not** audited.
- Statements in the README or specification describing a phase as implemented/scaffolded are recorded as project documentation, not independently verified implementation facts.
- Benchmark values and advertised speedups are deliberately not assessed.

A source-code audit should follow once the actual `src/nadia` and `tests` files can be reviewed directly.

---

## 3. Architecture observations

### 3.1 The project currently has two architectural descriptions

Architecture v2 presents six layers:

1. Compute — LUT/ternary
2. Execution — unified graph/speculation
3. Routing — hardware offload
4. Memory — MoE streaming
5. Vision — OCR/context retrieval
6. Interface — voice

The public README and implementation specification currently describe a different five-layer arrangement:

1. Hardware probe and deterministic memory governor
2. Heterogeneous chipset dispatcher
3. Multiplication-free compute and unified speculative engine
4. Sparse knowledge and on-demand expert streamer
5. Compact KV and decentralized session persistence

This is not necessarily a technical contradiction: the documents describe different cuts through the system. It is, however, a product and engineering ambiguity. The six-layer deck does not explicitly show the hardware probe/governor as its own capability, while the repository's five-layer design combines several capabilities that should now have independent contracts.

**Recommendation:** publish one canonical service map and make the deck, README, hypothesis, implementation specification and roadmap refer to it. Keep “layer” for conceptual capability groups; use “service” for independently addressable software boundaries.

### 3.2 Separate model execution from assistant behavior

The repository describes N.A.D.I.A. as a hardware-aware inference orchestrator and CLI, with an OpenAI-compatible local API. Architecture v2 additionally describes voice, vision and a full assistant runtime.

These are compatible, but they are different product responsibilities:

- **Inference platform:** discovers hardware, selects a backend, loads models, schedules execution, manages memory and exposes model APIs.
- **Assistant platform:** interprets user intent, manages conversations and permissions, chooses tools, retrieves personal knowledge, and coordinates voice and automation.

Keep the inference platform useful without the assistant. The assistant should consume the inference platform through stable APIs.

### 3.3 “Service” should mean a contract, not necessarily a process

For constrained hardware, one process per capability is likely the wrong default. Define services by interfaces and ownership, then allow the runtime to host them in-process when that is cheaper.

A service should have:
- A clear owner for its state and resources.
- A versioned request/response contract.
- Explicit error and timeout behavior.
- Health and capability reporting.
- Resource limits and cancellation behavior.
- A replaceable implementation.

Use local HTTP/REST for externally useful APIs and management, but consider Unix domain sockets or named pipes for high-frequency local control. Keep bulk tensors and model buffers out of JSON APIs. Prefer shared memory or backend-native buffers where appropriate.

---

## 4. Recommended service map

The following design preserves the six capabilities while adding the services needed to make them operate as a coherent product.

### Control plane

#### Service 0 — Host Profiler & Resource Governor

**Purpose:** Discover the host and publish a reliable, continuously updated view of available resources.

Responsibilities:
- Detect OS, CPU architecture, physical/logical cores and supported instruction sets.
- Detect RAM, current available memory, memory pressure and relevant topology where the OS exposes it.
- Identify storage type/capabilities and available capacity.
- Discover supported accelerator backends and their capabilities.
- Produce a conservative memory budget for model weights, KV cache, runtime buffers, OS headroom and background services.
- Monitor resource pressure and publish changes to the scheduler.
- Apply optional OS tuning only with explicit user approval and clear rollback instructions.

**Important correction:** do not assume that `memlock unlimited`, low swappiness, or pinned memory is always safe or beneficial. Treat OS tuning as platform-specific, opt-in policy. A memory governor should not promise that memory is physically available merely because it can be memory-mapped.

**Suggested interface:**
- `GET /v1/host/capabilities`
- `GET /v1/host/resources`
- `GET /v1/host/memory-budget`
- `POST /v1/host/refresh`
- Event: `resource.pressure.changed`

**Initial implementation:** keep this as a Python service/module using `psutil` plus platform-specific probes. Normalize all results into typed capability records. Do not make the rest of N.A.D.I.A. parse raw OS command output.

### Runtime services

#### Service 1 — Compute & Inference Engine

**Purpose:** Execute model operations through interchangeable inference backends.

Responsibilities:
- Manage model loading/unloading and backend lifecycle.
- Provide a stable inference interface independent of the selected runtime.
- Select compatible model formats and quantization paths.
- Support standard quantized GGUF execution and native low-bit/ternary execution as distinct backend capabilities.
- Expose streaming generation, cancellation, token usage and model metadata.
- Report actual backend capabilities rather than assuming all backends support the same features.

**Backend strategy:**
- Start with a proven baseline backend (for example, llama.cpp-compatible GGUF execution).
- Add `ik_llama.cpp`, `bitnet.cpp`, `openset-llm`, or other specialized backends behind adapters when there is a concrete model/hardware use case.
- Treat T-MAC/LUT kernels and native ternary kernels as different execution strategies. Ternary kernels require compatible model representations; they are not a transparent optimization for every existing model.
- Keep model conversion or quantization tooling outside the latency-sensitive inference service.

**Suggested interface:**
- `POST /v1/models/load`
- `POST /v1/models/unload`
- `GET /v1/models`
- `POST /v1/generate` (streaming)
- `POST /v1/tokenize`
- `GET /v1/backends/capabilities`
- Event: `inference.started`, `inference.completed`, `inference.failed`

**Key design rule:** the inference service owns model execution state. Other services must not reach into its internal KV cache or backend memory directly.

#### Service 2 — Execution Scheduler & Hardware Dispatcher

**Purpose:** Decide where supported graph operations should run and coordinate available compute resources.

Responsibilities:
- Maintain a capability matrix for CPU, iGPU, NPU and accelerator backends.
- Route operations only to backends that support the required operator, dtype, layout and model graph.
- Consider transfer costs, synchronization costs, shared-memory contention, device load and memory headroom.
- Keep CPU fallback paths available.
- Schedule prefill, decode, embedding, OCR and other workloads with priorities and cancellation.
- Prevent voice or background indexing from starving interactive inference.

**Important correction:** device discovery is not proof that a device can accelerate a particular graph. Backend support is operation-, model-, driver- and runtime-specific. The scheduler must use capability negotiation and measured cost profiles.

**Suggested interface:**
- `POST /v1/scheduler/plan`
- `POST /v1/scheduler/submit`
- `POST /v1/scheduler/cancel`
- `GET /v1/scheduler/queue`
- `GET /v1/scheduler/devices`
- Event: `job.queued`, `job.started`, `job.completed`, `job.failed`

**Implementation advice:** begin with whole-workload routing (choose CPU or accelerator backend for a job). Add graph partitioning and layer-level offload only after the backend can expose safe partition boundaries.

#### Service 3 — Speculative Execution & KV State Manager

**Purpose:** Improve decoding efficiency and manage transient model state without corrupting inference state.

Responsibilities:
- Coordinate draft/target model relationships.
- Track speculative token candidates and verification outcomes.
- Manage temporary KV regions and commit/rollback boundaries.
- Keep sequence positions, attention metadata, sampler state and other mutable state consistent.
- Support quantized KV cache options when the backend supports them.
- Expose cache statistics and lifecycle events.

**Important architectural qualification:** speculative decoding and KV cache mutation are tightly coupled to a model runtime. Do not initially implement this as a remote service that copies KV tensors across process boundaries. Define it as a logical service/API, but host its first implementation inside the inference process or through a backend plugin. A separate process boundary can be considered only if the runtime exposes a safe zero-copy/shared-memory contract.

**Transactional model:**
1. Create a speculative checkpoint.
2. Append draft candidates into a temporary region.
3. Verify candidates with the target model.
4. Commit accepted state.
5. Roll back rejected state and restore all relevant metadata.

**Suggested interface (internal/plugin API initially):**
- `begin_speculation(sequence_id)`
- `append_candidates(checkpoint_id, candidates)`
- `verify(checkpoint_id)`
- `commit(checkpoint_id, accepted_count)`
- `rollback(checkpoint_id)`
- `get_cache_stats(sequence_id)`

#### Service 4 — Memory & MoE Expert Manager

**Purpose:** Manage model residency and, where supported, schedule expert weights between storage and memory.

Responsibilities:
- Understand model tensor/expert layout and backend-specific loading requirements.
- Track hot/cold expert residency and cache hit/miss behavior.
- Manage memory reservations and eviction policies.
- Prefetch only when there is a credible prediction and sufficient memory/bandwidth.
- Coordinate asynchronous I/O with the inference backend.
- Reject or warn on plans that cannot meet configured memory/storage constraints.
- Distinguish file-backed memory mapping from explicit expert-level streaming.

**Important correction:** RAM, CPU cache and NVMe are a hierarchy, not one interchangeable memory pool. Storage latency and random-read behavior can dominate expert streaming. The service must account for the complete working set: shared layers, active experts, router, embeddings, KV cache, scratch buffers and OS headroom.

**Suggested interface:**
- `POST /v1/memory/reservations`
- `DELETE /v1/memory/reservations/{id}`
- `GET /v1/memory/residency`
- `GET /v1/memory/cache`
- `POST /v1/moe/prefetch`
- Event: `expert.loaded`, `expert.evicted`, `memory.pressure.changed`

**Implementation advice:** do not build a generic memory virtualization layer first. Start by integrating one backend's existing mmap/expert-cache facilities and expose telemetry. Add N.A.D.I.A.-owned policy only when the backend contract permits safe control.

#### Service 5 — Knowledge & Vision Service

**Purpose:** Turn local documents and images into searchable, permission-aware knowledge.

Responsibilities:
- Ingest PDFs, images and supported office documents.
- Perform OCR and layout extraction.
- Preserve page numbers, bounding boxes, tables, reading order and source metadata.
- Create a hierarchical document representation.
- Index text and metadata for retrieval.
- Support lexical search (BM25) and optional semantic/vector retrieval.
- Return compact context packs with citations/provenance.
- Support deletion, re-indexing and source updates.

**Important correction:** distinguish document ingestion from query-time retrieval. OCR and indexing are background jobs; retrieval is an interactive request path. A scanned PDF's OCR time should not be conflated with retrieval latency from an already indexed document.

**Suggested interface:**
- `POST /v1/knowledge/sources`
- `POST /v1/knowledge/ingest`
- `GET /v1/knowledge/jobs/{id}`
- `POST /v1/knowledge/search`
- `POST /v1/knowledge/context`
- `DELETE /v1/knowledge/sources/{id}`

**Data model recommendation:** every extracted chunk should retain `source_id`, `document_id`, page, bounding box (if applicable), section path, extraction method, confidence and content hash.

#### Service 6 — Voice Service

**Purpose:** Provide streaming speech input and output without coupling audio engines to the LLM implementation.

Responsibilities:
- Capture or receive audio.
- Perform voice activity detection where useful.
- Stream partial and final speech-to-text results.
- Send recognized text to the assistant orchestrator.
- Receive response text or chunks and synthesize audio.
- Support interruption/barge-in and cancellation.
- Manage device selection, audio format conversion and privacy controls.

**Suggested interface:**
- `POST /v1/voice/sessions`
- `POST /v1/voice/sessions/{id}/audio` (streaming transport)
- `POST /v1/voice/sessions/{id}/interrupt`
- `DELETE /v1/voice/sessions/{id}`
- Event: `transcript.partial`, `transcript.final`, `speech.started`, `speech.completed`

**Important correction:** measure speech-to-first-partial-transcript, end-of-utterance-to-final-transcript, first-audio latency and total synthesis time separately. “STT latency” and “TTS latency” need precise definitions.

### Assistant and gateway services

#### Service 7 — Assistant Orchestrator

**Purpose:** Turn N.A.D.I.A. from an inference platform into a useful personal assistant.

Responsibilities:
- Maintain conversation/session state.
- Classify user intent and choose workflows.
- Decide when to call inference, knowledge, voice or external tools.
- Apply tool permissions and user confirmations.
- Manage short-term context and coordinate long-term memory.
- Handle retries, timeouts, cancellation and graceful degradation.
- Keep the assistant usable when optional services are unavailable.

**Important distinction:** the assistant orchestrator should not own low-level model weights, GPU scheduling or KV memory. It requests capabilities from the appropriate service.

**Suggested interface:**
- `POST /v1/assistant/turns`
- `GET /v1/assistant/sessions/{id}`
- `POST /v1/assistant/sessions/{id}/cancel`
- Event: `assistant.turn.started`, `assistant.tool.requested`, `assistant.turn.completed`

#### Service 8 — API Gateway & CLI

**Purpose:** Provide the stable public interface for local applications and users.

Responsibilities:
- Expose an OpenAI-compatible API where appropriate.
- Expose N.A.D.I.A.-specific management endpoints.
- Authenticate local clients when enabled.
- Bind to loopback by default; require explicit configuration for LAN exposure.
- Validate requests, apply rate/resource limits and forward to the correct service.
- Provide CLI commands for probe, models, backend, deploy, run, serve, tune and diagnostics.

The current repository already documents a Python CLI and OpenAI-compatible gateway. Preserve this as the user-facing interface, but avoid putting all business logic directly inside CLI command handlers.

#### Service 9 — Session & Persistence Store

**Purpose:** Persist configuration, model registry, session metadata, conversation history and optional compressed session state.

Responsibilities:
- Store configuration and service metadata.
- Persist model registry and backend registrations.
- Store conversation/session metadata and user preferences.
- Manage retention, export and deletion.
- Store compressed KV snapshots only when the selected backend supports safe restore.
- Keep personal knowledge content and assistant conversation history under explicit retention policies.

**Important correction:** compressed KV state is not a replacement for conversation history or durable semantic memory. It is a backend-specific execution artifact. Keep these data classes separate.

---

## 5. Service communication and data ownership

### 5.1 Communication principles

1. **Control plane:** use typed request/response APIs for configuration, capability discovery and management.
2. **Interactive data plane:** use streaming APIs for generation and voice.
3. **Bulk data:** avoid sending model tensors, audio buffers or large document payloads as JSON. Use file references, streams, shared memory or backend-native buffers.
4. **Events:** use lightweight events for resource pressure, job state and lifecycle notifications. Do not introduce a heavyweight message broker on the 4 GB baseline.
5. **Versioning:** version public APIs and include schema versions in persisted records.
6. **Timeouts:** every remote/local call needs a timeout, cancellation path and bounded retry policy.
7. **Degraded mode:** optional services must fail independently. If OCR is offline, text chat should still work.

### 5.2 Ownership boundaries

| Data/resource | Owner |
|---|---|
| Hardware inventory and live resource telemetry | Host Profiler & Resource Governor |
| Memory reservations and admission decisions | Resource Governor / Memory Manager |
| Model process and backend execution state | Compute & Inference Engine |
| Device capability matrix and job placement | Execution Scheduler |
| KV cache and speculative checkpoint internals | Inference Engine / KV plugin |
| Expert residency and cache policy | Memory & MoE Expert Manager, subject to backend contract |
| Document originals, extracted text and indexes | Knowledge Service |
| Audio session state and audio buffers | Voice Service |
| Conversation workflow and tool permissions | Assistant Orchestrator |
| Public API authentication and request validation | API Gateway |
| Durable configuration and session metadata | Persistence Store |

No service should silently mutate another service's private state.

---

## 6. End-to-end request flows

### 6.1 Text conversation

1. Client sends a request to the API Gateway.
2. Gateway validates and forwards it to the Assistant Orchestrator.
3. Orchestrator loads session context from Persistence.
4. If relevant, it queries Knowledge Service for a context pack.
5. It asks the Inference Engine to generate a response.
6. Inference Engine requests/uses a resource plan from the Scheduler and Resource Governor.
7. Streaming tokens return to the Orchestrator and Gateway.
8. Orchestrator persists the turn metadata and final response.

### 6.2 Voice conversation

1. Voice Service opens an audio session and emits partial/final transcripts.
2. Final transcript is passed to Assistant Orchestrator.
3. Orchestrator follows the text conversation flow.
4. Response text is streamed back to Voice Service.
5. TTS emits audio chunks; client can interrupt or cancel.
6. Session metadata is persisted according to user retention settings.

### 6.3 Document question

1. Document is ingested asynchronously by Knowledge Service.
2. OCR/layout extraction creates structured document nodes.
3. Indexing stores text, metadata and source coordinates.
4. At query time, Assistant Orchestrator requests relevant passages.
5. Knowledge Service returns a compact context pack with source references.
6. Inference Engine generates an answer grounded in the retrieved content.

### 6.4 MoE inference

1. Inference Engine requests a model execution plan.
2. Resource Governor supplies memory/storage constraints.
3. Scheduler confirms compatible execution backends.
4. Memory/MoE Manager coordinates expert residency with the backend.
5. Backend performs routing and inference, requesting prefetched experts as needed.
6. Telemetry reports cache hits, misses, bytes read and stalls.
7. If resource constraints become unsafe, the runtime should pause, fall back or reject the workload rather than destabilize the host.

---

## 7. Recommended repository organization

The current repository is a Python package (`src` layout) with a CLI entry point, tests, catalog data and optional dependencies. Preserve that foundation while separating domain logic from adapters.

Suggested evolution (illustrative, not a claim about the current source tree):

```text
NADIA/
├── pyproject.toml
├── README.md
├── docs/
│   ├── ARCHITECTURE.md
│   ├── SERVICE_CONTRACTS.md
│   ├── IMPLEMENTATION_SPEC.md
│   ├── ROADMAP.md
│   └── decisions/
├── src/
│   └── nadia/
│       ├── cli/
│       ├── gateway/
│       ├── contracts/
│       ├── control_plane/
│       │   ├── host_profiler/
│       │   ├── resource_governor/
│       │   └── scheduler/
│       ├── services/
│       │   ├── inference/
│       │   ├── speculative/
│       │   ├── memory_moe/
│       │   ├── knowledge/
│       │   ├── voice/
│       │   ├── assistant/
│       │   └── persistence/
│       ├── adapters/
│       │   ├── llama_cpp/
│       │   ├── ik_llama_cpp/
│       │   ├── bitnet/
│       │   ├── openvino/
│       │   └── storage/
│       ├── catalog/
│       └── observability/
└── tests/
    ├── unit/
    ├── contract/
    ├── integration/
    └── hardware/
```

Avoid creating empty packages for every proposed service immediately. First define contracts and extract existing responsibilities into coherent modules. Add process boundaries only where isolation, lifecycle or resource behavior justifies them.

---

## 8. Technology and implementation recommendations

### 8.1 Keep Python as the control plane

The repository currently targets Python 3.10+ and uses Typer, Rich, Pydantic, psutil, PyYAML, httpx, FastAPI and Uvicorn, with optional NumPy/OpenVINO dependencies.

That is a reasonable control-plane stack:
- **Typer/Rich:** CLI.
- **Pydantic:** validated configuration and service contracts.
- **psutil + platform adapters:** host telemetry.
- **FastAPI/Uvicorn:** local management and gateway APIs.
- **httpx:** service-to-service HTTP where needed.
- **PyYAML:** human-maintained model/backend catalog.

Do not rewrite the whole project in Rust or C++. Use native components for performance-critical inference and memory operations, and Python for orchestration, policy, API and developer experience.

### 8.2 Define backend adapters early

Every inference backend should implement a common adapter contract, for example:

- `probe_capabilities()`
- `validate_model(model_spec)`
- `estimate_resources(model_spec, request_spec)`
- `load_model(model_spec, runtime_options)`
- `generate(request, cancellation_token)`
- `unload_model(model_id)`
- `health()`

Backend-specific features should be exposed as capability flags, not guessed from backend names.

### 8.3 Introduce explicit model and workload manifests

A model catalog entry should distinguish:
- Model architecture and parameter counts.
- Total on-disk size.
- Weight format and quantization.
- Required backend/runtime.
- Context/KV-cache characteristics.
- MoE expert layout and active parameter metadata, if applicable.
- Supported devices/operators.
- License and source provenance.
- Known constraints and confidence level of resource estimates.

A workload request should specify:
- Task type.
- Context length.
- Streaming requirement.
- Latency/quality preference.
- Maximum memory budget.
- Whether accelerator use is allowed.
- Whether remote/LAN execution is allowed.

This makes scheduling deterministic and debuggable.

### 8.4 Treat OS tuning as an optional policy module

The README and implementation specification discuss Linux `vm.swappiness` and memory locking. Keep this functionality separate from normal inference startup.

Requirements:
- Read-only audit by default.
- Explain the effect and risk of every proposed change.
- Require explicit confirmation for mutation.
- Record original values and provide rollback.
- Handle unsupported OSes and insufficient privileges cleanly.
- Never assume unlimited memory locking is safe on every system.

### 8.5 Security and privacy need first-class contracts

Because N.A.D.I.A. is intended to be a local assistant:
- Bind to `127.0.0.1` by default.
- Require explicit opt-in for LAN access.
- Add authentication for non-loopback clients.
- Make tool permissions and confirmation policies explicit.
- Keep secrets out of logs and model prompts where possible.
- Provide user-visible controls for conversation, document and audio retention.
- Make deletion semantics clear for source documents, derived indexes and cached artifacts.
- Treat documents and tool output as untrusted input.

---

## 9. Risks and open technical questions

| Risk | Why it matters | Recommended response |
|---|---|---|
| Service process overhead | Multiple daemons can consume scarce RAM | Logical services; embedded deployment by default |
| Backend feature mismatch | Not every backend supports every model, dtype or accelerator | Capability negotiation and adapter contracts |
| KV state crossing process boundaries | Copying large state can erase performance gains or break correctness | Keep speculative/KV management backend-local initially |
| MoE storage stalls | Random expert reads can block token generation | Backend integration, hot cache, prefetch telemetry and workload admission |
| Shared RAM contention | CPU, iGPU and NPU may compete for the same memory bandwidth | Cost-aware scheduling and resource reservations |
| Memory estimates are optimistic | OS, context, scratch and background services all consume RAM | Conservative budgets with runtime pressure feedback |
| Document extraction errors | OCR/layout mistakes can corrupt retrieved context | Preserve provenance, confidence and page coordinates |
| Voice competes with inference | STT/TTS can cause interactive stalls | Priorities, cancellation and bounded concurrency |
| State sprawl | Session history, semantic memory and KV snapshots are different data | Separate persistence schemas and retention policies |
| Unclear architecture versions | Five-layer and six-layer documents differ | One canonical service map and decision log |

### Open questions to resolve before deeper implementation

1. Is N.A.D.I.A.'s first product an inference runtime, an assistant, or both in one release?
2. Which single backend is the reference implementation for the first supported model?
3. Is the first deployment target Linux-only, with Windows as a secondary target, or are both first-class?
4. Which model formats are guaranteed in the first release?
5. Does MoE streaming target one specific backend/model family initially?
6. Is LAN peer execution part of the core product or an optional future extension?
7. What user data is persisted by default, and what is strictly opt-in?
8. What is the minimum hardware profile that must remain usable while all optional services are disabled?

---

## 10. Phased implementation roadmap

The recommended sequence deliberately builds a useful product before attempting the highest-risk optimizations.

### Phase 0 — Architecture and contracts

- Reconcile the five-layer and six-layer documents.
- Define service contracts, model manifest and workload manifest.
- Define embedded and multi-process deployment modes.
- Add architecture decision records (ADRs).
- Define resource ownership and error/cancellation semantics.

**Exit condition:** every service has a written responsibility, interface, data owner and failure mode.

### Phase 1 — Reliable local inference platform

- Host Profiler & Resource Governor.
- Model catalog and resource estimator.
- One baseline inference backend.
- Backend adapter contract.
- CLI and local API gateway.
- Structured logs, health checks and diagnostics.

**Exit condition:** a user can probe a machine, inspect compatible models, generate a deployment plan and run one supported local model.

### Phase 2 — Assistant foundation

- Assistant Orchestrator.
- Session and configuration persistence.
- Streaming conversation API.
- Tool permission model.
- Cancellation and graceful degradation.

**Exit condition:** a basic local assistant works without OCR, voice, MoE streaming or experimental kernels.

### Phase 3 — Knowledge and voice

- Document ingestion and OCR.
- Structured document representation and retrieval.
- Context packs with source provenance.
- Streaming STT/TTS service.
- Priority scheduling for interactive workloads.

**Exit condition:** users can ask questions about local documents and interact by voice without making the core inference runtime dependent on those services.

### Phase 4 — Advanced inference execution

- KV cache quantization where supported.
- Speculative decoding backend integration.
- Transactional KV state and rollback tests.
- Ternary/LUT backend adapters.
- CPU/iGPU/NPU routing for supported operations.

**Exit condition:** each optimization can be enabled independently, compared with a baseline and disabled without breaking the system.

### Phase 5 — MoE streaming and distributed execution

- One supported MoE backend/model integration.
- Expert residency telemetry and cache policies.
- Asynchronous prefetch.
- Storage-aware workload admission.
- Optional LAN peer execution after local correctness is established.

**Exit condition:** stable operation under controlled resource limits, with explicit behavior on cache misses, storage stalls and node loss.

---

## 11. Validation strategy (without pre-committing to performance claims)

When implementation exists, validate each service in isolation before measuring the integrated system.

### Functional correctness
- Host capability detection matches OS-level facts.
- Memory budgets include model, KV, scratch, runtime and safety headroom.
- Backend adapters reject unsupported combinations clearly.
- Speculative commit/rollback preserves exact sequence state.
- MoE cache eviction never removes in-use weights.
- OCR output retains page and source provenance.
- Voice cancellation stops active capture/synthesis.
- Persistence deletion removes the intended source and derived artifacts.

### Resource behavior
- Measure idle and peak RAM for each service and deployment mode.
- Measure CPU use and memory bandwidth contention.
- Measure storage throughput and random-read behavior for MoE.
- Measure accelerator transfer and synchronization overhead.
- Test under memory pressure and low disk space.
- Verify that optional services can be stopped without breaking text inference.

### Integrated behavior
- Text generation continues when Knowledge Service is unavailable.
- Voice can be interrupted while inference is running.
- Background indexing yields to interactive requests.
- A failed accelerator falls back to CPU when a compatible CPU path exists.
- A failed optional service does not crash the gateway or orchestrator.
- A model that exceeds the resource budget is rejected or downgraded safely.

Only after these tests should throughput, latency, quality and power targets be attached to a named hardware/model/runtime configuration.

---

## 12. Final review and recommendations

N.A.D.I.A. is a credible architecture direction. Its strongest idea is not a single kernel or model format: it is the coordination of model execution, memory residency, hardware capabilities and assistant-facing services under a strict resource budget.

The most important changes I recommend are:

1. **Make service boundaries explicit, but do not require one process per service.** Embedded deployment is essential for the smallest hardware.
2. **Add Host Profiler/Resource Governor and Assistant Orchestrator as first-class services.** They are necessary to connect the technical subsystems into a usable product.
3. **Keep speculative decoding and KV internals close to the inference backend initially.** They are too tightly coupled to safely become ordinary remote services without a zero-copy contract.
4. **Treat MoE streaming as an optional advanced backend capability.** It should not be required for a useful first release.
5. **Make hardware routing capability- and cost-aware.** Device presence alone is not enough.
6. **Separate document ingestion from interactive retrieval, and separate durable memory from KV snapshots.**
7. **Preserve Python for orchestration and native runtimes for performance-critical work.**
8. **Reconcile the repository's five-layer model with the six-layer Architecture v2 deck.** Publish one canonical service architecture.

### Bottom line

**The service-oriented N.A.D.I.A. architecture is feasible on paper.** The design should be modular, resource-aware and backend-driven. Its services can be independently specified and tested while being co-located on constrained machines.

The next engineering deliverable should be a set of service contracts and a minimal vertical slice: Host Profiler → Resource Governor → Inference Backend → API Gateway. Once that path is stable, the Assistant Orchestrator, Knowledge and Voice services can be added without destabilizing the inference foundation.

---

## 13. Source references

### Project sources
- Repository: https://github.com/betosalvestrini/NADIA
- README: https://github.com/betosalvestrini/NADIA/blob/main/README.md
- Implementation specification: https://github.com/betosalvestrini/NADIA/blob/main/docs/IMPLEMENTATION_SPEC.md
- Roadmap: https://github.com/betosalvestrini/NADIA/blob/main/docs/ROADMAP.md
- Research hypothesis: https://github.com/betosalvestrini/NADIA/blob/main/docs/NADIA_HYPOTHESIS.md
- Package metadata: https://github.com/betosalvestrini/NADIA/blob/main/pyproject.toml

### Architecture source
- N.A.D.I.A. Architecture v2, 12-page PDF supplied for this review:
  - Page 1: original six-tier stack.
  - Page 2: memory-bandwidth wall.
  - Page 3: six-layer ecosystem.
  - Pages 4–9: compute, speculative execution, routing, MoE streaming, OCR and voice.
  - Page 10: end-to-end execution loop.
  - Page 11: benchmark matrix (not evaluated in this review).
  - Page 12: project thesis and positioning.

---

*Prepared as an architectural design review. This document is a set of recommendations, not a claim that the proposed services or performance characteristics have already been implemented or verified.*
