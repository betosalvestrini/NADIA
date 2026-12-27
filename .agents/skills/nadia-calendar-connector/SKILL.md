---
name: nadia-calendar-connector
description: Connect and manage local, ICS, Google Calendar (REST v3), and CalDAV calendars in N.A.D.I.A. with safe read-only defaults and explicit --allow-side-effects write guardrails.
---

# N.A.D.I.A. Multi-Provider Calendar Connector

Zero extra Python dependencies (pure stdlib + `httpx`).

## Supported Providers
1. **`local` (built-in, default):** Full CRUD + RFC 5545 `.ics` import/export in `calendar_local.json`.
2. **`ics` (Google Secret ICS / Outlook / iCloud / Nextcloud):** Read-only feed subscription (`validate_public_url()` SSRF-guarded).
3. **`google` (Google Calendar REST API v3):** Uses `NADIA_GOOGLE_ACCESS_TOKEN` or OAuth tokens saved by `nadia calendar auth-google` (`calendar_tokens.json` with auto-refresh).
4. **`caldav` (RFC 4791 — Apple iCloud, Nextcloud, Fastmail, Radicale):** Uses `REPORT` + `PUT` + `DELETE` with credentials read from `--password-env`.

## Common Commands
```powershell
nadia calendar sources
nadia calendar add "Team Sync" --start "tomorrow 10:00" --duration 30
nadia calendar events tomorrow
nadia calendar free tomorrow --duration 60
nadia calendar import-ics .\schedule.ics
nadia calendar export-ics .\backup.ics

# Connect a read-only ICS feed
nadia calendar connect --name family --provider ics --url https://example.com/family.ics

# Connect Google Calendar
nadia calendar auth-google --client-id <CLIENT_ID>
nadia calendar connect --name google --provider google --calendar-id primary
```

## Safety Guardrail & Cross-Calendar Duplicate Merge
Remote writes and deletes (`google`, `caldav`) **require `--allow-side-effects`** OR toggling **Allow Connected Calendar Writes** ON in **Settings → Integrations** (`POST /nadia/ui/calendars/permission`). `merge_calendar_events` scans across all connected calendars (including `ics`, `google`, and `caldav`) to find duplicates and overlaps; when write permission is granted on `google` or `caldav`, edits and merges apply directly to the remote calendar. Local calendar writes stay under `LOCAL_STATE`.

## Workspace Calendar UI (`v0.5.0`)
The **Calendar** tab defaults to Google Calendar's layout (`Month`, `Week`, `Day`, and `Schedule` views) with a compact hidden `+ Create` popover and no destructive `Merge Overlaps` button (merging runs through the N.A.D.I.A. chat skill).
