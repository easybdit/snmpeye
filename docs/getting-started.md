# Getting started

This guide takes you from nothing to a first working device in about 15 minutes. Every step ends with a check, so you know it worked before you go on.

## What you need

- A Linux machine, or Docker. Python 3.11 or newer for the source install.
- The net-snmp tools, for testing SNMP by hand. Debian and Ubuntu: `snmp`. Fedora and RHEL: `net-snmp-utils`.
- One SNMP-enabled device to try (a router, a switch, or a Linux server running `snmpd`).

## 1. Install

Pick one. Full details are in the [README](../README.md#install).

- **Source (any Linux):** clone the repository, then use `python3 -m snmpeye`. No pip packages are needed.
- **Docker:** `docker compose up -d`. This also starts Prometheus and Grafana.
- **Debian or Ubuntu:** `scripts/build-deb.sh`, then `sudo apt install ./dist/snmpeye_*.deb`.

    git clone https://github.com/easybdit/snmpeye.git && cd snmpeye

**Check:** `python3 -m snmpeye --version` prints `0.1.0`.

## 2. Test SNMP by hand

Before you configure SNMPeye, make sure the device answers:

    snmpget -v2c -c YOUR_COMMUNITY 192.0.2.1 1.3.6.1.2.1.1.1.0

You should see the device description. If not, fix SNMP on the device first. See [SNMP devices](snmp-devices.md).

## 3. Create the configuration

    python3 -m snmpeye init

This writes `snmpeye.toml` with a database file already set. It contains no secrets. (To choose another file name or location, use `--output` and `--database`.)

**Check:** `python3 -m snmpeye serve -c snmpeye.toml` starts and shows `listening on 127.0.0.1:9810`. Stop it with Ctrl+C for now.

## 4. Start the server

    python3 -m snmpeye serve -c snmpeye.toml

Keep this terminal open. The server listens on `127.0.0.1:9810` only.

**Check** in another terminal:

    curl http://127.0.0.1:9810/healthz            # ok
    curl http://127.0.0.1:9810/api/v1/setup       # needs_setup: true on a new install

## 5. Set the admin password

Open **http://127.0.0.1:9810/** in your browser. On a new install, the setup wizard appears:

1. **Check:** the database line must be green.
2. **Admin password:** type a password of at least 12 characters, or press **Generate** for a strong one. Type it yourself; SNMPeye stores only a hash.
3. **Recovery code:** a code appears once. Save it in a password manager. You need it if you forget the password (see [Troubleshooting](troubleshooting.md#sign-in-and-the-admin-password)).

**Check:** after the wizard, the overview opens and the top bar says **Signed in as admin**.

## 6. Add your first device

1. Click **Devices** in the sidebar.
2. Click **Add device** and fill in:
   - **Name:** for example `office-router` (letters, digits, `.`, `_`, `-`).
   - **Host or IP:** the device address, for example `192.0.2.1`.
   - **Community:** the read-only SNMP community. It is stored in the database file, readable only by the service user.
   - **Metric profile:** `standard-router` for routers and switches, `linux-snmpd` for Linux servers with `snmpd`. You can also pick a template you saved (see step 8).
3. Click **Save**, then **Test now**.

**Check:** "Reachable. N values read." appears. The device shows in the overview within one poll (about a minute by default). Click its name to see its graphs.

## 7. Add a host (optional)

A Linux host can send its own load, memory and disk to SNMPeye without SNMP:

1. On the **Devices** page, under **Host agents**, type a host name and click **Create agent**.
2. Copy the token that appears. It is shown only once.
3. On that host, run:

       export SNMPEYE_AGENT_TOKEN='the-token'
       python3 -m snmpeye agent --server http://monitor.example.com:9810 --interval 60

**Check:** the host appears on the overview as **online** within a minute.

## 8. Save a metric template (optional)

If you monitor many devices of the same kind, save their metrics once. On the **Devices** page, under **Metric templates**, enter a name and a JSON list of metrics, for example:

    [{"name": "uptime", "oid": "1.3.6.1.2.1.1.3.0", "scale": 0.01}]

Then choose the template as the profile when you add a device.

## 9. Get alerts (optional)

Add a notifier and a rule to `snmpeye.toml`. The examples are in [Alerts](alerts.md) and [Integrations](integrations.md) (Slack, Telegram, email and webhooks).

## Next steps

- Team server with HTTPS and a login: [How to set up, step by step](how-to-setup.md) and [Production deployment](../deploy/README.md).
- Larger installations: [Database](database.md) (MariaDB).
- Grafana dashboards: [Integrations](integrations.md#grafana).
- Problems: [Troubleshooting](troubleshooting.md).
