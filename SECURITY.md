# Security Policy

## Security Philosophy

N.A.D.I.A. is **local-first, least-privilege, and zero-hidden-telemetry**:

- **Loopback default:** `nadia serve` binds to `127.0.0.1` by default. Non-loopback binds (`0.0.0.0` / LAN) automatically require a generated Bearer / `X-NADIA-Token` API key unless explicitly overridden.
- **No silent side effects:** Remote calendar writes, Docker start/stop/up/down, Home Assistant locks/alarms/covers, agent deletion, and side-effect tools require explicit opt-in flags or confirmation.
- **Sandboxed local tools:** File tools (`list_files`, `read_text_file`) are restricted to `Desktop`, `Documents`, and `Downloads`. HTTP fetching blocks loopback, link-local, metadata (`169.254.169.254`), and private ranges (SSRF guard) unless explicitly opted into LAN discovery/connectors.
- **Safe declarative UI (`a2ui/v1`):** Interactive agent cards use a strict JSON component allowlist with **zero raw HTML or JavaScript execution**.
- **Zero hidden telemetry:** Optional local feedback, adaptive tool promotion, and idle memory consolidation all default to **Off** (`False`) and remain strictly on your device.
- **Secrets handling:** API keys and connector tokens are stored locally with restricted permissions (`0600` on POSIX), scrubbed from tool logs, and never committed to source control. Use `nadia backup export` for encrypted `.nbak` backups (PBKDF2 + CTR-SHA256 + HMAC-SHA256).

## Reporting a Vulnerability

If you discover a security issue (e.g., SSRF bypass, path traversal, auth bypass, secret leak, or unsafe command injection):

1. **Do NOT open a public GitHub issue** with exploit details or active secrets.
2. Report privately via **GitHub Security Advisories** on [`betosalvestrini/NADIA`](https://github.com/betosalvestrini/NADIA/security/advisories).
3. Include:
   - Affected version / commit SHA
   - Minimal reproduction steps (using an isolated `NADIA_STATE_DIR`)
   - Impact assessment and suggested fix (if known)

Please allow reasonable time for triage, a fix, and coordinated disclosure before posting publicly.
