#!/usr/bin/env bash
# Reproducible Linux .AppImage packager for N.A.D.I.A. Thin Client (zero LLM weights)
set -euo pipefail

VERSION="${1:-2.0.0}"
OUT_DIR="dist/installers"
APPDIR="dist/NADIA-Client.AppDir"

rm -rf "${APPDIR}"
mkdir -p "${APPDIR}/usr/bin" "${APPDIR}/usr/share/nadia-client/web" "${OUT_DIR}"
cp -a apps/desktop/dist/. "${APPDIR}/usr/share/nadia-client/web/"

cat > "${APPDIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "$0")")"
exec "${HERE}/usr/bin/nadia-client" "$@"
EOF
chmod 0755 "${APPDIR}/AppRun"

cat > "${APPDIR}/usr/bin/nadia-client" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "$0")")"
URL="file://${HERE}/../share/nadia-client/web/index.html"
if [[ -n "${1:-}" ]]; then
  URL="${URL}?server=${1}"
fi
exec xdg-open "${URL}"
EOF
chmod 0755 "${APPDIR}/usr/bin/nadia-client"

cat > "${APPDIR}/nadia-client.desktop" <<EOF
[Desktop Entry]
Name=N.A.D.I.A. Client
Comment=Lightweight thin client for N.A.D.I.A. Server
Exec=AppRun
Icon=nadia-client
Type=Application
Categories=Utility;
EOF

if [[ -f "assets/ui_agents.png" ]]; then
  cp "assets/ui_agents.png" "${APPDIR}/nadia-client.png"
fi

if command -v appimagetool >/dev/null 2>&1; then
  appimagetool "${APPDIR}" "${OUT_DIR}/NADIA-Client-${VERSION}-$(uname -m).AppImage"
fi
