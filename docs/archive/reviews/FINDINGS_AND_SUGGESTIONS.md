# N.A.D.I.A.: Findings and Suggestions

*Review of the v2 deck and the first code draft (github.com/betosalvestrini/NADIA, commit 1f22410), 26 December 2026. No real model or engine was run.*

## Verdict

**The direction is right, but the first draft cannot yet run a model reliably.** The code already works the way suggested earlier: N.A.D.I.A. orchestrates existing engines instead of being one new stack. The 23 tests pass and lint is clean, but `nadia run` crashes and several engine commands do not match the engines they call.

## Code issues

**Evidence:** "Ran" means I reproduced it. "Read" means I found it in the source of this repo or the upstream engine.

### Blocks launching a model

| Issue | Where | Evidence |
|---|---|---|
| `nadia run <model>` crashes, even with `--dry-run` (unfilled option objects are passed to `deploy`) | `cli.py` | Ran |
| `deploy --serve` passes no `backend_port` to `serve`, so the internal port is invalid | `cli.py` | Read |
| `-fa` is emitted without a value. Current ik_llama.cpp takes the next argument (`-ctk`) as its value and rejects it | `backends/ik_llama.py` | Read |
| Chat mode can pick the server program instead of `llama-cli` | `ik_llama.py`, `manager.py` | Read |
| Built backends are never found: builds land in `~/.nadia/backends/`, lookup searches PATH and `~/.nadia/bin` | `manager.py` | Read |
| BitNet is cloned without its submodule, and upstream builds through `setup_env.py`, not plain CMake | `manager.py`, `bitnet.py` | Read |
| openset-llm has no CMake project at its root. Its launcher takes model IDs rather than file paths, and has no `--ram-floor-gb` | `backends/openset.py` | Read |
| BitNet and ik_llama both accept `llama-server`, so one can pick up the other's program | `backends/` | Read |

### Does not do what the docs say

| Issue | Where | Evidence |
|---|---|---|
| `--moe-cache-cpu-share` does not stream experts from SSD. It tunes a GPU expert cache that stays off without `--moe-cache-mib` | `ik_llama.py` | Read |
| `--mlock` can be added for MoE models larger than RAM, which works against streaming | `governor.py`, `ik_llama.py` | Read |
| `--stream-experts` does not appear in BeeBit's source | `openset.py` | Read |
| NPU mode sets `-ngl 0`, so nothing is sent to the NPU | `ik_llama.py` | Read |
| On Linux, finding the Vulkan library is treated as having a usable GPU | `hardware/probe.py` | Read |

### Gateway, benchmark and catalog

| Issue | Where | Evidence |
|---|---|---|
| Streaming chat requests will fail: the gateway expects a single JSON reply | `server/app.py` | Read |
| The memory gate takes its baseline after the model is loaded, so it can pass while the model is over budget | `bench/runner.py` | Read |
| 8 of 14 catalog models have no download source | `catalog/models.yaml` | Read |
| Gemma 4 E4B is labelled sparse MoE; I believe it is not, so check | `catalog/models.yaml` | From memory |

## Deck compared with code

| Deck | Code today |
|---|---|
| Six layers | README and spec describe five |
| Voice interface | Not present |
| OCR and document recall | Not present |
| Unified speculative decoding | Interface stub only |
| Hardware routing | Basic offload flags; dispatcher is a stub |
| MoE streaming | Intended, but see the issues above |

The README is open that Phases 2–4 are scaffolding. Phase 1 is marked complete, and I would reopen it until the launch issues are fixed.

## Suggestions

1. **Get one path working end to end** on a real machine: ik_llama.cpp or llama.cpp with a small model, from `probe` to a chat reply.
2. **Cut the engine list** until that works. Each adapter is a separate thing to keep in step with its upstream.
3. **Test commands against the real engines.** The current tests pass without catching these problems.
4. **Then add MoE streaming**, checking Janas (no adapter yet) against plain memory-mapped loading.
5. **Keep documents and voice as separate services**, added after the LLM service is stable.
6. **Label speed figures as estimates.** They come from a formula, not a measurement.
7. **Align the deck, README and spec** on layer count and on what exists today.

## Design notes that still apply

- Ternary kernels need ternary models, so treat that as a separate "lite" profile.
- Speculative decoding and MoE streaming may work against each other; keep both only if measurements support it.
- An integrated GPU shares memory bandwidth with the CPU.
- "Frontier AI" overstates it. "The most local AI your machine can run" is easier to defend.

## References

- Repository: https://github.com/betosalvestrini/NADIA
- ik_llama.cpp: https://github.com/ikawrakow/ik_llama.cpp
- BitNet: https://github.com/microsoft/BitNet
- openset-llm: https://github.com/opensetlabs/openset-llm
- BeeBit: https://github.com/layer8labs8/beebit
- Janas: https://github.com/prabanta-dev/janas
- SubTernary paper: https://arxiv.org/abs/2610.28671
