#!/usr/bin/env bash
# Reproducible Linux .AppImage packager for N.A.D.I.A. Server (--serve-only host)
set -euo pipefail

VERSION="${1:-2.0.0}"
OUT_DIR="dist/installers"
APPDIR="dist/NADIA-Server.AppDir"

rm -rf "${APPDIR}"
mkdir -p "${APPDIR}/usr/bin" "${APPDIR}/usr/share/nadia-server" "${OUT_DIR}"
cp installers/linux/install-appliance.sh "${APPDIR}/usr/share/nadia-server/install-appliance.sh"
chmod 0755 "${APPDIR}/usr/share/nadia-server/install-appliance.sh"

cat > "${APPDIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "$0")")"
exec "${HERE}/usr/bin/nadia-server-start" "$@"
EOF
chmod 0755 "${APPDIR}/AppRun"

cat > "${APPDIR}/usr/bin/nadia-server-start" <<'EOF'
#!/usr/bin/env bash
VENV="${HOME}/.local/share/nadia/.venv"
MODEL="${1:-gemma-4-e2b}"
if [[ ! -x "${VENV}/bin/nadia" ]]; then
  exec bash "$(dirname "$(readlink -f "$0")")/../share/nadia-server/install-appliance.sh" --model "${MODEL}"
fi
exec "${VENV}/bin/nadia" serve "${MODEL}" --serve-only --host 0.0.0.0 --port 8080
EOF
chmod 0755 "${APPDIR}/usr/bin/nadia-server-start"

cat > "${APPDIR}/nadia-server.desktop" <<EOF
[Desktop Entry]
Name=N.A.D.I.A. Server
Comment=Headless --serve-only local AI server
Exec=AppRun
Icon=nadia-server
Terminal=true
Type=Application
Categories=Network;
EOF

if [[ -f "assets/ui_agents.png" ]]; then
  cp "assets/ui_agents.png" "${APPDIR}/nadia-server.png"
fi

if command -v appimagetool >/dev/null 2>&1; then
  appimagetool "${APPDIR}" "${OUT_DIR}/NADIA-Server-${VERSION}-$(uname -m).AppImage"
fi
