# N.A.D.I.A. Setup Guide

Complete setup guide for running **N.A.D.I.A.** (or any of its six standalone layers) on **4 GB to 64 GB+ RAM** systems (workstation tiers `16gb+`, `32gb`, and `64gb+` unlock `14B–235B` models and context windows up to `1M` tokens).

## 1. Supported Platforms

| Platform | Status | Recommended Acceleration |
| :--- | :--- | :--- |
| **Linux (x86_64 / ARM64)** | Supported | CPU SIMD (`AVX-512`/`AVX2`/`NEON`), Vulkan iGPU, Intel SYCL/OpenVINO |
| **Windows (x86_64)** | Supported | CPU SIMD, Vulkan GPU |
| **Windows ARM64 (Snapdragon X)** | Supported | **Qualcomm Hexagon NPU (`QNN HTP`)** or **OpenCL Adreno GPU** |
| **macOS (Apple Silicon / Intel)** | Planned later | Metal / Accelerate (future milestone) |

**Prerequisites**: Python `3.10+`, `git`, and ~2–6 GB free disk space per quantized model.

---

## 2. Quick Install (Full Orchestrator)

### Windows (PowerShell)
```powershell
git clone https://github.com/betosalvestrini/NADIA.git
cd NADIA
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

### Linux (Bash)
```bash
git clone https://github.com/betosalvestrini/NADIA.git
cd NADIA
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Verify the install or launch the guided setup wizard:
```bash
nadia setup --interactive   # pick model, run bench-ctx, select tools/skills, voice, OCR, UI tier, mascot & theme
nadia probe
nadia models list
nadia sidecars stack
nadia bench-ctx gemma-4-e2b # live context-window scaling sweep (4K -> 128K)
```

---

## 3. Installing Individual Layers Standalone (For Other Projects)

Each layer is an independent Python package that you can embed inside your own LLM app, CLI, or agent framework without pulling in `NADIA`'s FastAPI server or model catalog:

```bash
# Layer 1: Hardware probe, RAM-tier budget governor & OS tuning audit
pip install git+https://github.com/betosalvestrini/nadia-profiler.git

# Layer 2: Honest CPU/iGPU/dGPU/NPU execution dispatcher (supports custom backends)
pip install git+https://github.com/betosalvestrini/nadia-router.git

# Layer 3: Native backend adapters & prebuilt llama.cpp installer
pip install git+https://github.com/betosalvestrini/nadia-compute.git
# With Qualcomm Hexagon NPU support (Windows ARM64):
pip install "nadia-compute[qnn] @ git+https://github.com/betosalvestrini/nadia-compute.git"

# Layer 4: Storage-aware mmap/mlock/MoE residency, ClassLruTracker & KV session store
pip install git+https://github.com/betosalvestrini/nadia-memory.git
# With optional fast zstandard lossless (.nkv NKV3) compression:
pip install "nadia-memory[zstd] @ git+https://github.com/betosalvestrini/nadia-memory.git"

# Layer 5: Zero-residency OpticalMemoryIndex, PNG archiver & transient OCR
pip install git+https://github.com/betosalvestrini/nadia-vision.git

# Layer 6: Tiered VAD/STT/TTS voice pipeline (add [kokoro] on 12-16 GB+ for zero-OOV 24 kHz TTS)
pip install "nadia-voice[audio,kokoro] @ git+https://github.com/betosalvestrini/nadia-voice.git"
```

### Live Voice Chat & Guardrailed Tools (Phase 4)
```powershell
# Download RAM-tier-matched voice sidecars (4gb defaults: moonshine-tiny + piper-lessac)
nadia voice setup
# Start gateway with default assistant prompt, guardrailed tools & smart auto web search
nadia serve qwen3.5-2b-mtp-q4 --host 127.0.0.1 --port 8080 --backend-port 8081
# Interactive push-to-talk voice chat (auto-selects Parakeet TDT 0.6B v3 + kokoro-onnx on 16 GB)
nadia voice chat --url http://127.0.0.1:8080 --model qwen3.5-2b-mtp-q4
# Inspect guardrailed tool executions & blocked attempts (side-effect tools require --allow-side-effects)
nadia tools list
nadia tools exec list_files --args '{"folder":"Downloads"}'
nadia tools audit --limit 20
```

See each layer repo's expanded `README.md` for copy-pasteable code snippets.

---

## 4. Installing Native Inference Runtimes

