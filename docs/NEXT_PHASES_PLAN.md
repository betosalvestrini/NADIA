# N.A.D.I.A. — Next Phases Implementation Plan

This document provides a concrete, engineering-ready blueprint for the remaining work after **`v0.7.2`** (Phases 1–5 & 7 complete on Windows 11 ARM64).

---

## Execution Order & Dependencies

```mermaid
flowchart LR
    V072["v0.7.2 (Released)<br/>Smart Home, UI & 46 Models"]
    P6A["Phase 6A<br/>Multi-Model Pool & Auto-Router<br/>(32–64 GB+ / Multi-GPU)"]
    P6B["Phase 6B<br/>Cascadia LAN Peer-Pooling<br/>(4–8 GB Clusters)"]
    P6C["Phase 6C<br/>Model Forge Pipeline<br/>(imatrix & QAT)"]
    GATES["Open Gates (P1/P2/P4)<br/>4 GB Linux Soak, SubTernary,<br/>Kokoro < 1.0 s"]
    MAC["macOS Milestone<br/>Apple Silicon / Metal / Accelerate"]

    V072 --> P6A
    V072 --> P6B
    V072 --> P6C
    V072 --> GATES
    P6A --> MAC
    P6B --> MAC
```

---

## Phase 6A — Multi-Model Deployment on Big Machines (`32 GB / 64 GB+` RAM or High-VRAM / Multi-GPU)

**Goal:** Let workstations and homelab servers keep multiple local models warm simultaneously (e.g., a fast `2B–4B` chat/tool specialist alongside a `14B–32B` coding/reasoning model) with strict memory reservations and automatic task-based routing — **with zero overhead on `4–16 GB` hosts**.

### 1. Pool Manager (`src/nadia/deploy/pool.py`)
- Add `ModelSlot` (Pydantic): `slot_id`, `model_id`, `role` (`general|coding|reasoning|vision|custom`), `port` (`8081..8088`), `pid`, `backend`, `reserved_ram_gb`, `reserved_vram_gb`, `pinned: bool`, `ctx_tokens`, `kv_quant`, `last_used_at`, `status`.
- Add `ModelPoolManager`:
  - Uses `nadia-profiler` (`compute_memory_budget`) + `nadia-memory` reservations to enforce `sum(reserved_ram_gb) <= available_ram_gb * 0.80` and per-GPU VRAM ceilings.
  - **Eviction Policy:** never evicts `pinned=True` slots; when loading a new model would exceed budget, evicts the least-recently-used unpinned slot (graceful process shutdown + port release).
  - **Single-Slot Compatibility:** on `4–16 GB` hosts (or when only one slot is configured), runs the exact existing single-backend path with zero extra threads/memory.

### 2. Task-Aware Multi-Model Router (`src/nadia/server/multi_model_router.py` + `nadia-router`)
- Support `"model": "auto"` (and optional `"task": "coding|reasoning|chat|tools"`) on `POST /v1/chat/completions`:
  - Deterministic lightweight classifier (zero extra LLM call) routes tool/HA/calendar/short everyday prompts → fast `general` slot (`2B–4B`), code-edit/refactor/debug prompts → `coding` slot (`14B–24B`), and multi-step math/analysis → `reasoning` slot.
  - Graceful fallback to the default `general` slot whenever a specialist slot is unloaded or busy.
  - Optional `X-NADIA-Slot-Model` response header so the UI and callers can see which model answered.

### 3. Gateway Endpoints, CLI & UI Controls
- **Gateway Endpoints:**
  - `GET /nadia/models/pool` — list active slots, roles, ports, reserved vs. live RSS/VRAM, and remaining budget.
  - `POST /nadia/models/pool/load` — load a model into a slot (`model_id`, `role`, `pinned`).
  - `POST /nadia/models/pool/pin` — toggle `pinned` status on a live slot.
  - `DELETE /nadia/models/pool/{slot_id}` — unload a slot and reclaim RAM/VRAM.
  - Extend `GET /nadia/telemetry` with `"pool": [...]` when `len(slots) > 1`.
- **CLI:**
  - `nadia serve --pool gemma-4-e2b:general,qwen3-14b-q4:coding`
  - `nadia pool status | load <model> --role <role> [--pin] | unload <slot-id>`
