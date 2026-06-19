#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/opt/clouddesk"
SERVICE_FILE="/etc/systemd/system/clouddesk.service"
PORT="${CLOUDDESK_PORT:-8080}"
APP_USER="clouddesk"
NOLOGIN_SHELL="/usr/sbin/nologin"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

if [ "$(id -u)" -ne 0 ]; then
  echo "Run with sudo: sudo bash scripts/deploy-aws-ec2.sh"
  exit 1
fi

echo "Installing CloudDesk dependencies"
if command -v apt >/dev/null 2>&1; then
  apt update
  apt install -y python3 python3-pip nginx git sqlite3 rsync
elif command -v dnf >/dev/null 2>&1; then
  dnf install -y python3 python3-pip nginx git sqlite rsync
else
  echo "Unsupported Linux package manager"
  exit 1
fi

mkdir -p "$APP_DIR"
if [ ! -x "$NOLOGIN_SHELL" ]; then
  NOLOGIN_SHELL="/sbin/nologin"
fi
if ! id "$APP_USER" >/dev/null 2>&1; then
  useradd --system --home-dir "$APP_DIR" --shell "$NOLOGIN_SHELL" "$APP_USER"
fi
rsync -a \
  --exclude ".git" \
  --exclude "data/" \
  --exclude "logs/" \
  --exclude "backups/" \
  --exclude "screenshots/" \
  --exclude "__pycache__/" \
  --exclude "*.pyc" \
  "$REPO_DIR/" "$APP_DIR/"
mkdir -p "$APP_DIR/data" "$APP_DIR/logs" "$APP_DIR/backups"
chown -R "$APP_USER:$APP_USER" "$APP_DIR/data" "$APP_DIR/logs" "$APP_DIR/backups"
chown -R root:root "$APP_DIR/app" "$APP_DIR/database" "$APP_DIR/scripts" "$APP_DIR/README.md" "$APP_DIR/setup-guide.md" 2>/dev/null || true
mkdir -p /etc/nginx/conf.d
python3 -m pip install --break-system-packages -r "$APP_DIR/requirements.txt" 2>/dev/null || python3 -m pip install -r "$APP_DIR/requirements.txt"

cat > "$SERVICE_FILE" <<SERVICE
[Unit]
Description=CloudDesk ITSM Cloud
After=network.target

[Service]
Type=simple
User=$APP_USER
Group=$APP_USER
WorkingDirectory=$APP_DIR
Environment=CLOUDDESK_HOST=127.0.0.1
Environment=CLOUDDESK_PORT=$PORT
Environment=CLOUDDESK_DB=$APP_DIR/data/clouddesk.sqlite3
ExecStart=/usr/bin/python3 $APP_DIR/app/app.py
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
SERVICE

cat > /etc/nginx/conf.d/clouddesk.conf <<NGINX
server {
    listen 80;
    server_name _;

    location / {
        proxy_pass http://127.0.0.1:$PORT;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
    }
}
NGINX

rm -f /etc/nginx/sites-enabled/default 2>/dev/null || true
systemctl daemon-reload
systemctl enable clouddesk
systemctl restart clouddesk
nginx -t
systemctl enable nginx
systemctl restart nginx

echo "CloudDesk deployed. Open http://YOUR_EC2_PUBLIC_IP"
systemctl --no-pager status clouddesk
