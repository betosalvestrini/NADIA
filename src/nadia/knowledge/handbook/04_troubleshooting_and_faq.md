# N.A.D.I.A. Offline Handbook — Troubleshooting & FAQ

## Why is a model slow or using too much RAM?
- Check `nadia doctor` (or `GET /nadia/doctor`) for memory, disk, swap, and backend diagnostics.
- Use a smaller model matched to your RAM tier: `llama-3.2-1b-q4` or `qwen3.5-2b-mtp-q4` on 4 GB, `gemma-4-e2b` on 8 GB, `gemma-4-e4b` or `qwen3-30b-a3b-q2` on 16 GB.
- Click **Free RAM** (hibernate) in the top bar to unload the active model down to ~60 MB idle RAM and restore later.

## Does N.A.D.I.A. work offline?
Yes. Local chat, tools (calendar, tasks, recipes, budget, calculator, local docs RAG, optical recall), voice, **this handbook**, and any previously cached web lookups in the **Cold Web Knowledge Cache** all work with zero internet.

## Why did N.A.D.I.A. not search the web?
- Self-help questions about N.A.D.I.A. are answered directly from the **Offline Handbook**.
- Conceptual/coding questions skip unnecessary web searches to stay fast.
- Repeated queries reuse the **Hot/Cold Web Knowledge Cache** until their freshness TTL expires (ask to *"refresh"* or pass `force_refresh=true` to bypass).

## GPU / NPU Notes on Windows
- On **Windows Snapdragon / Adreno** laptops, prefer `--gpu-backend opencl-adreno` over Vulkan (Adreno Vulkan drivers can hang on shader init). CPU `mmap` is often faster on unified-RAM Snapdragon X Plus for MoE models.
- On **Qualcomm Hexagon NPU (`qnn`)**, `onnxruntime-qnn >= 2.9` + `onnxruntime-genai >= 0.20` require registering `onnxruntime_providers_qnn.dll`.

## How do I back up or move N.A.D.I.A. to another computer?
Run `nadia backup export my-nadia.nbak` to create a single encrypted archive (PBKDF2 + CTR-SHA256 + HMAC-SHA256) containing your configuration, agents, mascots, recipes, and memories.

## Does N.A.D.I.A. collect telemetry?
No. There is zero cloud telemetry. Optional local-only feedback capture, adaptive tool promotion, and idle memory consolidation are all **off (`False`) by default**.
