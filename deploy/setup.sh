#!/usr/bin/env bash
# One-command server setup for Ubuntu (EC2 / Lightsail).
#
# Clone the repo onto the server first (full walkthrough:
# docs/DEPLOY-LIGHTSAIL.md), then:
#
#   cd concrete-job-tracker-demo
#   sudo bash deploy/setup.sh                # real instance
#   sudo bash deploy/setup.sh --demo        # public demo (seeds fictional data)
#
# What it does: installs Python + nginx, creates a venv, writes .env with
# generated secrets (asks you for the login), installs a systemd service and
# nginx site, starts everything. Idempotent: safe to re-run after `git pull`.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo bash deploy/setup.sh" >&2
  exit 1
fi

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# The user who owns the checkout (the one who ran sudo), not root.
APP_USER="${SUDO_USER:-ubuntu}"
SERVICE=concrete-tracker
DEMO=0
[[ "${1:-}" == "--demo" ]] && DEMO=1

echo "==> App dir: $APP_DIR (user: $APP_USER)"

echo "==> Installing system packages"
apt-get update -qq
apt-get install -y -qq python3-venv python3-pip nginx >/dev/null

echo "==> Python virtualenv + dependencies"
sudo -u "$APP_USER" python3 -m venv "$APP_DIR/.venv"
sudo -u "$APP_USER" "$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"

if [[ ! -f "$APP_DIR/.env" ]]; then
  echo "==> Creating .env"
  read -rp "Choose the app login username: " LOGIN_USER
  read -rsp "Choose the app login password: " LOGIN_PW; echo
  cat > "$APP_DIR/.env" <<EOF
APP_USERNAME=$LOGIN_USER
APP_PASSWORD=$LOGIN_PW
APP_SECRET_KEY=$(openssl rand -hex 32)
WEBHOOK_SECRET=$(openssl rand -hex 24)
DATA_DB=$APP_DIR/data.db
SCHEDULE_DB=$APP_DIR/schedule.db
BACKUP_DIR=$APP_DIR/backups
GEOCODER_USER_AGENT=concrete-tracker/1.0 (deployed instance)
EOF
  chown "$APP_USER":"$APP_USER" "$APP_DIR/.env"
  chmod 600 "$APP_DIR/.env"
else
  echo "==> .env exists — keeping it"
fi

if [[ $DEMO -eq 1 ]]; then
  echo "==> Seeding demo data"
  sudo -u "$APP_USER" bash -c "cd '$APP_DIR' && .venv/bin/python seed_demo.py --force"
fi

echo "==> systemd service ($SERVICE)"
cat > "/etc/systemd/system/$SERVICE.service" <<EOF
[Unit]
Description=Concrete Tracker (Flask/gunicorn)
After=network.target

[Service]
User=$APP_USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$APP_DIR/.venv/bin/gunicorn -w 2 -b 127.0.0.1:8000 wsgi:app
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now "$SERVICE"
systemctl restart "$SERVICE"

echo "==> daily backup timer ($SERVICE-backup)"
cat > "/etc/systemd/system/$SERVICE-backup.service" <<EOF
[Unit]
Description=Concrete Tracker — snapshot the SQLite databases

[Service]
Type=oneshot
User=$APP_USER
WorkingDirectory=$APP_DIR
EnvironmentFile=$APP_DIR/.env
ExecStart=$APP_DIR/.venv/bin/python -m backup
EOF
cat > "/etc/systemd/system/$SERVICE-backup.timer" <<EOF
[Unit]
Description=Run Concrete Tracker backup daily

[Timer]
OnCalendar=*-*-* 02:30:00
Persistent=true

[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl enable --now "$SERVICE-backup.timer"

# nginx site — write it ONLY if it doesn't exist yet. certbot rewrites this
# file to add the HTTPS/SSL block, so clobbering it on a re-run would silently
# tear down HTTPS. Once it exists, leave it to nginx/certbot.
if [[ ! -f "/etc/nginx/sites-available/$SERVICE" ]]; then
  echo "==> nginx site"
  cat > "/etc/nginx/sites-available/$SERVICE" <<'EOF'
server {
    listen 80 default_server;
    server_name _;
    location / {
        proxy_pass         http://127.0.0.1:8000;
        proxy_set_header   Host $host;
        proxy_set_header   X-Real-IP $remote_addr;
        proxy_set_header   X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
        client_max_body_size 5m;
    }
}
EOF
  ln -sf "/etc/nginx/sites-available/$SERVICE" /etc/nginx/sites-enabled/
  rm -f /etc/nginx/sites-enabled/default
  nginx -t && systemctl reload nginx
else
  echo "==> nginx site exists — keeping it (preserves any HTTPS/certbot config)"
  nginx -t && systemctl reload nginx
fi

IP=$(curl -s --max-time 3 http://checkip.amazonaws.com || hostname -I | awk '{print $1}')
echo
echo "============================================================"
echo " Done. Open:  http://$IP/"
systemctl is-active --quiet "$SERVICE" && echo " Service:     active" || echo " Service:     CHECK: systemctl status $SERVICE"
echo " Logs:        journalctl -u $SERVICE -f"
echo " Backups:     $APP_DIR/backups/  (daily 02:30 + on startup)"
echo "              force one now: sudo -u $APP_USER $APP_DIR/.venv/bin/python -m backup"
echo " HTTPS next:  point a domain at this IP, then:"
echo "              sudo apt install -y certbot python3-certbot-nginx"
echo "              sudo certbot --nginx -d your-domain.com"
echo "============================================================"
