# N.A.D.I.A. Offline Handbook — Connections Reference

Accurate, verified reference for connecting calendars, smart-home devices, and self-hosted services to N.A.D.I.A.

## Calendar Access Matrix (Read-Only vs Read+Write)

| Provider | Connection Method | Read Events | Create / Edit / Delete Events | Requires |
| :--- | :--- | :---: | :---: | :--- |
| **Local N.A.D.I.A. Calendar** | Built-in (`local`) | Yes | Yes | Nothing (stored locally) |
| **Google Calendar (`.ics`)** | Secret address in iCal format (`/basic.ics`) | Yes | **No (Read-Only)** | Paste secret `.ics` link |
| **Google Calendar (OAuth)** | In-browser Google OAuth wizard | Yes | Yes (with toggle) | Cloud OAuth Client ID + **Allow Connected Calendar Writes** |
| **Apple iCloud / Nextcloud (CalDAV)** | CalDAV URL + app-specific password | Yes | Yes (with toggle) | App password stored in `0600` vault + write toggle |
| **Outlook (`.ics`)** | Published `.ics` link | Yes | **No (Read-Only)** | Paste published `.ics` link |

> **Important:** An `.ics` secret address **never** grants write access. Do not promise that pasting an `.ics` link will let N.A.D.I.A. add or edit events on Google or Outlook Calendar.

## Google Calendar Setup Steps

### Read-Only (Fastest, ~15 seconds)
1. Open `https://calendar.google.com/calendar/u/0/r/settings`
2. Select your calendar under **Settings for my calendars**.
3. Scroll to **Integrate calendar** and copy **Secret address in iCal format** (ends in `/basic.ics`).
4. Paste it into chat or **Settings → Integrations → Calendar**.

### Read + Write (Google OAuth)
1. Enable the Google Calendar API at `https://console.cloud.google.com/apis/library/calendar-json.googleapis.com`
2. Create a Desktop OAuth Client ID at `https://console.cloud.google.com/apis/credentials`
3. Open **Settings → Integrations → Google Calendar** and complete the in-browser OAuth wizard.
4. Enable **Allow Connected Calendar Writes** (or run with `--allow-side-effects`).

## Apple iCloud & Nextcloud CalDAV
1. For iCloud, create an app-specific password at `https://appleid.apple.com/account/manage`.
2. Use server URL `https://caldav.icloud.com` (or your Nextcloud CalDAV endpoint).
3. Save credentials in **Settings → Integrations → Calendar** (stored locally with `0600` permissions).
4. Enable **Allow Connected Calendar Writes** only if you want N.A.D.I.A. to create/edit events.

## Outlook (`.ics`, Read-Only)
1. Open `https://outlook.live.com/calendar/0/options/calendar/SharedCalendars`
2. Under **Publish a calendar**, copy the `.ics` link.
3. Paste it into chat or **Settings → Integrations → Calendar**.

## Home Assistant & Self-Hosted Services
- Scan your LAN with `nadia connectors discover-lan` or open **Settings → Integrations → Connected Services**.
- All connectors default to **read-only**. Enable writes explicitly; locks, alarms, covers, and deletes always require confirmation.

## Docker Services on Linux / Windows
- N.A.D.I.A. inspects running containers via the read-only `docker_list_containers` tool (requires the user running `nadia serve` to have access to `docker ps`).
- Compose stacks drafted via `nadia docker draft <service>` default to loopback (`127.0.0.1`), pinned image tags, and memory limits.

## LAN Access & Auth Troubleshooting
- Binding `--host 0.0.0.0` enables Bearer token auth stored in `~/.nadia/gateway_auth.json`.
- For an SSH tunnel (no firewall changes), bind `--host 127.0.0.1` and forward the port with `ssh -L 18080:127.0.0.1:18080 user@host`.
- On a trusted home LAN only, you can pass `--allow-unauthenticated-lan` so `/ui` calls work without Bearer tokens.
- On Fedora/RHEL with `firewalld`, open the port with `sudo firewall-cmd --add-port=18080/tcp --permanent && sudo firewall-cmd --reload`.
