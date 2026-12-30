# N.A.D.I.A. Offline Handbook — Features & How They Work

## Hot & Cold Tools (Why Prompts Stay Tiny & Fast)
N.A.D.I.A. has dozens of built-in tools (weather, math, calendar, recipes, budget, Home Assistant, Docker, RAG, persona agents, MCP). To avoid slowing down small `1B-4B` models:
- **HOT tools (`4` core tools)** stay in the compact prompt at all times (`web_search`, `get_weather`, `calculate`, `get_current_datetime`).
- **COLD tools** stay unloaded (`0` idle prompt tokens, `0` startup import RAM) until your question mentions matching keywords, and unload automatically after idle time or via `nadia tools unload`.

## Auto-Optimal Context & KV Cache Quantization
`compute_optimal_context()` chooses the largest safe context window (`4K` to `128K`, up to `1M` on big machines) and KV quantization (`q4_0`, `q8_0`, or `f16` where needed like `olmoe-1b-7b-q4`). Combined with an invariant static system prompt prefix, `llama-server` reuses its KV prefix cache across turns (cutting Turn-2 TTFT by ~41%-62%).

## Adaptive User Memory & Corrections (Phase 16A)
- **Core User Card (`<= 500 chars`):** Short stable profile kept in the static prompt so KV caching stays fast.
- **Episodic Memory (`SQLite FTS5`):** Preferences, facts, and repeatable workflows (`0 MB` idle RAM, max 500 per profile, TTL decay). Only the top 2-3 matching items inject right before your message.
- **Deterministic Correction Rules (`< 1 ms`):** Aliases like `"desk lamp" -> light.office_strip` apply before the LLM runs so small models stop repeating mistakes.
- **Learning Modes:** **Ask First** (`ask`, default — shows a 1-tap A2UI card), **Auto** (`auto`), or **Off** (`off`).

## Hot & Cold Online Knowledge Cache (Phase 16B)
When N.A.D.I.A. looks something up online, it stores cited snippets in a two-tier cache:
- **Hot cache:** 32 recent lookups in memory (`< 1 MB`, `< 1 ms`).
- **Cold cache:** `SQLite FTS5` on disk (`0 MB` idle RAM, `20 MiB` cap) with freshness TTLs (`volatile`: 15 min for weather/news, `semi_fresh`: 7 days for releases/versions, `evergreen`: 90 days for facts/guides).
If you go offline or ask the same question again, N.A.D.I.A. answers from the cached cited snippets.

## Interactive A2UI Cards (`a2ui/v1`) & Simple / Pro Mode
N.A.D.I.A. can display safe declarative interactive cards inside chat and the floating quick-chat window—multiple-choice questions, "Remember this?" cards, toggles, phone QR pairing, setup buttons, and confirmations—with **zero arbitrary HTML or JavaScript execution**. The bottom-left **Simple | Pro** toggle keeps everyday use clean and jargon-free in `Simple` mode (default) while unlocking `Tools`, `Models`, `Optical`, `OCR`, `Ctx`, and `Archive` in `Pro` mode. Press `Ctrl+K` or `Alt+Space` anytime to toggle the Floating Mochi Concierge.

## Local Document RAG & Vision Chat (Phase 8)
- **Local Docs (`nadia docs`):** Drop PDF, Markdown, TXT, CSV, or DOCX files into `#viewMemory` (SQLite FTS5 + BM25, `0 MB` embedding RAM, exact file/page citations).
- **Images:** Models started with `--mmproj` analyze images natively. Without `--mmproj`, N.A.D.I.A. automatically runs transient local OCR (`nadia-vision`) to read text from screenshots or photos.

## Persona Agents, MCP, Docker, Privacy, Appliance & Ecosystem
- **Persona Agents (`nadia agents`):** Lightweight `~1-2 KB` JSON personas sharing one resident LLM with isolated history, optical namespace, and scoped tool allowlists. Supports `@agent-id` handoffs (`max_hops=1`) and recurring schedules (`nadia schedule`).
- **MCP (`nadia mcp`):** Connects external MCP servers as COLD tools, and `nadia mcp serve` exposes N.A.D.I.A.'s safe local tools to IDEs/agents.
- **Docker Services (`nadia docker`):** 10 curated pinned-tag blueprints with loopback defaults, memory caps, plain-English manual setup steps, confirmation gates, and a 4-option safe network exposure guide (loopback / LAN+firewall / HTTPS reverse proxy / Tailscale-WireGuard).
- **Household Profiles, PII Redactor & Encrypted Backup (`nadia profiles`, `nadia backup`):** Admin/Member/Kid-safe isolation, outbound secret/email/IP redaction before web search, and stdlib PBKDF2 + CTR-SHA256 + HMAC-SHA256 encrypted archives.
- **Hibernate, Governor & Doctor (`nadia doctor`):** One-click **Free RAM** hibernate (`NKV3`), battery/thermal governor, and 10-point self-diagnostics.
- **FIM, `.nadia-pack` & Eval (`nadia ide-config`, `nadia pack`, `nadia eval`):** Local IDE autocomplete (`POST /v1/completions`), zero-code-exec shareable packs, and side-by-side A/B benchmarking.
