# N.A.D.I.A. One-Click Installers & Old-Hardware Rescue (`installers/` — Phase 20)

Non-technical installers and packaging scripts designed to turn older `4–16 GB` laptops into private local AI assistants or headless `--serve-only` appliances.

## Everyday Users
- **Windows (PowerShell 5.1+):**
  ```powershell
  # Everyday Companion (creates Desktop shortcut)
  powershell -ExecutionPolicy Bypass -File installers\windows\install-windows.ps1

  # Rescue an old laptop as a headless Serve-Only host + print pairing QR
  powershell -ExecutionPolicy Bypass -File installers\windows\install-windows.ps1 -RescueServeOnly -Model llama-3.2-1b-q4
  ```
- **Linux (Ubuntu/Debian/Fedora):**
  ```bash
  # Rescue an old laptop as a systemd --serve-only appliance + vm.swappiness=10 + pairing QR
  bash installers/linux/install-appliance.sh --model llama-3.2-1b-q4 --apply-sysctl
  ```
- **Preview safely anytime with zero changes:** pass `-DryRun` (Windows) or `--dry-run` (Linux), or run `nadia installer rescue-plan`.

## Maintainers — Building & Attaching Native Artifacts to GitHub Releases
- **Windows `NadiaSetup.exe`:** Requires Inno Setup 6 (`ISCC.exe installers\windows\nadia_setup.iss`).
- **Linux `.AppImage`:** Requires `appimagetool` (`bash installers/linux/build-appimage.sh 1.5.0`).
- **Linux `.deb`:** Requires `dpkg-deb` (`bash installers/linux/build-deb.sh 1.5.0 amd64`).
- **Upload to GitHub Release:**
  ```bash
  gh release upload v1.5.0 dist/installers/*
  ```
