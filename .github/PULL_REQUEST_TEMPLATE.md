## Summary
What changed and why?

## Affected Areas
- [ ] Core orchestrator / CLI / Gateway
- [ ] Companion UI (Simple & Pro parity, zero `.innerHTML`, zero external CDN)
- [ ] Specialist agent / mascot pack (`0 MB` idle, `allow_writes=False`)
- [ ] Benchmark / Evaluation / Docs
- [ ] Standalone layer repo (link PR if applicable)

## Local Verification (no paid CI workflows)
- [ ] `ruff check src tests benchmarks`
- [ ] `pytest -v`
- [ ] `nadia apps validate` & `nadia installer validate` (if touching UI/apps/installers)
- [ ] Measured benchmark sweep attached (if change can affect speed, RAM, context, or polling)
- [ ] Refreshed `assets/` screenshot(s) (if visible UI changed, isolated temp `NADIA_STATE_DIR`)
- [ ] Zero `.github/workflows/*.yml`, models, or secrets committed
