#!/usr/bin/env bash
# One-time setup of gehört on an Oracle Always Free server (Ubuntu 24.04, Ampere/ARM, 2 OCPU / 12 GB).
# Run as the default "ubuntu" user:   bash setup.sh https://github.com/ColdZero00/pflegegeld-assistant.git
# Safe to run again: it skips what is already done.
set -euo pipefail
REPO_URL="${1:?Usage: bash setup.sh <git repository URL>}"
APP=/opt/gehoert
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a   # no installer questions

echo "== 1/7 System packages"
sudo apt-get update -y
sudo apt-get install -y git curl python3-venv python3-dev build-essential nodejs npm \
  debian-keyring debian-archive-keyring apt-transport-https gnupg iptables-persistent

echo "== 2/7 Caddy (HTTPS with a free Let's Encrypt certificate)"
if ! command -v caddy >/dev/null; then
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key | sudo gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update -y && sudo apt-get install -y caddy
fi

echo "== 3/7 Open ports 80/443 in the server firewall (Oracle images block them by default)"
for port in 80 443; do
  sudo iptables -C INPUT -p tcp --dport $port -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 5 -p tcp --dport $port -j ACCEPT
done
sudo netfilter-persistent save

echo "== 4/7 Code"
sudo mkdir -p "$APP" && sudo chown "$USER:$USER" "$APP"
[ -d "$APP/.git" ] || git clone "$REPO_URL" "$APP"
cd "$APP"

echo "== 5/7 Python packages and the local privacy filter (about 3 GB, takes a while)"
[ -d backend/.venv ] || python3 -m venv backend/.venv
backend/.venv/bin/pip install -q -U pip wheel
backend/.venv/bin/pip install -q -r backend/requirements.txt -r backend/requirements-privacy.txt huggingface_hub
[ -f .models/privacy-filter/original/config.json ] || backend/.venv/bin/python scripts/setup_privacy_filter.py --directory .models/privacy-filter

echo "== 6/7 Website build"
(cd frontend && npm ci --no-audit --no-fund && npm run build)

echo "== 7/7 Settings, service and HTTPS"
IP=$(curl -fsS https://ifconfig.me)
HOST="${IP//./-}.sslip.io"            # free hostname that points at this server's IP
if [ ! -f .env ]; then
  cp .env.example .env
  TOKEN=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")
  set_env() { if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else echo "$1=$2" >> .env; fi; }
  set_env AI_PROFILE api
  set_env PRIVACY_FILTER_CHECKPOINT "$APP/.models/privacy-filter/original"
  set_env PRIVACY_FILTER_DEVICE cpu
  set_env FAST_LLM_MODEL ""          # no Ollama on the server: rules + answer bank, then the API model
  set_env DEMO_ACCESS_TOKEN "$TOKEN"
  # Discussion contents are never logged; the old SESSION_LOG option is ignored.
fi
chmod 600 .env

sudo tee /etc/systemd/system/gehoert.service >/dev/null <<UNIT
[Unit]
Description=gehoert Pflegegeld assistant
After=network-online.target
[Service]
User=$USER
WorkingDirectory=$APP/backend
ExecStart=$APP/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
Restart=always
RestartSec=3
[Install]
WantedBy=multi-user.target
UNIT
echo "$HOST {
	encode gzip
	reverse_proxy 127.0.0.1:8000
}" | sudo tee /etc/caddy/Caddyfile >/dev/null
sudo systemctl daemon-reload
sudo systemctl enable --now gehoert
sudo systemctl restart caddy

echo
echo "Done. Next: put the API keys into $APP/.env (nano $APP/.env), then:  sudo systemctl restart gehoert"
echo "Demo link:  https://$HOST/#invite=$(grep '^DEMO_ACCESS_TOKEN=' .env | cut -d= -f2)"
