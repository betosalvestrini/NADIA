# AGENTS.md — N.A.D.I.A. Orchestrator

## Project Mission
**N.A.D.I.A.** (*Nano Assistant for Decentralized Intelligence and Autonomy*) is a hardware-aware local AI inference orchestrator and CLI for **4–16 GB RAM** systems (Linux and Windows supported first; **macOS planned later**). It profiles host hardware, recommends LLMs and multimodal OCR/voice sidecars, composes proven native runtimes, supports live web search, and exposes an OpenAI-compatible local gateway.

All six layers live in standalone GitHub repositories that can be **embedded individually in external Python projects** without installing the `NADIA` orchestrator:

| Layer / Service | Package / Repo | Standalone Deps | Role |
| :--- | :--- | :--- | :--- |
| Layer 1 / Service 0 | `nadia-profiler` | `pydantic`, `psutil` | Host hardware probe, RAM-tier budget governor, OS tuning audit |
| Layer 2 / Service 2 | `nadia-router` | `pydantic`, `nadia-profiler` | Capability-aware CPU/iGPU/dGPU/NPU dispatcher (honest fallbacks) |
| Layer 3 / Services 1 & 3 | `nadia-compute` | `pydantic`, `httpx`, `nadia-profiler` (`[qnn]` optional) | Native backend adapters (`ik_llama`, `qnn`, `bitnet`, `openset`, `beebit`) & prebuilt installer |
| Layer 4 / Service 4 | `nadia-memory` | `pydantic`, `nadia-profiler` (`[zstd]` optional) | Storage-aware `mmap`/`mlock`/MoE residency, `ClassLruTracker`, `NKV1`/`NKV2`/`NKV3` KV store |
| Layer 5 / Service 5 | `nadia-vision` | `pydantic` | Zero-residency `OpticalMemoryIndex`, OpenAI tool schema, Gate 5 evaluator |
| Layer 6 / Service 6 | `nadia-voice` | `pydantic` | On-demand VAD/STT/TTS voice contracts & Gate 6 evaluator |
| Orchestrator / Services 7–9 | `NADIA` (`nadia-ai`) | FastAPI, Typer, Rich, HF Hub + 6 layers | Catalogs, CLI, SSE gateway, web search, benchmark harness |

## Common Commands
```powershell
# Editable dev install (Windows PowerShell; activate .venv first)
pip install -e ".[dev]"

# Lint & tests
ruff check src tests
pytest -v

# Everyday CLI workflow
nadia probe
nadia models list
nadia sidecars stack
nadia backend install ik_llama --prebuilt --gpu-backend opencl-adreno
nadia search "Snapdragon X Plus NPU TOPS"
nadia run qwen2.5-1.5b-qnn --web-search --prompt "What is the Snapdragon X Plus NPU rated in TOPS?"
nadia run llama-3.2-3b-q4 --spec-type ngram-mod --kv-quant q4_0 --prompt "Refactor this function..."
nadia run bitnet-b1.58-2b4t-tq2 --prompt "Explain memory bandwidth."
nadia serve olmoe-1b-7b-q4 --repack off --host 127.0.0.1 --port 8080
nadia serve qwen3-30b-a3b-q2 --offload moe-hybrid --host 127.0.0.1 --port 8080
nadia sessions list
nadia sessions delete <session-id>
nadia bench llama-3.2-3b-q4 --url http://127.0.0.1:8080 --duration-min 1
nadia quality llama-3.2-3b-q4 --url http://127.0.0.1:8080 --min-pass-rate 0.65
nadia vision archive --session demo --turns "The secret port is 54321."
nadia vision recall "secret port" --run-ocr
nadia voice setup
nadia voice speak "Hello from NADIA." --out hello.wav --play
nadia voice turn hello.wav --url http://127.0.0.1:8080 --out reply.wav --play
```

