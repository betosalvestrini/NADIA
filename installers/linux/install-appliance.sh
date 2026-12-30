#!/usr/bin/env bash
# Phase 20B One-Line Linux Old-Hardware Rescue Appliance Installer
# Usage: bash installers/linux/install-appliance.sh [--model llama-3.2-1b-q4] [--port 8080] [--apply-sysctl] [--dry-run]
set -euo pipefail

MODEL="llama-3.2-1b-q4"
PORT="8080"
APPLY_SYSCTL=0
DRY_RUN=0
INSTALL_DIR="${HOME}/.local/share/nadia"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --model) MODEL="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --apply-sysctl) APPLY_SYSCTL=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    *) echo "Unknown flag: $1"; exit 2 ;;
  esac
done

echo "=== N.A.D.I.A. Linux Rescue Appliance Installer ==="
echo "InstallDir   : ${INSTALL_DIR}"
echo "Model        : ${MODEL}"
echo "Port         : ${PORT}"
echo "ApplySysctl  : ${APPLY_SYSCTL}"

if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[DryRun] Would create ${INSTALL_DIR}/.venv and install nadia-ai + prebuilt ik_llama"
  echo "[DryRun] Would write systemd user unit launching: nadia serve ${MODEL} --serve-only --host 0.0.0.0 --port ${PORT}"
  if [[ "${APPLY_SYSCTL}" -eq 1 ]]; then
    echo "[DryRun] Would apply vm.swappiness=10 for tight-RAM responsiveness"
  fi
  echo "[DryRun] Would display terminal QR pairing code via: nadia pair"
  exit 0
fi

command -v python3 >/dev/null 2>&1 || { echo "Install python3 and python3-venv first."; exit 1; }
mkdir -p "${INSTALL_DIR}"
python3 -m venv "${INSTALL_DIR}/.venv"
"${INSTALL_DIR}/.venv/bin/pip" install --upgrade pip nadia-ai
"${INSTALL_DIR}/.venv/bin/nadia" backend install ik_llama --prebuilt || true

if [[ "${APPLY_SYSCTL}" -eq 1 ]]; then
  echo "Applying vm.swappiness=10 (requires sudo)..."
  echo "vm.swappiness=10" | sudo tee /etc/sysctl.d/99-nadia.conf >/dev/null
  sudo sysctl -p /etc/sysctl.d/99-nadia.conf || true
fi

UNIT_DIR="${HOME}/.config/systemd/user"
mkdir -p "${UNIT_DIR}"
cat > "${UNIT_DIR}/nadia-appliance.service" <<EOF
[Unit]
Description=N.A.D.I.A. Serve-Only Local AI Appliance
After=network-online.target

[Service]
ExecStart=${INSTALL_DIR}/.venv/bin/nadia serve ${MODEL} --serve-only --host 0.0.0.0 --port ${PORT} --node-name "$(hostname)"
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
EOF

if command -v systemctl >/dev/null 2>&1; then
  systemctl --user daemon-reload || true
  systemctl --user enable --now nadia-appliance.service || true
fi

echo "Pairing QR code:"
"${INSTALL_DIR}/.venv/bin/nadia" pair || true
