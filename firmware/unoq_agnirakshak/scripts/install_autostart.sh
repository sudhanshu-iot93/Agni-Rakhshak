#!/usr/bin/env bash
# Installs a systemd service on Arduino UNO Q Debian Linux so Project AgniRakshak
# starts automatically on battery power-up with zero manual laptop intervention.
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="$(command -v python3)"
SERVICE_FILE="/etc/systemd/system/agnirakshak.service"

echo "Installing AgniRakshak auto-boot service from: ${APP_DIR}"

sudo tee "${SERVICE_FILE}" > /dev/null <<EOF
[Unit]
Description=Project AgniRakshak Autonomous Fire Detection Service
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=${USER}
WorkingDirectory=${APP_DIR}/python
ExecStart=${PYTHON_BIN} ${APP_DIR}/python/main.py --port 8085
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable agnirakshak.service
sudo systemctl restart agnirakshak.service
sudo systemctl status agnirakshak.service --no-pager
