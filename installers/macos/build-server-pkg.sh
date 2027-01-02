#!/usr/bin/env bash
# Reproducible macOS .pkg packager for N.A.D.I.A. Server (--serve-only host)
# Must be executed on macOS (requires pkgbuild).
set -euo pipefail

VERSION="${1:-2.0.0}"
STAGE="dist/macos-server-root"
OUT_DIR="dist/installers"

rm -rf "${STAGE}"
mkdir -p "${STAGE}/usr/local/share/nadia-server" "${STAGE}/usr/local/bin" "${OUT_DIR}"
cp installers/macos/install-server-macos.sh "${STAGE}/usr/local/share/nadia-server/"
chmod 0755 "${STAGE}/usr/local/share/nadia-server/install-server-macos.sh"

cat > "${STAGE}/usr/local/bin/nadia-server-install" <<'EOF'
#!/usr/bin/env bash
exec /bin/bash /usr/local/share/nadia-server/install-server-macos.sh "$@"
EOF
chmod 0755 "${STAGE}/usr/local/bin/nadia-server-install"

if command -v pkgbuild >/dev/null 2>&1; then
  pkgbuild \
    --root "${STAGE}" \
    --identifier ai.nadia.server \
    --version "${VERSION}" \
    --install-location / \
    "${OUT_DIR}/NadiaServer-${VERSION}-macos.pkg"
  echo "Built ${OUT_DIR}/NadiaServer-${VERSION}-macos.pkg"
else
  echo "pkgbuild not available (requires macOS); staged Server payload at ${STAGE}."
fi
