#!/usr/bin/env bash
# Reproducible Linux .AppImage packager for N.A.D.I.A. (Phase 20B)
set -euo pipefail

VERSION="${1:-2.0.0}"
OUT_DIR="dist/installers"
APPDIR="dist/NADIA.AppDir"

mkdir -p "${APPDIR}/usr/bin" "${APPDIR}/usr/share/applications" "${OUT_DIR}"

cat > "${APPDIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "$0")")"
exec "${HERE}/usr/bin/nadia-launcher" "$@"
EOF
chmod +x "${APPDIR}/AppRun"

cat > "${APPDIR}/usr/bin/nadia-launcher" <<'EOF'
#!/usr/bin/env bash
VENV="${HOME}/.local/share/nadia/.venv"
if [[ ! -x "${VENV}/bin/nadia" ]]; then
  exec bash "${HOME}/.local/share/nadia/install-appliance.sh" "$@"
fi
exec "${VENV}/bin/nadia" ui open --url "http://127.0.0.1:8080"
EOF
chmod +x "${APPDIR}/usr/bin/nadia-launcher"

cat > "${APPDIR}/nadia.desktop" <<EOF
[Desktop Entry]
Name=N.A.D.I.A.
Comment=Hardware-aware local AI assistant for 4-16 GB systems
Exec=AppRun
Icon=nadia
Type=Application
Categories=Utility;Office;
EOF

if [[ -f "assets/ui_agents.png" && ! -f "${APPDIR}/nadia.png" ]]; then
  cp "assets/ui_agents.png" "${APPDIR}/nadia.png"
fi

if command -v appimagetool >/dev/null 2>&1; then
  appimagetool "${APPDIR}" "${OUT_DIR}/NADIA-${VERSION}-$(uname -m).AppImage"
  echo "Built ${OUT_DIR}/NADIA-${VERSION}-$(uname -m).AppImage"
else
  echo "appimagetool not installed; AppDir staged cleanly at ${APPDIR}."
fi
