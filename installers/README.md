# N.A.D.I.A. Installers — All-in-One, Separate Server & Thin Client (`installers/`)

Non-technical installers and packaging scripts designed for **4–16 GB** laptops, desktops, and headless `--serve-only` home servers.

## Package Matrix (`v2.0.0`)

| Platform | All-in-One Companion | Headless Server (`--serve-only`) | Thin Client (Zero LLM RAM) |
| :--- | :--- | :--- | :--- |
| **Windows** | `NadiaSetup-2.0.0.exe` | `NadiaServer-2.0.0-windows.exe` | `NadiaClient-2.0.0-windows.exe` |
| **Linux (DEB)** | `nadia_2.0.0_amd64.deb` | `nadia-server_2.0.0_all.deb` | `nadia-client_2.0.0_all.deb` |
| **Linux (RPM)** | `nadia-ai-2.0.0-1.noarch.rpm` | `nadia-server-2.0.0-1.noarch.rpm` | `nadia-client-2.0.0-1.noarch.rpm` |
| **Linux (AppImage)** | `NADIA-2.0.0-aarch64.AppImage` | `NADIA-Server-2.0.0-aarch64.AppImage` | `NADIA-Client-2.0.0-aarch64.AppImage` |
| **Android** | — | — | `nadia-companion-2.0.0-android.apk` |
| **macOS** *(build on macOS)* | — | `installers/macos/build-server-pkg.sh` | `installers/macos/build-client-pkg.sh` |

## Everyday Users
- **Windows (PowerShell 5.1+):**
  ```powershell
  powershell -ExecutionPolicy Bypass -File installers\windows\install-windows.ps1
  powershell -ExecutionPolicy Bypass -File installers\windows\install-windows.ps1 -RescueServeOnly -Model llama-3.2-1b-q4
  ```
- **Linux (Ubuntu/Debian/Fedora):**
  ```bash
  bash installers/linux/install-appliance.sh --model llama-3.2-1b-q4 --apply-sysctl
  ```
- **macOS (Apple Silicon Metal / Intel):**
  ```bash
  bash installers/macos/install-server-macos.sh gemma-4-e2b
  ```
- **Preview safely anytime:** pass `-DryRun` (Windows) or `--dry-run` (Linux), or run `nadia installer rescue-plan`.

## Maintainers — Rebuilding Native Artifacts
```powershell
# Windows (Inno Setup 6)
ISCC.exe installers\windows\nadia_setup.iss
ISCC.exe installers\windows\nadia_server_setup.iss
ISCC.exe installers\windows\nadia_client_setup.iss
```
```bash
# Linux (run on ext4 filesystem)
bash installers/linux/build-deb.sh 2.0.0 all
bash installers/linux/build-rpm.sh 2.0.0 1
bash installers/linux/build-appimage.sh 2.0.0
bash installers/linux/build-server-deb.sh 2.0.0 all
bash installers/linux/build-server-rpm.sh 2.0.0 1
bash installers/linux/build-server-appimage.sh 2.0.0
bash installers/linux/build-client-deb.sh 2.0.0 all
bash installers/linux/build-client-rpm.sh 2.0.0 1
bash installers/linux/build-client-appimage.sh 2.0.0

# macOS (requires macOS + pkgbuild)
bash installers/macos/build-server-pkg.sh 2.0.0
bash installers/macos/build-client-pkg.sh 2.0.0
```
