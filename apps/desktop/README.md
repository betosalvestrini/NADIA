# N.A.D.I.A. Desktop App (`apps/desktop/` — Tauri v2)

Lightweight native desktop companion powered by **Tauri v2** (uses the OS WebView2 on Windows / WebKitGTK on Linux, `~35–60 MB` RAM — zero bundled Chromium).

## Features
- **Main Workspace Window (`1180×780`)** synced directly from `src/nadia/ui/static/`.
- **Global `Ctrl+Space` Floating Mochi (`quick-mochi`, `420×520`)** always-on-top frameless helper window.
- **System Tray Menu**: Open N.A.D.I.A., Quick Ask, Local / Remote Serve-Only Host switcher, Hibernate (`Free RAM`), Quit.
- **Shared `ui_client_bridge.js`**: Seamless pairing to local or remote `--serve-only` hosts via `nadia://pair?...` URI and `X-NADIA-Client-Caps` headers.

## Sync & Build (requires Node.js 18+ & Rust toolchain)
```powershell
nadia apps sync
nadia apps validate
cd apps/desktop
npm install
npm run build
```
