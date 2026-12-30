---
name: nadia-persona-agents
description: Design, create, configure, and manage independent lightweight persona agents (~1-2 KB JSON manifests sharing one local LLM) directly from chat or the Agents UI tab.
---

# N.A.D.I.A. Independent Persona Agents Skill

Use this skill when the user asks to create, customize, clone, or manage a specialized persona agent (e.g., *Meal Planner*, *Coding Reviewer*, *Home Sentinel*, *Language Tutor*).

## Design Checklist (Keep It Lightweight & Least-Privilege)
1. Ask concisely (only if missing):
   - **Name & purpose** (`id` in lowercase kebab-case, e.g., `meal-planner`).
   - **Tone & instructions** (`system_prompt`, kept invariant for KV prefix cache reuse).
   - **Mascot, theme, & voice** (`female` or `male`, reusing zero-extra-RAM Kokoro/Piper presets).
   - **Least-privilege tool allowlist** (`allowed_tools` — grant ONLY what the persona needs!).
   - **Write permission** (`allow_writes=False` by default; ask explicit confirmation before enabling).
2. Preview the manifest briefly for the user before saving.
3. Call `create_agent_persona(...)` (or `update_agent_persona(...)` / `delete_agent_persona(...)` with `confirm=True` only after explicit approval).
4. Tell the user they can switch to the new agent anytime in the **`Agents`** tab or invoke it inline with `@<agent-id> <prompt>` (`max_hops=1`, audited).

## CLI Equivalents
```powershell
nadia agents list
nadia agents create my-tutor --name "Study Tutor" --tools "search_local_docs,add_note,set_timer"
nadia schedule add home-concierge morning --schedule daily:07:30 --prompt "Give me my morning briefing."
```
