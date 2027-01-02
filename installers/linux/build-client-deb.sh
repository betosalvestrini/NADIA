#!/usr/bin/env bash
# Reproducible Debian/Ubuntu .deb packager for N.A.D.I.A. Thin Client (zero LLM weights)
set -euo pipefail

VERSION="${1:-2.0.0}"
ARCH="${2:-all}"
PKG_DIR="dist/nadia-client_${VERSION}_${ARCH}"
OUT_DIR="dist/installers"

rm -rf "${PKG_DIR}"
mkdir -p "${PKG_DIR}/DEBIAN" "${PKG_DIR}/usr/local/bin" "${PKG_DIR}/usr/share/nadia-client/web" "${PKG_DIR}/usr/share/applications" "${OUT_DIR}"

cp -a apps/desktop/dist/. "${PKG_DIR}/usr/share/nadia-client/web/"

cat > "${PKG_DIR}/DEBIAN/control" <<EOF
Package: nadia-client
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Maintainer: N.A.D.I.A. Contributors
Depends: xdg-utils
Description: N.A.D.I.A. lightweight thin client (zero local LLM RAM)
 Connects to a remote N.A.D.I.A. Server (--serve-only) over LAN or VPN.
EOF

cat > "${PKG_DIR}/usr/local/bin/nadia-client" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
URL="file:///usr/share/nadia-client/web/index.html"
if [[ -n "${1:-}" ]]; then
  URL="${URL}?server=${1}"
fi
exec xdg-open "${URL}"
EOF
chmod 0755 "${PKG_DIR}/usr/local/bin/nadia-client"

cat > "${PKG_DIR}/usr/share/applications/nadia-client.desktop" <<EOF
[Desktop Entry]
Name=N.A.D.I.A. Client
Comment=Lightweight thin client for N.A.D.I.A. Server
Exec=/usr/local/bin/nadia-client
Type=Application
Categories=Utility;
EOF

if command -v dpkg-deb >/dev/null 2>&1; then
  dpkg-deb --build "${PKG_DIR}" "${OUT_DIR}/nadia-client_${VERSION}_${ARCH}.deb"
  echo "Built ${OUT_DIR}/nadia-client_${VERSION}_${ARCH}.deb"
fi
