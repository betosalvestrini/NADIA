# N.A.D.I.A. — Phase 1.5 Closure Report

**Date:** 2026-12-26  
**Phase 1.5 Verdict:** **`CLOSED` (`INTEGRATION_TESTED` & `HARDWARE_VALIDATED` on Windows 11 ARM64 `15.60 GiB` Snapdragon X Plus)**  
**Phase 1 Physical Acceptance:** **`PENDING`** (separate milestone: genuine 4 GB Linux 30-minute soak test)  
**Test Suite:** `0` lint errors, **`62/62` tests passing** across all 7 repositories

---

## 1. Can We Close Phase 1.5?

**Yes.** Every engineering, methodology, and gateway-reliability gap identified for Phase 1.5 in the 2026-12-26 feedback has been addressed with committed code, committed reproducible benchmark scripts, and raw JSON evidence (schema v1.0):

| Phase 1.5 Closure Criterion | Status | Evidence |
| :--- | :---: | :--- |
| Zero-config setup (`nadia setup`) with tight-RAM fallback | **PASS** | `src/nadia/cli.py`, `test_cli_setup_dry_run` |
| Honest `htp_ready` & QNN provider inspection | **PASS** | `nadia-compute` `7bbd2fd` (`inspect_qnn_model_providers()`) |
| Live QNN SSE streaming (`[DONE]`, internal TTFT) | **PASS** | `15` chunks, `122.5 ms` internal TTFT, `65.52 tok/s` decode, `saw_done: true` |
| Live QNN 2-client HTTP concurrency (`qnn_lock`) | **PASS** | `[200, 200]` simultaneous HTTP POSTs, zero crashes |
| Live mid-stream client cancellation + recovery | **PASS** | Aborted after `3` chunks; follow-up HTTP POST returned `200` |
| Repeated 5-run controlled 1B benchmark | **PASS** | [1b.md](benchmarks/1b.md) — CPU `71.28` vs OpenCL `27.52` median `tg` |
| Repeated 5-run controlled 1.5B QNN benchmark | **PASS** | [1.5b.md](benchmarks/1.5b.md) — `61.39` median `tg` (`61.33–62.09`), `provider_configured=['qnn']` |
| Controlled 5-run 3B single-variable ablation + same-client Ollama | **PASS** | [3b.md](benchmarks/3b.md) — `--no-repack`: `-1.87 GiB` RSS, `-61%` pp, flat `tg` (`34.96` vs Ollama `22.01`) |
| Fair 5-run 8B comparison (`--reasoning-budget 0` on **both**) | **PASS** | [8b.md](benchmarks/8b.md) — raw `8.123 GiB` failed 4K recall; NADIA `4.871 GiB` passed `3/3` |
| Reconciled docs, `GiB`/`GB` units & restored low-RAM failure | **PASS** | [BENCHMARKS.md](BENCHMARKS.md), [PHASE1_REPORT.md](PHASE1_REPORT.md), [3b.md](benchmarks/3b.md) |
| 20-question text-index retrieval + abstention eval | **PASS** | `recall@3 = 1.000`, `precision@3 = 0.682`, `abstention = 1.000`, `0.12 ms` median |
| Reproducible scripts & raw JSON committed in git | **PASS** | `benchmarks/run_suite.py`, `benchmarks/run_1b_8b_gateway.py`, `docs/benchmarks/results/*.json` |

---

## 2. Transparent Limitations & Small-Model Finding

- **Gateway text-index recall (`qwen2.5-1.5b-qnn`)**: Even after prepending compact bulleted facts directly to the user turn, the live gateway test returned all `3` archived pages (`110` prompt tokens, `122.3 ms` TTFT, `63.20 tok/s` decode) and answered **`2/3`** accurately (`49283`, `142.7 ms`), while the small 1.5B model erroneously stated `BUILD_CODE` was *"not explicitly stated in the given text"*. This confirms retrieval success ≠ guaranteed 1.5B extraction accuracy.
- **No physical 4 GB Linux soak yet**: All low-memory results (`0.31–0.66 tok/s` `FAIL`) are high-pressure simulations on a `15.60 GiB` Windows ARM64 host. Physical 4 GB Linux validation remains a distinct acceptance milestone.
- **No live image OCR or voice STT/TTS yet**: `nadia-vision` is currently a text-index retrieval store; `nadia-voice` is contracts and Gate 6 evaluator. Both live pipelines are Phase 4 scope.

---

## 3. Ready-to-Start Next Milestones

With Phase 1.5 **CLOSED**, the codebase is clean, modular, decoupled, and backed by reproducible 5-run benchmark scripts. Recommended parallel/next steps:
1. **Proceed to Phase 2**: `kvtc-poc` inter-turn KV compression and `SubTernary` / `openset-llm` unified speculative decoding (measuring every gain against the exact `benchmarks/run_suite.py` baseline!).
2. **Track separately when hardware is available**: Physical **4 GB Linux 30-min soak** (`Phase 1 ACCEPTANCE_PASSED`), measured **`BitNet b1.58 2B4T`** run, and **`v0.1.0` git tags** across all 7 repos.