### Option A: Prebuilt `ggml-org/llama.cpp` (Recommended Default)
```bash
# CPU-only (works everywhere on Linux & Windows)
nadia backend install ik_llama --prebuilt

# Windows ARM64 Qualcomm Adreno GPU (OpenCL — fast & stable on X1-45)
nadia backend install ik_llama --prebuilt --gpu-backend opencl-adreno

# Vulkan GPU (Linux x64/ARM64 & Windows x64; keep opt-in on Windows Adreno)
nadia backend install ik_llama --prebuilt --gpu-backend vulkan
```
On **Linux** (especially minimal/headless installs), install the system Vulkan loader & GPU ICD driver first so `nadia probe` detects your GPU (`/usr/lib64/libvulkan.so.1` or `/usr/lib/x86_64-linux-gnu/libvulkan.so.1`) and `llama-server` sees the Vulkan device:
```bash
# Fedora / RHEL
sudo dnf install vulkan-loader mesa-vulkan-drivers

# Ubuntu / Debian
sudo apt install libvulkan1 mesa-vulkan-drivers

# Arch Linux
sudo pacman -S vulkan-icd-loader vulkan-radeon   # or vulkan-intel / nvidia-utils

# Optional: verify detected Vulkan device
~/.nadia/bin/ik_llama_vulkan/llama-cli --list-devices
```
Check resolved binaries:
```bash
nadia backend list
```

### Option B: Qualcomm Hexagon NPU (`QNN HTP`, Windows ARM64)
Install the native Python ARM64 wheels inside your activated `.venv`:
```powershell
pip install onnxruntime onnxruntime-qnn onnxruntime-genai numpy
```
Verify that the Hexagon HTP execution provider is active:
```powershell
python -c "from nadia_compute import verify_qnn_htp_ep; import json; print(json.dumps(verify_qnn_htp_ep(), indent=2))"
```
Expected output includes `"htp_ready": true` and `"ep_vendor": "Qualcomm"`.

### Option C: AMD Ryzen AI XDNA NPU (Linux / Windows)
- **XDNA 1 (PCI `1022:1502`, Phoenix / Hawk Point, e.g. Ryzen 5 8600G, 16 TOPS)**: Accurately detected by `nadia-profiler v0.5.2`, **but unsupported** for Linux `FastFlowLM` / `Lemonade` LLM runtimes. `nadia-router` honestly falls back to CPU (`auto` → Zen 4 AVX-512) with an explicit warning.
- **XDNA 2 (PCI `1022:17f0`, Strix Point / Krackan / Strix Halo, 50 TOPS)**: Supported via the `FastFlowLmAdapter` (`flm`) in `nadia-compute v0.5.5` *(HW verification pending)*. Requires the upstream `amdxdna` kernel driver, AMD `XRT` (`libxrt-npu2` / `xrt-plugin-amdxdna`), and `FastFlowLM` (`flm`) / `Lemonade` installed on the host.

### Option D: Register an Existing Binary or Build From Source
```bash
nadia backend register ik_llama /path/to/llama-server
nadia backend install bitnet --dry-run
```

---

## 5. Configuration & Model Downloads

| Environment Variable | Default | Purpose |
| :--- | :--- | :--- |
| `NADIA_HOME` | `~/.nadia` | Base directory for `models/`, `bin/`, `backends/`, `backends.json`, `connectors/`, and `optical_archive/` |
| `NADIA_STATE_DIR` | `~/.nadia` | Override directory for local assistant state (notes, tasks, recipes, budget, connectors, secrets vault) |
| `HA_URL` | unset | Optional Home Assistant base URL (e.g., `http://192.168.1.48:8123`); can also be configured in **Settings → Integrations** |
| `HA_TOKEN` | unset | Optional Home Assistant Long-Lived Access Token (or save in local `0600` vault via **Connected Services**) |
| `HF_TOKEN` | unset | Optional Hugging Face token for higher rate limits / gated models |

