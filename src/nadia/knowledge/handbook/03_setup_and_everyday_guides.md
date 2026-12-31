# N.A.D.I.A. Offline Handbook — Setup & Everyday Guides

## Getting Started (Non-Technical Quick Path)
- Run `nadia setup --interactive` (or `python scripts/setup_wizard.py`) to inspect your hardware, pick a matching model, choose your mascot/theme, pick learning mode (`Ask First`, `Auto`, or `Off`), and review optional local feedback toggles.
- Launch the assistant with `nadia serve <model-id>` and open `http://127.0.0.1:8080/ui` (or run `nadia ui open`).

## Connecting Calendars (Google, iCloud/Nextcloud CalDAV, ICS)
- Open **Settings -> Integrations** (or ask Mochi *"show setup options"*).
- **ICS Read-Only:** Paste any private `.ics` feed URL (**strictly read-only** — cannot create, edit, or delete events).
- **Google Calendar (OAuth):** Use the guided in-browser Google OAuth wizard and explicitly enable **Allow Connected Calendar Writes** only if you want Mochi to create/edit events.
- **CalDAV (Apple iCloud / Nextcloud):** Enter your CalDAV URL and app-specific password (stored in a restricted `0600` local vault).
- See `05_connections_reference.md` for the full read-only vs read+write matrix and LAN/Docker troubleshooting.

## Connecting Home Assistant & Self-Hosted Services
- Go to **Settings -> Integrations -> Connected Services** or run `nadia connectors discover-lan` to scan your local network.
- All connectors default to **read-only**. Enable writes only when ready; dangerous actions (`lock`, `alarm_control_panel`, `cover`, deletes) always require confirmation.

## Setting Up Self-Hosted Docker Services Safely
- Open the **Services** tab (or run `nadia docker catalog`).
- Draft a stack with `nadia docker draft <service>` — Compose files default to `127.0.0.1` loopback with pinned image tags and RAM limits.
- Use `nadia docker expose <service>` to compare safe exposure options: loopback-only, LAN + firewall, HTTPS reverse proxy (Caddy/Traefik), or zero-port-forward VPN (Tailscale/WireGuard).

## Creating Persona Agents & Schedules
- Open the **Agents** tab or simply tell Mochi in chat: *"Create a study coach agent with read-only tools."*
- Mention `@agent-id` at the start of a message to hand off a single turn cleanly.

## Managing Learned Memory & Offline Web Cache
- Open **Memory** in the left rail to edit your **Core Card**, inspect/pin/forget learned preferences or aliases, switch between **Ask First / Auto / Off**, toggle optional local feedback, or view/clear the **Offline Web Knowledge Cache**.
- CLI shortcuts: `nadia memory list`, `nadia memory remember "<text>"`, `nadia memory web-cache`, `nadia memory handbook "<query>"`.

## Serve-Only Mode & 5-Second Thin-Client Pairing (Phase 17)
- Turn an old 4-8 GB laptop into a headless LLM + tools server with:
  `nadia serve <model-id> --host 0.0.0.0 --port 8080 --serve-only --node-name "Living Room Laptop"`
- In `--serve-only` mode, N.A.D.I.A. skips mounting `/ui` routes and widget polling so RAM goes to the model, forces Bearer token auth on non-loopback binds, optionally advertises `_nadia._tcp.local.` via mDNS, and prints a pairing URI (`nadia://pair?...`).
- Generate or inspect pairing info anytime via `nadia pair` or `GET /nadia/pair/qr?format=svg`.
- Thin clients (Android/iOS or Desktop) send `X-NADIA-Client-Caps: stt=device,tts=device,ui=remote,ocr=device` so the server never wastes RAM loading sidecars the client handles locally.

## Upcoming Phases (18-21)
- **Modern Cozy UI (Phase 18), Tauri Desktop & Android-First App (Phase 19), One-Click Installers (Phase 20), and Full Multi-Mode QA Guide (Phase 21):** Bringing the same warm Mochi experience across Windows, Linux, Android, and iOS with zero terminal setup.
