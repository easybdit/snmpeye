#!/usr/bin/env bash
# Install SNMPeye on the server. Run as root: sudo deploy/install.sh
# Safe to run again. Stops before the public site if the login file is missing.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
[ "$(id -u)" -eq 0 ] || { echo "run with sudo"; exit 1; }

id snmpeye >/dev/null 2>&1 || useradd --system --home /opt/snmpeye --shell /usr/sbin/nologin snmpeye

mkdir -p /opt/snmpeye /etc/snmpeye
rsync -a --delete --exclude .git --exclude deploy "$REPO_DIR"/ /opt/snmpeye/
install -d -o root -g root -m 0755 /opt/snmpeye/ui

install -m 0644 "$REPO_DIR/deploy/snmpeye.toml" /etc/snmpeye/snmpeye.toml
if [ ! -f /etc/snmpeye/env ]; then
  install -m 0640 -o root -g snmpeye "$REPO_DIR/deploy/env.example" /etc/snmpeye/env
  echo "Created /etc/snmpeye/env. Put the agent token in it, then run this script again."
fi
chown root:snmpeye /etc/snmpeye/env && chmod 0640 /etc/snmpeye/env

install -m 0644 "$REPO_DIR/deploy/snmpeye.service" /etc/systemd/system/snmpeye.service
install -m 0644 "$REPO_DIR/deploy/snmpeye-agent.service" /etc/systemd/system/snmpeye-agent.service
systemctl daemon-reload
systemctl enable --now snmpeye.service

if grep -q '^SNMPEYE_AGENT_TOKEN=.\+' /etc/snmpeye/env; then
  systemctl enable --now snmpeye-agent.service
else
  echo "Agent not started: SNMPEYE_AGENT_TOKEN is empty in /etc/snmpeye/env"
fi

if [ ! -f /etc/nginx/snmpeye.htpasswd ]; then
  echo "Site NOT enabled: create the login first:"
  echo "  sudo htpasswd -c /etc/nginx/snmpeye.htpasswd <username>"
  echo "Then run this script again."
  exit 0
fi
install -m 0644 "$REPO_DIR/deploy/nginx-snmpeye.conf" /etc/nginx/sites-available/snmpeye.easyiterp.com
ln -sfn /etc/nginx/sites-available/snmpeye.easyiterp.com /etc/nginx/sites-enabled/snmpeye.easyiterp.com
nginx -t
systemctl reload nginx
echo "Done. Next: sudo certbot --nginx -d snmpeye.easyiterp.com"
