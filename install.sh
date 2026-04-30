#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
echo "=== Family NAS Installer ==="

# System deps
echo "[1/5] Checking system dependencies..."
sudo apt-get update -qq
sudo apt-get install -y -qq python3 python3-venv python3-pip nodejs npm nginx >/dev/null 2>&1 || true

# Backend
echo "[2/5] Setting up backend..."
cd "$ROOT/backend"
python3 -m venv venv
source venv/bin/activate
pip install -q -r requirements.txt

if [ ! -f .env ]; then
    SECRET=$(openssl rand -hex 32)
    cat > .env <<EOF
NAS_JWT_SECRET=$SECRET
NAS_ADMIN_USERNAME=admin
NAS_ADMIN_PASSWORD=admin
NAS_STORAGE_DIR=$ROOT/storage
EOF
    echo "  -> .env created (admin/admin). Change password after first login!"
fi

if ! grep -q '^NAS_STORAGE_DIR=' .env; then
    echo "NAS_STORAGE_DIR=$ROOT/storage" >> .env
fi

# Frontend
echo "[3/5] Building frontend..."
cd "$ROOT/frontend"
npm install --silent
npm run build

# Storage dirs
echo "[4/5] Creating storage directories..."
mkdir -p "$ROOT/storage/shared"
mkdir -p "$ROOT/storage/users"
mkdir -p "$ROOT/data"
mkdir -p "$ROOT/thumbnails"

# Systemd service
echo "[5/5] Creating systemd service..."
SERVICE_FILE=/etc/systemd/system/family-nas.service
if [ ! -f "$SERVICE_FILE" ]; then
    sudo tee "$SERVICE_FILE" > /dev/null <<EOF
[Unit]
Description=Family NAS
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$ROOT/backend
ExecStart=$ROOT/backend/venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000 --workers 2
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
EOF
    sudo systemctl daemon-reload
    sudo systemctl enable family-nas
    echo "  -> Service created. Run: sudo systemctl start family-nas"
fi

echo ""
echo "=== Installation complete ==="
echo "  Start dev:  cd backend && source venv/bin/activate && uvicorn main:app --reload --port 8000"
echo "  Start prod: sudo systemctl start family-nas"
echo "  Access:     http://localhost:8000"
echo "  Login:      admin / admin (change on first login!)"