- **UI (Settings → Models, gated on `>= 24 GB` RAM or `>= 12 GB` VRAM):**
  - Show a compact **Active Model Slots** bar above the model list with live RAM/VRAM budget bar, role pills (`General`, `Coding`, `Reasoning`), `Pin/Unpin`, and `Unload` buttons.
  - Add a `Load in Slot` button beside `Switch` on compatible models.

### 4. Tests & Validation Gate
- Unit tests (`tests/test_model_pool.py`): budget admission, LRU eviction preserving `pinned` slots, port allocation/release, task routing + fallback, and single-slot zero-overhead invariant on `4–16 GB` profiles.
- **Acceptance Gate:** On a `>= 32 GB` RAM or `>= 12 GB` VRAM host, run two concurrent models (`general` + `coding`), route a chat prompt and a coding prompt via `"model": "auto"` with zero OOMs, and verify unloading reclaims RSS cleanly.

---

## Phase 6B — `Cascadia` LAN Peer-Pooling (Clusters of `4–8 GB` Legacy Nodes)

**Goal:** Pool idle `4–8 GB` laptops/mini-PCs on the same home LAN so smaller nodes can offload heavy prompts or split larger models safely over the local network.

### 1. Package Layout (`src/nadia/cluster/`)
- `schema.py` — `PeerNode`, `PeerCapability`, `PeerTaskRequest`, `ClusterConfig`.
- `registry.py` — `PeerRegistry` reusing `src/nadia/tools/lan_discovery.py` with **explicit opt-in LAN allowlists** (disabled by default; never auto-joins unknown networks).
- `auth.py` — `0600` pre-shared peer token (`~/.nadia/cluster_secret.json`) or optional mTLS certificates; constant-time token comparison (`hmac.compare_digest`).
- `coordinator.py` — `PeerCoordinator` managing health heartbeats, latency scoring, and circuit-breaker fallback.

### 2. Two Operating Modes
1. **Mode 1 — Task-Level Remote Offload (Lowest Complexity, Ship First):**
   - Thin `4 GB` node forwards heavy requests (e.g., `14B–32B` coding or long-context summarization) to an authorized LAN peer running `nadia peer serve`.
   - Automatic transparent fallback to the local `1B–3B` model if the peer disconnects or times out.
2. **Mode 2 — Distributed Layer Splitting (Opt-In):**
   - Wraps `llama-server --rpc <peer_ip:port>` (or OpenVINO pipeline-parallel backend where available) so two or more nodes split a single model that exceeds any individual machine's RAM.

### 3. CLI & Security Invariants
- `nadia peer serve --host <lan-ip> --port 8095` (prints one-time pairing token)
- `nadia peer join <peer-url> --token <token>`
- `nadia peer status`
- Permanently block link-local/metadata ranges (`169.254.0.0/16`, `fe80::/10`, `0.0.0.0`), cap request/response sizes, never leak tokens to logs or prompts.

### 4. Tests & Validation Gate
- Two-node loopback tests verifying pairing, token rejection (`401`), task offload, circuit-breaker local fallback on peer kill, and zero idle memory impact when clustering is disabled.
- **Acceptance Gate:** Pool two physical `4–8 GB` LAN nodes to run a model larger than a single node's free RAM with graceful fallback on disconnect.

---

## Phase 6C — Optional `Model Forge` CLI Pipeline

**Goal:** Give power users a safe, reproducible workflow for creating importance-matrix (`imatrix`) and mixed-bit quantizations tailored to their hardware and domain, verified automatically before adoption.

### 1. Package Layout (`src/nadia/forge/`)
- `imatrix.py` — builds calibration corpora from opt-in text files and runs `llama-imatrix` (`--estimate-imatrix` + domain regex mixes).
- `quantize.py` — wraps `llama-quantize` with validated mixed-bit recipes (e.g., `IQ2_XS`, `Q4_K_M` keeping attention/embeddings at higher precision).
- `qat_hooks.py` — optional external plugin hooks for `BitDistiller` / `EfficientQAT` (never pulls heavy training deps into core `NADIA`).
- `verify.py` — mandatory post-quantization regression gate running `nadia quality` + `nadia golden` before promoting an output `.gguf` into `~/.nadia/models/`.

