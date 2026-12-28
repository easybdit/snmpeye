#!/usr/bin/env bash
# Install or update SNMPeye on the server. Run as root: sudo deploy/install.sh
# Safe to run again. It stops with a clear message at each missing step:
#   1. service user, files and systemd units
#   2. agent token in /etc/snmpeye/env
#   3. login file for /metrics (bcrypt) in /etc/nginx/snmpeye.htpasswd
#   4. certificate (bootstrap HTTP config first, then the full HTTPS config)
set -euo pipefail

DOMAIN="snmpeye.easyiterp.com"
REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SITE="/etc/nginx/sites-available/${DOMAIN}"
ACME_ROOT="/var/www/snmpeye-acme"

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo $0"; exit 1; }
command -v rsync >/dev/null || { echo "Install rsync first: apt install rsync"; exit 1; }
command -v nginx >/dev/null || { echo "Install nginx first: apt install nginx"; exit 1; }

# 1. Service user, files, units
id snmpeye >/dev/null 2>&1 || useradd --system --home /opt/snmpeye --shell /usr/sbin/nologin snmpeye
mkdir -p /opt/snmpeye /etc/snmpeye
rsync -a --delete --exclude .git --exclude deploy --exclude tests --exclude docker "$REPO_DIR"/ /opt/snmpeye/

if [ ! -f /etc/snmpeye/snmpeye.toml ]; then
  install -m 0644 "$REPO_DIR/deploy/snmpeye.toml" /etc/snmpeye/snmpeye.toml
fi
if [ ! -f /etc/snmpeye/env ]; then
  install -m 0640 "$REPO_DIR/deploy/env.example" /etc/snmpeye/env
  echo "Created /etc/snmpeye/env (empty token)."
fi
chown root:snmpeye /etc/snmpeye/env
chmod 0640 /etc/snmpeye/env

install -m 0644 "$REPO_DIR/deploy/snmpeye.service" /etc/systemd/system/snmpeye.service
install -m 0644 "$REPO_DIR/deploy/snmpeye-agent.service" /etc/systemd/system/snmpeye-agent.service
systemctl daemon-reload
systemctl enable --now snmpeye.service

# 2. Agent (this host). Needs the token in /etc/snmpeye/env.
if grep -q '^SNMPEYE_AGENT_TOKEN=.\+' /etc/snmpeye/env; then
  systemctl enable --now snmpeye-agent.service
else
  echo "Agent not started: set SNMPEYE_AGENT_TOKEN in /etc/snmpeye/env, then run this script again."
fi

# 3. Login file. Passwords must be bcrypt (htpasswd -B).
if [ ! -f /etc/nginx/snmpeye.htpasswd ]; then
  cat <<MSG
Site not enabled yet. Create the login for /metrics (you type the password yourself):
  sudo htpasswd -cB /etc/nginx/snmpeye.htpasswd <username>
Then run this script again.
MSG
  exit 0
fi
if grep -qv '^[^:]*:\$2[aby]\$' /etc/nginx/snmpeye.htpasswd; then
  echo "Warning: /etc/nginx/snmpeye.htpasswd has entries that are not bcrypt. Recreate them with htpasswd -B."
fi

# nginx-wide settings (server_tokens, rate-limit zones)
install -m 0644 "$REPO_DIR/deploy/nginx/snmpeye-limits.conf" /etc/nginx/conf.d/snmpeye-limits.conf
mkdir -p "$ACME_ROOT"

# 4. Certificate. Until it exists, use the HTTP-only bootstrap config.
if [ ! -f "/etc/letsencrypt/live/${DOMAIN}/fullchain.pem" ]; then
  install -m 0644 "$REPO_DIR/deploy/nginx/snmpeye-bootstrap.conf" "$SITE"
  ln -sfn "$SITE" "/etc/nginx/sites-enabled/${DOMAIN}"
  nginx -t
  systemctl reload nginx
  cat <<MSG
Bootstrap site enabled. Now get the certificate:
  sudo certbot certonly --webroot -w ${ACME_ROOT} -d ${DOMAIN} --deploy-hook "systemctl reload nginx"
Then run this script again to enable HTTPS and the login.
MSG
  exit 0
fi

# Full HTTPS site. nginx does not protect the API, so SNMPeye itself must ask for a sign-in.
if ! grep -Eq '^[[:space:]]*require_login[[:space:]]*=[[:space:]]*true' /etc/snmpeye/snmpeye.toml; then
  echo "Stopped: add 'require_login = true' (and 'database') under [server] in /etc/snmpeye/snmpeye.toml, then run this script again."
  echo "The nginx site was not changed."
  exit 1
fi
systemctl restart snmpeye.service
for _ in $(seq 20); do curl -fsS -m 2 http://127.0.0.1:9810/healthz >/dev/null 2>&1 && break; sleep 1; done
if [ "$(curl -s -m 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:9810/api/v1/devices)" != 401 ]; then
  echo "Stopped: SNMPeye answers without a sign-in. The nginx site was not changed."
  exit 1
fi
install -m 0644 "$REPO_DIR/deploy/nginx/snmpeye.conf" "$SITE"
ln -sfn "$SITE" "/etc/nginx/sites-enabled/${DOMAIN}"
nginx -t
systemctl reload nginx
echo "Done: https://${DOMAIN} (login required)."
echo "Check: curl -I https://${DOMAIN}/healthz"
