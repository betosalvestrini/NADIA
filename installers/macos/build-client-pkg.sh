#!/usr/bin/env bash
# Reproducible macOS .pkg packager for N.A.D.I.A. Thin Client (zero LLM weights)
# Must be executed on macOS (requires pkgbuild).
set -euo pipefail

VERSION="${1:-2.0.0}"
STAGE="dist/macos-client-root"
APP="${STAGE}/Applications/N.A.D.I.A. Client.app"
OUT_DIR="dist/installers"

rm -rf "${STAGE}"
mkdir -p "${APP}/Contents/MacOS" "${APP}/Contents/Resources/web" "${OUT_DIR}"
cp -a apps/desktop/dist/. "${APP}/Contents/Resources/web/"

cat > "${APP}/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>N.A.D.I.A. Client</string>
  <key>CFBundleIdentifier</key><string>ai.nadia.client</string>
  <key>CFBundleVersion</key><string>${VERSION}</string>
  <key>CFBundleExecutable</key><string>nadia-client</string>
  <key>CFBundlePackageType</key><string>APPL</string>
</dict>
</plist>
EOF

cat > "${APP}/Contents/MacOS/nadia-client" <<'EOF'
#!/usr/bin/env bash
DIR="$(cd "$(dirname "$0")/../Resources/web" && pwd)"
exec open "file://${DIR}/index.html"
EOF
chmod 0755 "${APP}/Contents/MacOS/nadia-client"

if command -v pkgbuild >/dev/null 2>&1; then
  pkgbuild \
    --root "${STAGE}" \
    --identifier ai.nadia.client \
    --version "${VERSION}" \
    --install-location / \
    "${OUT_DIR}/NadiaClient-${VERSION}-macos.pkg"
  echo "Built ${OUT_DIR}/NadiaClient-${VERSION}-macos.pkg"
else
  echo "pkgbuild not available (requires macOS); staged Client .app payload at ${APP}."
fi