### 2. CLI
- `nadia forge imatrix --model <base.gguf> --corpus <dir> --out <imatrix.dat>`
- `nadia forge quantize --model <base.gguf> --recipe iq2_xs_safe --imatrix <imatrix.dat> --out <out.gguf>`
- `nadia forge verify <out.gguf> --min-quality 0.75`

### 3. Validation Gate
- Verify a custom `imatrix`-quantized checkpoint beats default uniform quantization on `nadia quality` / `nadia golden` with zero repetition-loop collapse.

---

## Open Validation Gates from Phases 1–4

### 1. Phase 1 Physical `4 GB` Linux 30-Minute Soak (`ACCEPTANCE_PASSED` Pending)
- **Hardware Needed:** Physical `4 GB` RAM Linux host (x86_64 or ARM64).
- **Pre-flight:**
  ```bash
  nadia tune --check   # verify vm.swappiness=10 and ulimit -l unlimited
  ```
- **Run:**
  ```bash
  nadia serve llama-3.2-3b-q4 --host 127.0.0.1 --port 8080 --kv-quant q4_0 --repack off
  nadia bench llama-3.2-3b-q4 --url http://127.0.0.1:8080 --duration-min 30
  ```
- **Pass Criteria:** Sustained `>= 6 tok/s`, zero OOM kills, zero swap stalls, clean thermal headroom.

### 2. Phase 2 General-Prose Speculation (`>= 2.5–4.24×`)
- `ngram-mod` already achieves **`1.53–1.55×`** on `3B` code editing and **`1.75×` peak** on `8B` code.
- Remaining path: integrate native C++ `SubTernary` unified memory-arena backend or evaluate `EAGLE-3` on discrete GPU hardware once available.

### 3. Phase 4 Gate 6B (`16 GB` `kokoro-onnx` `< 1.0 s` Median LLM→Audio)
- Current measured median: **`1,644.6 ms`** (`1,105.2 ms` best; `0` OOV warnings).
- Optimization plan:
  1. Stream the very first short clause (3–6 words) to `kokoro-onnx` immediately upon punctuation or clause boundary instead of waiting for full sentence completion.
  2. Pin ONNX Runtime intra-op threads (`intra_op_num_threads = 4..6`) to avoid contending with `llama-server` threads.
  3. Re-measure with `benchmarks/run_phase4.py` until median `llm_to_audio <= 1,000 ms`.

---

## Future Platform Milestone — macOS Support (Apple Silicon / Metal / Accelerate)

| Layer | Planned Work |
| :--- | :--- |
| **`nadia-profiler`** | Detect unified memory & GPU core count via `sysctl` / `system_profiler`, classify Metal & Apple Neural Engine (`ANE`) accelerators, skip Linux-only `vm.swappiness` checks. |
| **`nadia-compute`** | Add Metal prebuilt asset detection & `-ngl 99` defaults in `IkLlamaAdapter`; enable Apple Accelerate flags in `BitNetAdapter`; add clear `no-op` / fallback for QNN. |
| **`nadia-memory`** | Respect unified-memory `mmap` defaults (`--no-repack` heuristics tuned for Apple unified bandwidth). |
| **`nadia-vision`** | Add optional native Apple Vision framework (`VNRecognizeTextRequest`) OCR worker alongside cross-platform `onnx-ppocr`. |
| **`nadia-voice`** | Verify CoreAudio `sounddevice` input/output, silence auto-send, and `kokoro-onnx` / `parakeet` latency on Apple Silicon. |

---

## Standing Release & Quality Checklist

Before tagging any future release:
1. Run `ruff check src tests benchmarks scripts` (`0` errors).
2. Run full `pytest -q` (`100%` pass; record exact count).
3. Run the standing per-release benchmark (`AGENTS.md #16`):
   `python benchmarks/run_v05_tiered_ui_context.py --release <ver> --out docs/benchmarks/results/snapdragon_x_plus_<ver>_all_models.json`
4. Update `README.md`, `docs/BENCHMARKS.md`, `docs/ROADMAP.md`, `AGENTS.md`, and `project_overview.md` with the real measured numbers.
5. Verify **zero `.github/` workflows** exist in any repo.
