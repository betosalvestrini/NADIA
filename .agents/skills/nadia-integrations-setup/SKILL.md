---
name: nadia-integrations-setup
description: Assist users with setting up and troubleshooting N.A.D.I.A. integrations (Google Calendar ICS/OAuth, Apple iCloud/Nextcloud CalDAV, Outlook ICS, Voice, Optical OCR, and Hot/Cold tools) honestly without fabricating credentials or actions.
---

# N.A.D.I.A. Integrations Setup Guide

Always verify live state first (`nadia calendar sources`, `nadia tools lifecycle`, or `integration_setup_guide`) — **never claim an external calendar or account was updated unless it is actually connected and authorized**.

## Google Calendar
1. **Read-Only (~10 seconds, recommended first step):**
   - Open Google Calendar → Settings → *Secret address in iCal format*.
   - Connect via **Customize → Integrations** (provider: `ics`) or CLI:
     ```powershell
     nadia calendar connect --name google-ics --provider ics --url "<SECRET_ICS_URL>"
     ```
2. **Read + Write (OAuth REST v3 — In-Browser Wizard or CLI):**
   - In the UI, open **Settings → Integrations**, enter your Desktop OAuth Client ID, click **Get Auth Link**, paste the returned code + Client Secret, click **Connect Google Calendar**, and toggle **Allow Connected Calendar Writes** ON (`POST /nadia/ui/calendars/permission`).
   - Or via CLI:
   ```powershell
   nadia calendar auth-google --client-id "<CLIENT_ID>"
   nadia calendar auth-google --client-id "<CLIENT_ID>" --client-secret "<SECRET>" --code "<CODE>"
   nadia calendar connect --name google --provider google --calendar-id primary
   nadia serve gemma-4-e2b --allow-side-effects
   ```

## Apple iCloud / Nextcloud / Fastmail / CalDAV
```powershell
nadia calendar connect --name icloud --provider caldav --url "<CALDAV_URL>" --username "<EMAIL>" --password-env NADIA_CALDAV_PASSWORD
```

## Outlook / Other `.ics` Feeds
```powershell
nadia calendar connect --name outlook --provider ics --url "<ICS_URL>"
```

## Voice, OCR & Tools
- Voice sidecars: `nadia voice setup`
- Cross-platform `onnx-ppocr` OCR (`7.8 MB`): `nadia vision setup`
- Hot/Cold lifecycle & audit: `nadia tools lifecycle`, `nadia tools audit`, `nadia tools unload`
