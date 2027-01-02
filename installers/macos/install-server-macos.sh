#!/usr/bin/env bash
# macOS (Apple Silicon Metal / Intel) N.A.D.I.A. Server (--serve-only) installer
set -euo pipefail

MODEL="${1:-gemma-4-e2b}"
INSTALL_DIR="${HOME}/.local/share/nadia-server"
VENV="${INSTALL_DIR}/.venv"

echo "Setting up N.A.D.I.A. Server on macOS ($(uname -m))..."
mkdir -p "${INSTALL_DIR}"
python3 -m venv "${VENV}"
"${VENV}/bin/pip" install --upgrade pip
"${VENV}/bin/pip" install nadia-ai

PLIST="${HOME}/Library/LaunchAgents/ai.nadia.server.plist"
mkdir -p "$(dirname "${PLIST}")"
cat > "${PLIST}" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>ai.nadia.server</string>
  <key>ProgramArguments</key>
  <array>
    <string>${VENV}/bin/nadia</string>
    <string>serve</string>
    <string>${MODEL}</string>
    <string>--serve-only</string>
    <string>--host</string><string>0.0.0.0</string>
    <string>--port</string><string>8080</string>
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
</dict>
</plist>
EOF
echo "LaunchAgent written to ${PLIST}. Start with: launchctl load ${PLIST}"
echo "Pair clients with: ${VENV}/bin/nadia pair"