Download & run examples:
```bash
# Compact CPU or OpenCL Adreno GPU model (~0.75 GB)
nadia run llama-3.2-1b-q4 --prompt "Explain memory bandwidth." --max-tokens 64

# Tier A Ternary 2B+ CPU model (~1.12 GiB, fastest 2B+ CPU model measured)
nadia run bitnet-b1.58-2b4t-tq2 --prompt "Explain memory bandwidth." --max-tokens 64

# Code-editing speculative decoding + 4-bit KV cache (~2.23 GiB RSS)
nadia run llama-3.2-3b-q4 --spec-type ngram-mod --kv-quant q4_0 --prompt "Refactor this function..."

# Sparse MoE streaming (3.92 GiB OLMoE / 10.49 GiB Qwen3-30B-A3B via OS mmap)
nadia serve olmoe-1b-7b-q4 --repack off --host 127.0.0.1 --port 8080
nadia serve qwen3-30b-a3b-q2 --offload cpu --repack off --host 127.0.0.1 --port 8080
# Opt-in OpenCL Adreno MoE hybrid (--moe-cache-mib automatically omitted to avoid repack assert)
nadia serve olmoe-1b-7b-q4 --offload moe-hybrid --host 127.0.0.1 --port 8080

# Persisted KV-cache sessions (Phase 2+)
nadia sessions list
nadia sessions delete <session-id>

# Quality & loop-detection gate (12 prompts across 7 categories)
nadia quality llama-3.2-3b-q4 --url http://127.0.0.1:8080 --min-pass-rate 0.65 --json-out quality.json

# Phase 4: Live Optical OCR Recall (Layer 5) & CPU Voice I/O (Layer 6)
nadia vision archive --session demo --turns "The secret port is 54321."
nadia vision recall "secret port" --run-ocr
nadia voice setup
nadia voice speak "Hello from N.A.D.I.A." --out hello.wav --play
nadia voice turn hello.wav --url http://127.0.0.1:8080 --out reply.wav --play

# Qualcomm Hexagon NPU model (~1.40 GB, ~1.95 GB RSS)
nadia run qwen2.5-1.5b-qnn --prompt "Explain memory bandwidth." --max-tokens 64
```

---

## 6. Live Internet Search

`NADIA` supports live web search citations via Wikipedia and a GitHub repository fallback (no API key required):

```bash
# Direct search
nadia search "Snapdragon X Plus NPU TOPS"

# Single-shot grounded generation
nadia run qwen2.5-1.5b-qnn --web-search --prompt "What is the Snapdragon X Plus NPU rated in TOPS?"

# OpenAI-compatible gateway with search enabled
nadia serve qwen2.5-1.5b-qnn --web-search --host 127.0.0.1 --port 8080
```

Gateway endpoints (`v0.7.2`):
- `GET /ui` — Offline Household Workspace Companion UI (`Auto | Lite | Full` RAM-tiered deployment; supports `?settings=<tab>` for the two-pane Settings modal and `?customize=1` for the two-pane Customize Companion modal)
- `GET / POST /nadia/ui/prefs` — UI preferences (mascot, theme, smart dense widget grid `auto_sort_widgets`, `voice_silence_s`, `auto_compact_pct`, `allow_calendar_writes`)
- `GET /nadia/ui/widgets` — Live widget metrics (5-day pixel-art weather, calendar, tasks, RAM/CPU/Model, context meter, categorized Home Assistant summary & optional `connector_widgets`)
- `GET /nadia/ui/models` — Hardware-aware model list with `total_params_b`, `active_params_b`, `max_context`, `tasks`, and `best_for` tooltip metadata (search, sort & task filter)
- `POST /nadia/ui/ha/action` — Direct Home Assistant widget/modal control (`turn_on`/`turn_off`/`toggle`) respecting connector `Enable` + `Writes On` flags
- `GET / POST / DELETE /nadia/ui/connectors` — Self-hosted service connector platform (`/discover`, `/import-openapi`, `/{id}/test`, `/{id}/toggle`, `/{id}/secret`, `/{id}/widget`)
- `GET /nadia/ui/discover-lan` — ARP-aware full `/24` LAN scanner for self-hosted services
- `GET / POST / DELETE /nadia/ui/recipes` & `/nadia/ui/budget` (+ `/nadia/ui/budget/receipt` OCR import) — Recipes Hub & Household Budgeting APIs
- `GET / POST / DELETE /nadia/ui/cloud-providers` — Opt-in Cloud Frontier LLM API provider vault (`openai`, `gemini`, `anthropic`, `custom`)
- `POST /nadia/ui/calendars/permission` — Live toggle for writable connected Google OAuth & CalDAV calendars
- `POST /nadia/ui/context/optimize` — Context window optimizer (pairs with `nadia-vision` auto-compaction)
- `GET /nadia/telemetry` — Live gateway RSS, backend RSS, system RAM headroom, and `moe_telemetry`
- `GET /nadia/moe-telemetry` — Phase 3 `ClassLruTracker` disk-read throughput, storage pressure, and RSS
- `GET /nadia/sessions` — List saved KV-cache sessions (`.nkv` `NKV1` `zlib`, `NKV2` `KVT2`, `NKV3` `zstd`)
- `POST /nadia/sessions/{id}/save?codec=lossless|kvtc&compression=auto|zstd|zlib&level=1` — Persist active slot
- `POST /nadia/sessions/{id}/restore` — Restore persisted slot into active `llama-server`
- `DELETE /nadia/sessions/{id}` — Remove saved session `.nkv` + metadata
- `GET /nadia/search?q=...&limit=4` — Live search snippets & citations
- `POST /v1/chat/completions` — OpenAI-compatible chat (supports `"web_search": true` and SSE `"stream": true`)

