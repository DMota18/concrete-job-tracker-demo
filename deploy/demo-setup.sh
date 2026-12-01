#!/usr/bin/env bash
# Set up (or update) a DEMO copy of the tracker on this same server, fully
# separate from the real one: its own checkout (~/nesc-demo), its own data
# files, its own login, its own service and its own web address. The real
# tracker's folder and data are never touched.
#
# Run it from the REAL checkout:
#   sudo bash deploy/demo-setup.sh demo.your-domain.com           # install / update
#   sudo bash deploy/demo-setup.sh demo.your-domain.com --reset   # wipe + reseed demo data
#
# The demo shows a "DEMO — fictional data" banner on every page.
set -euo pipefail

if [[ $EUID -ne 0 ]]; then
  echo "Run with sudo: sudo bash deploy/demo-setup.sh <demo-domain>" >&2
  exit 1
fi
DOMAIN="${1:-}"
if [[ -z "$DOMAIN" || "$DOMAIN" == --* ]]; then
  echo "Usage: sudo bash deploy/demo-setup.sh <demo-domain> [--reset]" >&2
  exit 1
fi
RESET=0
[[ "${2:-}" == "--reset" ]] && RESET=1

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"   # the real checkout
APP_USER="${SUDO_USER:-ubuntu}"
USER_HOME="$(getent passwd "$APP_USER" | cut -d: -f6)"
DEMO_DIR="$USER_HOME/nesc-demo"
SERVICE=concrete-demo
PORT=8001

if [[ "$DEMO_DIR" == "$SRC_DIR" ]]; then
  echo "Refusing: the demo folder would be the real app's folder." >&2
  exit 1
fi

echo "==> Demo checkout: $DEMO_DIR"
if [[ ! -d "$DEMO_DIR/.git" ]]; then
  REMOTE="$(sudo -u "$APP_USER" git -C "$SRC_DIR" remote get-url origin)"
  sudo -u "$APP_USER" git clone -q "$REMOTE" "$DEMO_DIR"
else
  sudo -u "$APP_USER" git -C "$DEMO_DIR" pull -q
fi

echo "==> Python virtualenv + dependencies"
sudo -u "$APP_USER" python3 -m venv "$DEMO_DIR/.venv"
sudo -u "$APP_USER" "$DEMO_DIR/.venv/bin/pip" install -q -r "$DEMO_DIR/requirements.txt"

if [[ ! -f "$DEMO_DIR/.env" ]]; then
  echo "==> Creating the demo's .env (pick a DIFFERENT login from the real tracker)"
  read -rp "Choose the DEMO login username: " LOGIN_USER
  read -rsp "Choose the DEMO login password: " LOGIN_PW; echo
  cat > "$DEMO_DIR/.env" <<EOF
DEMO_MODE=1
APP_USERNAME=$LOGIN_USER
APP_PASSWORD=$LOGIN_PW
APP_SECRET_KEY=$(openssl rand -hex 32)
WEBHOOK_SECRET=$(openssl rand -hex 24)
DATA_DB=$DEMO_DIR/data.db
SCHEDULE_DB=$DEMO_DIR/schedule.db
BACKUP_DIR=$DEMO_DIR/backups
BACKUP_ON_STARTUP=0
GEOCODER_USER_AGENT=concrete-tracker-demo/1.0 (demo instance)
EOF
  chown "$APP_USER":"$APP_USER" "$DEMO_DIR/.env"
  chmod 600 "$DEMO_DIR/.env"
else
  echo "==> Demo .env exists — keeping its login"
fi

# Seed only inside the demo folder: refuse if the demo's DATA_DB points anywhere else.
DEMO_DATA="$(grep -E '^DATA_DB=' "$DEMO_DIR/.env" | cut -d= -f2-)"
DEMO_SCHED="$(grep -E '^SCHEDULE_DB=' "$DEMO_DIR/.env" | cut -d= -f2-)"
for f in "$DEMO_DATA" "$DEMO_SCHED"; do
  case "$f" in
    "$DEMO_DIR"/*) ;;
    *) echo "Refusing to seed: '$f' is not inside $DEMO_DIR." >&2; exit 1 ;;
  esac
done
if [[ $RESET -eq 1 || ! -f "$DEMO_DATA" ]]; then
  echo "==> Seeding fictional demo data"
  sudo -u "$APP_USER" env DATA_DB="$DEMO_DATA" SCHEDULE_DB="$DEMO_SCHED" \
    bash -c "cd '$DEMO_DIR' && .venv/bin/python seed_demo.py --force"
fi

echo "==> systemd service ($SERVICE, port $PORT)"
cat > "/etc/systemd/system/$SERVICE.service" <<EOF
[Unit]
Description=Concrete Tracker DEMO (fictional data)
After=network.target

[Service]
User=$APP_USER
WorkingDirectory=$DEMO_DIR
EnvironmentFile=$DEMO_DIR/.env
ExecStart=$DEMO_DIR/.venv/bin/gunicorn -w 1 -b 127.0.0.1:$PORT wsgi:app
Restart=on-failure
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now "$SERVICE"
systemctl restart "$SERVICE"

# nginx site for the demo address — written once, then left alone so the
# HTTPS block certbot adds is never overwritten.
SITE="/etc/nginx/sites-available/$SERVICE"
if [[ ! -f "$SITE" ]]; then
  echo "==> nginx site for $DOMAIN"
  cat > "$SITE" <<EOF
server {
    listen 80;
    server_name $DOMAIN;
    location / {
        proxy_pass         http://127.0.0.1:$PORT;
        proxy_set_header   Host \$host;
        proxy_set_header   X-Real-IP \$remote_addr;
        proxy_set_header   X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto \$scheme;
        client_max_body_size 5m;
    }
}
EOF
  ln -sf "$SITE" /etc/nginx/sites-enabled/
fi
nginx -t && systemctl reload nginx

sleep 2
echo
echo "============================================================"
if curl -fsS "http://127.0.0.1:$PORT/health" >/dev/null; then
  echo " Demo app:    running (service $SERVICE)"
else
  echo " Demo app:    NOT responding — check: journalctl -u $SERVICE -e"
fi
echo " Real app:    untouched ($SRC_DIR)"
# Self-check: the demo ADDRESS must reach the DEMO app (port $PORT), not the
# real tracker. Checks HTTPS once a certificate exists for it.
URL="http://$DOMAIN/login"
[[ -d "/etc/letsencrypt/live/$DOMAIN" ]] && URL="https://$DOMAIN/login"
if curl -skL --max-time 8 --resolve "$DOMAIN:80:127.0.0.1" --resolve "$DOMAIN:443:127.0.0.1" "$URL" \
    | grep -q "fictional"; then
  echo " Routing:     $URL reaches the DEMO app"
else
  echo " WARNING:     $URL does NOT reach the demo app. See which nginx site has it:"
  echo "              grep -l 'server_name $DOMAIN' /etc/nginx/sites-enabled/*"
fi
echo " Next, if not done yet:"
echo "   1. DNS: add an A record for ${DOMAIN%%.*} pointing at this server's IP"
echo "   2. HTTPS (only AFTER this script has run once): sudo certbot --nginx -d $DOMAIN"
echo "   3. Open https://$DOMAIN and sign in with the DEMO login"
echo "      (sign-in needs HTTPS, so do step 2 first)"
echo " Reset demo data: sudo bash deploy/demo-setup.sh $DOMAIN --reset"
echo "============================================================"
