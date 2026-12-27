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
| `net-snmp tools (snmpget, snmpwalk) not found` | Install `snmp` (Debian or Ubuntu) or `net-snmp-utils` (Fedora or RHEL). |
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
| Page is blank | Open the browser console. A failed load of `app.js`, `i18n.js` or `config.js` usually means the wrong path or a blocked file. |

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
