# Troubleshooting

Start with the logs, then the command that tests one thing at a time.

    journalctl -u snmpeye -n 100           # Debian package or systemd
    docker compose logs snmpeye            # Docker
    python3 -m snmpeye -v serve -c ...     # from source, with debug output

## Server does not start

| Message | Cause and fix |
|---|---|
| `config file not found` | The `-c` path is wrong. |
| `config is not valid TOML` | Syntax error. Check quotes and brackets. The message gives the line. |
| `environment variable X is not set` | Set the variable in the service environment, then restart. |
| `target names must be unique` | Two `[[target]]` blocks have the same `name`. |
| `alert #N: missing 'metric'` | A required key is missing in that `[[alert]]`. |
| `SNMPv3 devices need the net-snmp tools` | Install `snmp` (Debian or Ubuntu) or `net-snmp-utils` (Fedora or RHEL). |
| `escalates to 'X', but no [[notifier]] has that name` | Give a `[[notifier]]` that `name`, or correct the name in the rule. |
| `Address already in use` | Another program uses port 9810. Change `listen_port`. |

## Devices show "down"

Run the test by hand, with the same community and address:

    snmpget -v2c -c YOUR_COMMUNITY 192.0.2.1 1.3.6.1.2.1.1.3.0

| Result | Fix |
|---|---|
| Timeout | Check the address, firewall, the device's SNMP setting, and the port. |
| Authentication failure | Wrong community, or the server's address is not allowed by the device. |
| No Such Instance / No Such Object | The OID is not on this device. Use `snmpwalk` to find the right one. |
| Works by hand, down in SNMPeye | Check `timeout` and `retries` in the target. Some devices are slow. Increase `timeout`. |

The `snmpeye check` command prints the same error SNMPeye sees.

## Metrics missing in Prometheus or Grafana

1. Open `/metrics` in a browser or with `curl`. Is the metric there?
2. If not, the poll failed or the OID returned text, not a number. Use `snmpeye check -c ...` to see the values.
3. If yes, check the Prometheus target page (Status → Targets). A 401 means the login for scraping is wrong.
4. Check the metric name: `snmpeye_<name>`, with the `name` from the config.

## Agent

| Symptom | Fix |
|---|---|
| `send failed: HTTP Error 401` | Wrong token, or the token belongs to another `name`. Compare with the server's `[[agent]]` entry. |
| `send failed: HTTP Error 413` | The payload is too large. Send fewer metrics. |
| `send failed: [SSL: CERTIFICATE_VERIFY_FAILED]` | The server's certificate is not trusted by this host. Check the certificate chain. |
| `send failed: timed out` | Firewall, DNS, or the server is down. Test with `curl -v https://monitor.example.com/healthz`. |
| Host shows "stale" in the UI | The agent stopped. Check `systemctl status snmpeye-agent` on the host. |

## Website and login

| Symptom | Fix |
|---|---|
| Login box keeps appearing | Wrong password or user. Recreate with `htpasswd -cB`. |
| `502 Bad Gateway` from nginx | The SNMPeye server is not running, or is not on `127.0.0.1:9810`. |
| `503` on many requests | Rate limit reached. Wait a few seconds. If it is you, check the number of open tabs and scripts. |
| Browser warns about the certificate | The certificate is not valid for this name, or the chain is incomplete. Renew or fix the chain. |
| Page is blank | Open the browser console (F12). A message about a missing file in `/assets/` usually means the UI was not installed. Run `ls ui/` (or `/opt/snmpeye/ui`) and check that `index.html` and `assets/` exist. |

## Sign-in and the admin password

| Symptom | Fix |
|---|---|
| The page asks for a password on every visit | Sessions last 12 hours and are lost when the server restarts. Sign in again. |
| "wrong password" | Check Caps Lock. If you forgot it, use **Forgot password?** on the sign-in box with your recovery code. |
| "too many failed attempts; wait 5 minutes" | Five wrong passwords in five minutes block that address for five minutes. Wait, then try again. |
| "the recovery code is wrong" | Type the code exactly as saved (dashes are optional, letters are not case-sensitive). Each code works once; after a reset you get a new one. |
| No recovery code and no server access | Ask someone with access to the server to run `sudo -u snmpeye snmpeye reset-admin -c /etc/snmpeye/snmpeye.toml`. |
| "setup required" when changing a device | The admin password has not been created yet. Open the page and run the setup wizard. |
| "sign in as admin to change devices" | You are not signed in. Use the sign-in box on the **Devices** page. |

## Database

| Symptom | Fix |
|---|---|
| `database error: MariaDB needs the PyMySQL package` | Install the MariaDB driver: `pip install "snmpeye[mysql]"`. |
| `database error: environment variable SNMPEYE_DATABASE_URL is not set` | Export the URL in the same terminal or service file. See [Database](database.md). |
| `database error` with an access denied message | The user, password or host in the URL is wrong, or the user has no rights on the `snmpeye` database. |
| System check shows the database as red | The file path is not writable (SQLite), or MariaDB is not reachable. Check the path, permissions and network. |

## Devices, graphs and agents

| Symptom | Fix |
|---|---|
| A new device shows no graph | Wait one poll (about a minute). The graph fills up as values arrive. |
| The graph is almost empty | The server has only been running a short time. History is kept in memory for `history_points` values (six hours by default). |
| `401 sign in as admin to change devices` (API) | Scripts send `Authorization: Bearer <SNMPEYE_ADMIN_TOKEN>`, or use a signed-in browser session with the `X-Requested-With: snmpeye` header. See [HTTP API](api.md). |
| "the template is used by N device(s)" | Change those devices to another profile first, then delete the template. |
| A host agent shows "stale" | The agent stopped sending. On the host run `systemctl status snmpeye-agent` (or the agent command) and check the server address. |

## Docker

| Symptom | Fix |
|---|---|
| The page is blank in Docker | Rebuild the image: `docker compose build --no-cache`. The UI is copied into the image at build time. |
| Port 9810 refuses connections | The compose file binds the port to `127.0.0.1` only. Open it on the server itself, or put a reverse proxy in front. |

## Alerts

| Symptom | Fix |
|---|---|
| No notification | Check the logs for `notifier ... failed`. The message names the channel. |
| Notification every poll | Not expected. Each state change sends one message. If you see repeats, restart the server and report it. |
| Alert never clears | The value is not seen again. Check the device or agent. A silent source stays firing by design. |

## Still stuck?

Open an issue at https://github.com/easybdit/snmpeye/issues with:

- SNMPeye version (`python3 -m snmpeye --version`)
- How you installed it (Docker, package, source) and the OS
- The output of the failing command, with secrets removed (communities, tokens, passwords, and IP addresses if they are private)

For security problems, follow [SECURITY.md](../SECURITY.md) instead of opening a public issue.
