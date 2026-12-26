# N.A.D.I.A. Reviews & Action Tracker

This folder archives external architecture and code reviews of N.A.D.I.A. alongside a prioritized action tracker for follow-up engineering work.

## Documents

- [SERVICE_ARCHITECTURE_REVIEW.md](SERVICE_ARCHITECTURE_REVIEW.md) — Service-Oriented Architecture Review (dated 2026-12-26; design review of Architecture v2 and repository documentation).
- [FINDINGS_AND_SUGGESTIONS.md](FINDINGS_AND_SUGGESTIONS.md) — Code & Design Findings and Suggestions (dated 2026-12-26; review of commit `1f22410`).

---

## Prioritized Action Tracker

### P0 — Blocks Launching a Real Model (from `FINDINGS_AND_SUGGESTIONS.md`)

- [ ] **`cli.py`**: Fix `nadia run <model>` crashing (even with `--dry-run`) because unfilled Typer `OptionInfo` objects are passed directly to `deploy`.
- [ ] **`cli.py`**: Pass explicit `backend_port` when calling `serve` from `deploy --serve`.
- [ ] **`backends/ik_llama.py`**: Pass an explicit value to `-fa` (e.g., `-fa on`) or match the exact target `ik_llama.cpp` / `llama.cpp` CLI version.
- [ ] **`backends/ik_llama.py` & `manager.py`**: Ensure chat mode selects `llama-cli` rather than `llama-server`.
- [ ] **`backends/manager.py`**: Resolve built backend binaries from `~/.nadia/backends/<name>/build/...` (or copy/symlink into `~/.nadia/bin`).
- [ ] **`backends/manager.py` & `backends/bitnet.py`**: Clone BitNet with `--recursive` submodules and invoke `setup_env.py` instead of plain CMake.
- [ ] **`backends/openset.py`**: Reconcile with upstream `openset-llm` layout (no root CMake project; model IDs instead of file paths; no `--ram-floor-gb`).
- [ ] **`backends/`**: Remove shared `llama-server` ambiguity between `bitnet` and `ik_llama` adapters.

### P1 — Runtime Accuracy, Gateway & Catalog

- [ ] **`backends/ik_llama.py`**: Clarify/fix `--moe-cache-cpu-share` (requires `--moe-cache-mib` and is a GPU expert cache, not SSD streaming).
- [ ] **`hardware/governor.py` & `backends/ik_llama.py`**: Disable `--mlock` on disk-streamed MoE models larger than physical RAM.
- [ ] **`backends/openset.py`**: Verify/remove unsupported `--stream-experts` flag for `BeeBit`.
- [ ] **`backends/ik_llama.py`**: Avoid emitting `-ngl 0` when reporting `offload=npu`.
- [ ] **`hardware/probe.py`**: Check for an actual usable Vulkan device on Linux, not only the presence of `libvulkan.so.1`.
- [ ] **`server/app.py`**: Add SSE streaming (`stream: true`) pass-through to `POST /v1/chat/completions`.
- [ ] **`bench/runner.py`**: Capture pre-load RAM baseline (or measure backend child RSS) before model load.
- [ ] **`catalog/models.yaml`**: Add download sources for the remaining 8/14 models or mark them clearly as manual/local-only.
- [ ] **`catalog/models.yaml`**: Verify `gemma-4-e4b` architecture classification (`sparse_moe` vs. dense/effective-4B).
- [ ] **UX / Docs**: Clearly label all calculated `tok/s` figures as formula estimates rather than measured benchmarks.

### P2 — Service-Oriented Architecture Evolution (from `SERVICE_ARCHITECTURE_REVIEW.md`)

- [ ] Publish one canonical service map and ADRs under `docs/decisions/` distinguishing conceptual **layers** from addressable **services**.
- [ ] Keep logical service boundaries deployable in **embedded mode** (default on 4–8 GB), **local multi-process mode**, and opt-in **distributed mode**.
- [ ] Separate the **Inference Platform** (Services 0–4) from the **Assistant Orchestrator** (Service 7) and **Persistence Store** (Service 9).
- [ ] Keep **Speculative Execution & KV State** (Service 3) backend-local initially (no remote KV tensor copying).
- [ ] Expand backend adapter contract with `probe_capabilities()`, `validate_model()`, `estimate_resources()`, `load_model()`, `generate()`, `unload_model()`, and `health()`.
- [ ] Separate durable conversation history/semantic memory from backend-specific compressed KV snapshots.
- [ ] Codify security & privacy contracts: loopback default, opt-in LAN auth, explicit tool permissions, retention/deletion controls, and treating documents/tool output as untrusted input.

### Already Addressed Since Commit `1f22410` (in `28ba0bf`)

- [x] Aligned `README.md`, `docs/ROADMAP.md`, and `docs/NADIA_HYPOTHESIS.md` to the **6-layer / 5-phase** architecture.
- [x] Added **Layer 5 Optical Recall** (`OpticalMemoryIndex`, `recall_archived_context` tool schema, and OCR sidecar catalog) and **Layer 6 Voice** sidecar catalog (`nadia sidecars list`, `nadia sidecars stack`).
- [x] Added Gate 5 (`evaluate_optical_recall_gate`) and Gate 6 (`evaluate_voice_loop_gate`).
