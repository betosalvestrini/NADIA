---
name: nadia-docker-services
description: Help users understand, safely draft, deploy, monitor, and expose self-hosted Docker services (Home Assistant, Mealie, Sure, Paperless-ngx, Jellyfin, Pi-hole, Nextcloud, n8n, Vaultwarden) and connect them into N.A.D.I.A.
---

# N.A.D.I.A. Guided Docker Services Skill

Use this skill when the user wants to run a self-hosted app with Docker, understand what a service does, check running containers, or learn how to expose a service safely on their network.

## Safe Coaching Workflow
1. **Explain first:** call `docker_explain_service(service_id)` to explain in plain English *what the service does*, its RAM/disk requirements, host fit (`nadia-profiler`), and any manual steps the user must perform (admin account, API key, secrets).
2. **Draft safely:** call `docker_draft_compose(service_id)` to write a pinned-tag, `mem_limit`-capped, loopback-bound (`127.0.0.1`) Compose file under `~/.nadia/stacks/<id>/docker-compose.yml`.
3. **Always confirm before running containers:** call `docker_manage_service(action="up", target=service_id, confirm=True)` **only after** the user explicitly approves.
4. **Explain safe network exposure:** call `docker_network_exposure_guide(service_id)` and clearly compare loopback-only, LAN + firewall, HTTPS reverse proxy (Caddy/Traefik), and zero-port-forward VPN tunnels (Tailscale/WireGuard). Warn against exposing plain HTTP admin panels directly to the internet.
5. **Connect to N.A.D.I.A.:** once running, guide the user through any manual API key setup and hand off to Phase 7's `discover_and_draft_connector`.
