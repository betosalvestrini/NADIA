#!/usr/bin/env bash
# Reproducible Debian/Ubuntu .deb packager for N.A.D.I.A. (Phase 20B)
set -euo pipefail

VERSION="${1:-2.0.0}"
ARCH="${2:-amd64}"
PKG_DIR="dist/nadia_${VERSION}_${ARCH}"
OUT_DIR="dist/installers"

mkdir -p "${PKG_DIR}/DEBIAN" "${PKG_DIR}/usr/local/bin" "${PKG_DIR}/usr/share/applications" "${OUT_DIR}"

cat > "${PKG_DIR}/DEBIAN/control" <<EOF
Package: nadia-ai
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Maintainer: N.A.D.I.A. Contributors
Depends: python3 (>= 3.10), python3-venv
Description: N.A.D.I.A. hardware-aware local AI orchestrator (4-16 GB RAM)
 Privacy-first local LLM gateway, companion UI, and old-hardware rescue appliance.
EOF

cat > "${PKG_DIR}/usr/local/bin/nadia-desktop" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
VENV="${HOME}/.local/share/nadia/.venv"
if [[ ! -x "${VENV}/bin/nadia" ]]; then
  echo "Run: bash /usr/share/nadia/install-appliance.sh"
  exit 1
fi
exec "${VENV}/bin/nadia" ui open --url "http://127.0.0.1:8080"
EOF
chmod +x "${PKG_DIR}/usr/local/bin/nadia-desktop"

mkdir -p "${PKG_DIR}/usr/share/nadia"
cp installers/linux/install-appliance.sh "${PKG_DIR}/usr/share/nadia/install-appliance.sh"
chmod +x "${PKG_DIR}/usr/share/nadia/install-appliance.sh"

cat > "${PKG_DIR}/usr/share/applications/nadia.desktop" <<EOF
[Desktop Entry]
Name=N.A.D.I.A.
Comment=Local AI Assistant for 4-16 GB RAM systems
Exec=/usr/local/bin/nadia-desktop
Type=Application
Categories=Utility;
EOF

if command -v dpkg-deb >/dev/null 2>&1; then
  dpkg-deb --build "${PKG_DIR}" "${OUT_DIR}/nadia_${VERSION}_${ARCH}.deb"
  echo "Built ${OUT_DIR}/nadia_${VERSION}_${ARCH}.deb"
else
  echo "dpkg-deb not installed; Debian package tree staged cleanly at ${PKG_DIR}."
fi
