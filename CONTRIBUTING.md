# Contributing to N.A.D.I.A.

Thank you for helping make local, private AI run smoothly on everyday **4–16 GB RAM** hardware!

N.A.D.I.A. (*Nano Assistant for Decentralized Intelligence and Autonomy*) is designed to stay **lightweight, honest about metrics, and easy for non-technical users** — especially to extend the useful life of older laptops and PCs.

---

## 1. Repository Architecture

The project is split into **6 standalone layer repositories** orchestrated by this main repo (`NADIA`):

| Layer | Package | Standalone Role |
| :--- | :--- | :--- |
| Layer 1 | [`nadia-profiler`](https://github.com/betosalvestrini/nadia-profiler) | Hardware probe, RAM-tier budget governor, thermal/battery sensors |
| Layer 2 | [`nadia-router`](https://github.com/betosalvestrini/nadia-router) | Capability-aware CPU/iGPU/dGPU/NPU dispatcher (honest fallbacks) |
| Layer 3 | [`nadia-compute`](https://github.com/betosalvestrini/nadia-compute) | Native backends (`ik_llama`/`llama.cpp`, `qnn` NPU, `bitnet`, `--mmproj`) |
| Layer 4 | [`nadia-memory`](https://github.com/betosalvestrini/nadia-memory) | Storage-aware `mmap`/MoE residency, `NKV1`/`NKV2`/`NKV3` (`zstd`) KV store |
| Layer 5 | [`nadia-vision`](https://github.com/betosalvestrini/nadia-vision) | Zero-residency Optical Memory index, PNG archiver & transient OCR |
| Layer 6 | [`nadia-voice`](https://github.com/betosalvestrini/nadia-voice) | Tiered 4/8/16 GB VAD/STT/TTS, male/female voices, wake word & barge-in |
| Orchestrator | `NADIA` (`nadia-ai`) | CLI, FastAPI OpenAI-compatible gateway, Companion UI, tools, agents & benchmarks |

Keep layer boundaries clean: changes that belong purely inside hardware probing, dispatch, compute, memory, vision, or voice should live in their standalone repo.

---

## 2. Local Development Setup

```powershell
# Windows PowerShell 5.1 (never use && or || — chain with ;)
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

```bash
# Linux (macOS layer support is implemented; physical Apple Silicon HW testing pending)
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Always run manual testing and UI checks against an **isolated temporary `NADIA_STATE_DIR`** so personal memories, calendars, and chats stay untouched:

```powershell
$env:NADIA_STATE_DIR = Join-Path $env:TEMP "nadia_dev"
```

---

## 3. Non-Negotiable Engineering Invariants

1. **Honest metrics only:** Never present formula estimates (`Est tok/s*`) as measured benchmarks. Always disclose real trade-offs, hardware scopes, and failures.
2. **Release & performance-impact benchmark sweep:** If your change can affect inference speed, memory, prompt assembly, KV/context guarding, or UI polling, run:
   ```bash
   python benchmarks/run_v05_tiered_ui_context.py --release <ver> --out docs/benchmarks/results/<file>.json
   ```
3. **Zero `.github/workflows/*.yml`:** Do not add paid GitHub Actions CI workflows. All checks run locally.
4. **Zero `.innerHTML` / DOM-safe UI:** Use `document.createElement` and `textContent` in new JS modules; avoid external CDNs (the Companion UI must work 100% offline). Keep `type="checkbox"` out of `index.html` (use `.pill-toggle` / `.seg-btn` matching project styling).
5. **Never commit artifacts or secrets:** Do not commit `.gguf`, `.onnx`, `.bin`, `.venv/`, `~/.nadia/`, API keys, or personal data.
6. **PowerShell 5.1 compatibility:** In `.ps1` scripts and Windows commands, avoid `&&` and `||`; chain with `;` and check `$LASTEXITCODE`.
7. **Simple & Pro parity:** New UI features should remain friendly and jargon-free in **Simple** mode (using `data-simple-only` / `data-pro-only` where appropriate).

---

## 4. Contributing Specialists & Pixel-Art Mascots

- **Pre-built specialist agents (`0 MB` idle, opt-in only):** Defined in `src/nadia/agents/catalog.py`. Every tool in `allowed_tools` must exist in `DEFAULT_TOOL_MANAGER.specs`, and `allow_writes` must default to `False`.
- **Custom `28×28` pixel-art mascots:** Drop a folder under `~/.nadia/mascots/<id>/mascot.json` or run:
  ```bash
  nadia ui mascot init my-fox --mode pixel_grid
  nadia ui mascot validate ~/.nadia/mascots/my-fox/mascot.json
  ```
  Every pack must include all 6 animated states (`idle`, `listening`, `thinking`, `searching`, `speaking`, `sleep`) with matching `frame_offsets`.

---

## 5. Pre-PR Verification Checklist

Before opening a pull request, run all local checks and confirm zero errors:

```bash
ruff check src tests benchmarks
pytest -v
nadia apps validate
nadia installer validate
```

For manual multi-mode checks (Lite/Full UI, `--serve-only`, QR pairing, Docker, Voice, RAG), see [docs/QA_GUIDE.md](docs/QA_GUIDE.md).
