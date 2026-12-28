# Production deployment: snmpeye.easyiterp.com

This folder holds the files for running SNMPeye on one server behind nginx.
Run `sudo deploy/install.sh` as described below. It is safe to run again.

## Steps

1. Clone the repository on the server and install the packages:
       sudo apt install nginx certbot python3 snmp rsync apache2-utils
       git clone https://github.com/easybdit/snmpeye.git ~/snmpeye-src
       cd ~/snmpeye-src
2. First run. It creates the service user and units, then stops at the login step:
       sudo deploy/install.sh
3. Agent token. Generate it and type it into the file yourself:
       openssl rand -hex 32
       sudo nano /etc/snmpeye/env          # SNMPEYE_AGENT_TOKEN=...
4. Login for `/metrics` (bcrypt). You type the password at the prompt:
       sudo htpasswd -cB /etc/nginx/snmpeye.htpasswd <username>
5. Run the script again. It enables the HTTP bootstrap site and stops at the certificate step:
       sudo deploy/install.sh
6. Certificate:
       sudo certbot certonly --webroot -w /var/www/snmpeye-acme -d snmpeye.easyiterp.com \
         --deploy-hook "systemctl reload nginx"
7. Run the script once more. It enables HTTPS and the login:
       sudo deploy/install.sh
8. Check:
       curl -I https://snmpeye.easyiterp.com/healthz     # 200, with the security headers
       curl -I https://snmpeye.easyiterp.com/            # 200, the sign-in page
       curl -I https://snmpeye.easyiterp.com/api/v1/devices   # 401 without a sign-in

## One-command finish (recommended)

After the first `git clone`, this single script does steps 1 to 7 above, except the login and certificate:

    cd ~/snmpeye-src && sudo deploy/finish-setup.sh

It installs the code, asks you to type the admin token (hidden), turns on the device database, restarts SNMPeye and prints the System check. It never prints secrets, and it is safe to run again.

## Database

The default is a SQLite file in `/var/lib/snmpeye/`. For a larger installation, MariaDB works the same way: install `pip install "snmpeye[mysql]"`, put the URL in `/etc/snmpeye/env` as `SNMPEYE_DATABASE_URL`, and set `database = "env:SNMPEYE_DATABASE_URL"` in `/etc/snmpeye/snmpeye.toml`. See [Database](../docs/database.md).

## What is protected

| Layer | Setting |
|---|---|
| Transport | HTTPS only, TLS 1.2 and 1.3, HSTS (2 years), HTTP redirects to HTTPS |
| Login | SNMPeye's own sign-in page (`require_login = true`), PBKDF2 passwords, every API route. `/metrics` uses HTTP basic auth |
| Agents | separate bearer token per host, no site login, its own rate limit |
| Browser | Content-Security-Policy (no inline scripts or styles), `X-Frame-Options: DENY`, `nosniff`, strict referrer, COOP/CORP |
| Abuse | per-IP rate limits, 16 KB body limit for the site, 64 KB for agent pushes |
| Information | `server_tokens off`, API and metrics sent with `Cache-Control: no-store` |
| Files | hidden files (`.git`, `.env`) are never served |
| Process | systemd: non-root user, `ProtectSystem=strict`, `ProtectHome`, `NoNewPrivileges` |
| Network | SNMPeye listens on 127.0.0.1 only. Only ports 80 and 443 are open |

## Recommended extras

- **Firewall:** allow only SSH, 80 and 443. For example with ufw:
      sudo ufw allow OpenSSH && sudo ufw allow 'Nginx Full' && sudo ufw enable
- **fail2ban** blocks repeated failed logins to `/metrics`. SNMPeye itself blocks an address for five minutes after five wrong passwords:
      sudo cp deploy/fail2ban/snmpeye-auth.conf /etc/fail2ban/filter.d/
      sudo cp deploy/fail2ban/snmpeye-auth.local /etc/fail2ban/jail.d/
      sudo systemctl restart fail2ban
- **Stronger login:** the sign-in has no two-factor login. For more than a few users, put the site behind SSO (for example oauth2-proxy with your identity provider) or a VPN such as WireGuard or Tailscale.
- **Prometheus scraping** through the public URL needs `basic_auth` in `prometheus.yml`. Scraping inside the Docker network (`snmpeye:9810`) avoids this.

## Routine checks

- Certificate renewal: `sudo certbot renew --dry-run` (certbot's timer renews it automatically).
- Token rotation: change `SNMPEYE_AGENT_TOKEN` and the agent's environment, then restart both services.
- Login rotation: `sudo htpasswd -B /etc/nginx/snmpeye.htpasswd <username>` to change the `/metrics` password.
- Updates: `git pull` in `~/snmpeye-src`, then `sudo deploy/install.sh`. Config files already in `/etc/snmpeye` are kept.
- Logs: `journalctl -u snmpeye -u snmpeye-agent` and `/var/log/nginx/error.log`.