## Critical Engineering Invariants & Pitfalls
1. **Honest Metrics Only**: Always label formula projections as `Est tok/s*` (bandwidth / active weights). Never present estimates as measured benchmarks.
2. **Qualcomm Hexagon NPU (`qnn`) Plugin EP**: `onnxruntime-qnn >= 2.9` + `onnxruntime-genai >= 0.20` require calling `og.register_execution_provider_library("QNNExecutionProvider", path_to_onnxruntime_providers_qnn_dll)` (NOT `QnnHtp.dll`).
3. **Windows Adreno GPU**: Use `--gpu-backend opencl-adreno` (`ggml-org/llama.cpp b13721`). Keep Vulkan opt-in on Windows Adreno drivers because `llama-bench` Vulkan hung during shader init.
4. **Tight-RAM Defaults**: `llama-server` uses `-np 1` (single slot instead of 4), `-fa on`, `-ctk q8_0 -ctv q8_0`, default CPU threads capped to `<= 6` (measured Snapdragon X Plus sweet spot), and `--no-repack` when `disk_gb > 1.25 and disk_gb * 2.0 > available_ram_gb`.
5. **Mixed & GPU Binary Selection**: Use `--offload mixed --gpu-layers N` (or `--offload igpu|dgpu|moe-hybrid`). `BackendManager` automatically selects GPU subdirs (`ik_llama_opencl_adreno`) when `prefer_gpu=True` and CPU subdirs otherwise.
6. **OpenCL Adreno MoE Invariant**: On `ggml-org/llama.cpp b13721`, passing `--moe-cache-mib` to `ik_llama_opencl_adreno` crashes inside `ggml-opencl/repack.cpp` (`line 190`/`2092`). `IkLlamaAdapter` omits `--moe-cache-mib` on OpenCL binaries while keeping `--cpu-moe` and `-ngl`; `planner.py` also caps default `gpu_layers=8` for `> 6 GiB` MoE models and selects `-ctk f16 -ctv f16` for smaller OpenCL MoEs. CPU `mmap` (`--offload cpu`) remains faster on unified-RAM Snapdragon X Plus.
7. **Phase 2–3 Gateway Endpoints & Optional `zstd`**: Use `GET/POST/DELETE /nadia/sessions` (`codec=lossless|kvtc`, `compression=auto|zstd|zlib`) and `GET /nadia/moe-telemetry`. Install `nadia-memory[zstd]` for optional fast lossless `NKV3` `.nkv` saves (falls back to `NKV1` `zlib` automatically).
8. **QNN Model Cache & Sliding Windows**: `qnn.py` caches loaded `(model, tokenizer, max_ctx, window_size)` handles in-process (warm load `0.0s`), auto-detects Llama-3/Phi-3/ChatML templates, supports multi-turn `messages`, and pads `max_length` for sliding-window context binaries.
9. **Windows PDH Counters**: `psutil.swap_memory()` can raise `RuntimeError` inside restricted environments. Always guard it with `try/except (RuntimeError, OSError)`.
10. **Windows Loopback Tests**: `fastapi.testclient.TestClient` can hang on `anyio` `socketpair()` inside sandboxes. Prefer in-process Starlette `Request` coroutine tests.
11. **Catalog Accuracy**: `gemma-4-e4b` is `dense` with Per-Layer Embeddings (PLE), NOT sparse MoE.
12. **Never Commit Artifacts**: Do not commit `.gguf`, `.onnx`, `.bin`, `.venv/`, or `~/.nadia/`.
13. **ZERO GitHub Actions Workflows**: Never add `.github/workflows/*.yml` files in any repo (CI costs real money).
14. **PowerShell 5.1**: Avoid `&&` and `||`; chain commands with `;` and check `$LASTEXITCODE`.
15. **Platform Scope**: Linux and Windows are supported first; keep macOS clearly marked as a planned milestone.

## Repository Docs & Skills
- [docs/SETUP.md](docs/SETUP.md) — Full installation, runtime setup, standalone layer adoption, and troubleshooting
- [docs/BENCHMARKS.md](docs/BENCHMARKS.md) — Reproducible real-world benchmarks vs. raw `llama.cpp` and `onnxruntime-genai`
- [docs/ROADMAP.md](docs/ROADMAP.md) — Five-phase roadmap including the **Animated Customizable Mascot** (default: pixel-art Shiba Inu)
- [docs/reviews/README.md](docs/reviews/README.md) — External architecture & code review tracker
- Workspace skills under `.agents/skills/`:
  - `nadia-deploy-and-run` — Probe, select model/backend, install, run/serve with optional web search
  - `nadia-benchmark-and-compare` — Apples-to-apples measured benchmarking against other local tools
  - `nadia-embed-layers` — Embed individual N.A.D.I.A. layers into external Python apps
  - `nadia-troubleshoot-edge` — Fix tight-RAM stalls, QNN EP registration, Adreno Vulkan hangs, and Windows PDH issues
