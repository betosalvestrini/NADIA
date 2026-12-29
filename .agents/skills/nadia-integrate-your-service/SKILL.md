---
name: nadia-integrate-your-service
description: Discover all available endpoints of any self-hosted service (live OpenAPI probe, upstream OpenAPI spec/docs, and safe read-only GET route checks), draft a least-privilege connector manifest, and safely connect it to N.A.D.I.A.
---

# N.A.D.I.A. — Integrate Your Service (Phase 7)

Use this skill when a user wants to connect an existing self-hosted service (such as **Sure / `sure.am`**, Firefly III, Mealie, n8n, or any REST/OpenAPI service) into N.A.D.I.A. without editing core code.

## 3-Layer Endpoint Discovery Workflow

The built-in COLD skill `discover_and_draft_connector` and CLI `nadia connectors discover` always search all available endpoints in three safe layers:

1. **Live OpenAPI / Swagger Probe**: checks `/openapi.json`, `/openapi.yaml`, `/swagger.json`, `/api-docs`, `/v3/api-docs`, and related routes on the target `base_url` (with SSRF protection and pinned origin).
2. **Known Upstream OpenAPI Spec & Documentation**: matches well-known self-hosted services (e.g., `sure` → `we-promise/sure` `docs/api/openapi.yaml` with 93 paths) and parses all paths, HTTP methods, parameters, and `securitySchemes` (such as `X-Api-Key` or Bearer tokens).
3. **Safe Read-Only Live Verification**: sends unauthenticated read-only `GET` probes (such as `/up`, `/health`, `/api/v1/accounts`, `/api/v1/usage`) to confirm reachability (`200`) and auth requirements (`401`/`403`) without fabricating credentials or modifying state.

## CLI Commands

```powershell
# List built-in blueprints (sure, firefly-iii, mealie, n8n) and saved connectors
nadia connectors templates
nadia connectors list

# Discover all endpoints and save a safe disabled, read-only draft
nadia connectors discover sure --base-url http://192.168.1.48:3002 --allow-lan --save-draft

# Import an OpenAPI 3.x / Swagger 2.0 YAML or JSON spec directly
nadia connectors import-openapi path/to/openapi.yaml --id my-service --base-url http://192.168.1.10:8000 --allow-lan

# Validate, store API key locally (0600 vault), test connectivity, and enable
nadia connectors validate sure
nadia connectors set-secret sure --prompt
nadia connectors test sure
nadia connectors enable sure

# Opt into write/delete actions only when explicitly desired
nadia connectors allow-writes sure --on
```

## Connecting Sure (`sure.am`) Example

1. Discover endpoints from your LAN instance:
   ```powershell
   nadia connectors discover sure --base-url http://192.168.1.48:3002 --allow-lan --save-draft
   ```
   This discovers Sure's official OpenAPI spec (`X-Api-Key` header auth), verifies `/up` (`200`) and `/api/v1/accounts` (`401`), and writes `~/.nadia/connectors/sure.json` with `enabled: false` and `allow_writes: false`.
2. In **Settings → Integrations → Connected Services**, paste your Sure API key (or set the `SURE_API_KEY` env var / run `nadia connectors set-secret sure`).
3. Click **Test** to confirm authenticated access, then click **Enable** (leave **Writes Off** for read-only safety, or toggle **Writes On** when you want N.A.D.I.A. to create/edit records).

## Security Invariants

- **Least-Privilege Defaults**: every newly discovered, imported, or drafted connector starts with `enabled: false` and `allow_writes: false`.
- **Pinned-Origin SSRF Guard (`validate_connector_url`)**: requests must match the manifest's exact `(scheme, host, port)`. LAN/private IPs require explicit `allow_lan: true`. Cloud metadata (`169.254.0.0/16`, `fe80::/10`, `0.0.0.0`) is **always** blocked.
- **No Redirect Following**: `httpx` runs with `follow_redirects=False` and caps responses at `256 KB`.
- **Confirmation Gate on High-Risk Writes/Deletes**: destructive actions return `[CONFIRMATION REQUIRED]` until explicitly confirmed by the user.
- **Secret Isolation**: tokens live in env vars (`secret_env`) or the local `0600` `~/.nadia/connector_secrets.json` vault. Secrets are never returned by API endpoints, never sent to the LLM prompt, and scrubbed from tool outputs and `~/.nadia/tool_audit.jsonl`.
- **Zero Idle Footprint**: enabled connector actions register as **COLD** lazy-loaded tools (`0` idle prompt tokens on unrelated turns; evicted on `unload_all_cold()`).
