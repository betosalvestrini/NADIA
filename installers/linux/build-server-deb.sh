#!/usr/bin/env bash
# Reproducible Debian/Ubuntu .deb packager for N.A.D.I.A. Server (--serve-only host)
set -euo pipefail

VERSION="${1:-2.0.0}"
ARCH="${2:-all}"
PKG_DIR="dist/nadia-server_${VERSION}_${ARCH}"
OUT_DIR="dist/installers"

rm -rf "${PKG_DIR}"
mkdir -p "${PKG_DIR}/DEBIAN" "${PKG_DIR}/usr/local/bin" "${PKG_DIR}/usr/share/nadia-server" "${OUT_DIR}"

cat > "${PKG_DIR}/DEBIAN/control" <<EOF
Package: nadia-server
Version: ${VERSION}
Section: net
Priority: optional
Architecture: ${ARCH}
Maintainer: N.A.D.I.A. Contributors
Depends: python3 (>= 3.10), python3-venv
Description: N.A.D.I.A. headless --serve-only local AI server
 Serves OpenAI-compatible local LLM APIs to NadiaClient desktop/mobile apps.
EOF

cp installers/linux/install-appliance.sh "${PKG_DIR}/usr/share/nadia-server/install-appliance.sh"
chmod 0755 "${PKG_DIR}/usr/share/nadia-server/install-appliance.sh"

cat > "${PKG_DIR}/usr/local/bin/nadia-server-start" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
VENV="${HOME}/.local/share/nadia/.venv"
MODEL="${1:-gemma-4-e2b}"
if [[ ! -x "${VENV}/bin/nadia" ]]; then
  exec bash /usr/share/nadia-server/install-appliance.sh --model "${MODEL}"
fi
exec "${VENV}/bin/nadia" serve "${MODEL}" --serve-only --host 0.0.0.0 --port 8080
EOF
chmod 0755 "${PKG_DIR}/usr/local/bin/nadia-server-start"

if command -v dpkg-deb >/dev/null 2>&1; then
  dpkg-deb --build "${PKG_DIR}" "${OUT_DIR}/nadia-server_${VERSION}_${ARCH}.deb"
  echo "Built ${OUT_DIR}/nadia-server_${VERSION}_${ARCH}.deb"
else
  echo "dpkg-deb not installed; staged at ${PKG_DIR}."
fi