**PowerShell tip**: Prefer `Invoke-RestMethod` over `curl.exe -d $json` to avoid Windows quote-stripping:
```powershell
$body = @{ model = "qwen2.5-1.5b-qnn"; messages = @(@{ role = "user"; content = "Who is the CEO of Qualcomm?" }); web_search = $true; max_tokens = 80 } | ConvertTo-Json -Depth 4
Invoke-RestMethod -Uri "http://127.0.0.1:8080/v1/chat/completions" -Method Post -ContentType "application/json" -Body $body
```

---

## 7. OS Memory Governance

```bash
nadia tune --check
```
On **Linux**, `nadia tune` checks `vm.swappiness=10` and `ulimit -l` (`memlock unlimited`) to prevent swap collapse on 4–8 GB machines. Apply manually or inspect the printed commands before changing system settings.

---

## 8. Troubleshooting

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| `QNN execution provider is not supported in this build.` | `onnxruntime-genai` plugin EP not registered | Use `nadia-compute` (`verify_qnn_htp_ep()` / `run_qnn_prompt()`), which registers `onnxruntime_providers_qnn.dll` via `og.register_execution_provider_library(...)` |
| `llama-bench` hangs on Windows ARM64 Snapdragon | Adreno Vulkan shader init hang | Switch to OpenCL Adreno: `nadia backend install ik_llama --prebuilt --gpu-backend opencl-adreno` |
| Very slow decode (`< 1 tok/s`) on 3B model | Host free RAM exhausted (>90% used) | Close background apps or switch to `llama-3.2-1b-q4` (0.75 GB) / `qwen2.5-1.5b-qnn` (1.40 GB) |
| `PdhAddEnglishCounterW failed` on Windows | Restricted PDH performance counter access | Guarded automatically in `nadia-profiler` / `nadia` (safe to ignore if seen in older versions) |
| `nadia bench` reports **FAIL** | Measured tok/s below 6.0 floor or RSS over budget | Expected honest behavior — downsize quantization/model or free system RAM |


## Initial Setup Wizard & Separate Server / Client Packages (Phase 27)

On a fresh installation (empty `~/.nadia`), opening `http://127.0.0.1:8080/ui` automatically launches the **5-step Welcome / Setup Wizard** (or run `nadia setup --interactive` in the CLI):

1. **Workload & Headroom:** Choose *Local LLM Only* or *LLM + Other Services/Containers* (reserves `1 / 2 / 4 / 6 GB` RAM for Docker containers & apps), or *Connect as Thin Client*.
2. **Suggested Pre-Built Agents:** When running other services, N.A.D.I.A. suggests opt-in specialists (`0 MB` idle): **Docky**, **Aegis**, **Ping**, **Lumen**, **Byte**, and **Scout**.
3. **Context Window & Anti-Hallucination Shootout:** Benchmarks your downloaded fitted models (`src/nadia/bench/setup_eval.py`) to find the largest lossless context window and the most accurate, least-hallucinating model (including abstention & groundedness probes).
4. **Run Mode & Privacy:** Pick **Full UI (Simple)**, **Full UI (Pro)**, **Lite UI**, **Serve Mode (`--serve-only`)**, or **Headless (CLI/API)** plus explicit local-only privacy toggles.
5. **Model, Mascot & Theme:** Pick your model (**`★ Recommended`** from live shootout results), animated main mascot, and theme.

![Step 1 — Workload & RAM Headroom](../assets/setup_step1_workload.png)
![Step 2 — Suggested Pre-Built Agents](../assets/setup_step2_agents.png)
![Step 3 — Context & Anti-Hallucination Shootout](../assets/setup_step3_benchmarks.png)
![Step 4 — Run Modes & Privacy](../assets/setup_step4_run_mode.png)
![Step 5 — Recommended Model, Mascot & Theme](../assets/setup_step5_model_look.png)

### Separate Server vs. Client Packages
See [`installers/README.md`](../installers/README.md) for the complete matrix of **`NadiaServer`** (`--serve-only` inference host) and **`NadiaClient`** (zero-LLM thin client) installers across **Windows**, **Linux** (`.deb`, `.rpm`, `.AppImage`), **Android** (`.apk`), and **macOS** (reproducible `pkgbuild` scripts).
