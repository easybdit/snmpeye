# How to set up SNMPeye, step by step

This guide is for someone who is new to SNMPeye. Follow the steps in order. Each step ends with a check, so you know it worked before you go on.

Two ways to run it:

- **Part 1: on your own computer** (safe to try, nothing is exposed to the internet).
- **Part 2: on a server for your team** (needs a domain, HTTPS and a login).

Parts 3 to 5 apply to both: adding devices, host agents, alerts, graphs.

---

## Part 1: On your own computer

### Step 1. Install

You need Python 3.11 or newer. The SNMP tools are for testing by hand and for SNMPv3 devices.

- Debian or Ubuntu: `sudo apt install python3 snmp`
- Fedora or RHEL: `sudo dnf install python3 net-snmp-utils`

Get SNMPeye:

    git clone https://github.com/easybdit/snmpeye.git
    cd snmpeye

**Check:** `python3 -m snmpeye --version` prints `0.1.0`.

### Step 2. Make a configuration file

    cp examples/snmpeye.toml snmpeye.toml

Open `snmpeye.toml` in an editor. Add these two lines under `[server]`. They turn on the database and the admin token:

    database = "snmpeye.db"
    admin_token_env = "SNMPEYE_ADMIN_TOKEN"

Delete the example `[[target]]` blocks if you do not have those devices yet. Keep the `[[agent]]` block if you plan to use Step 6.

### Step 3. Start the server, then run the setup wizard

Start the server (Step 4 below) and open the page. The **setup wizard** appears the first time:

1. **Check:** the database must be green. If not, follow the line the wizard shows.
2. **Admin password:** type a password of at least 12 characters, twice. You type it yourself, in the browser. It is stored only as a hash. Write it down in a password manager.
3. **Done:** you are signed in. Next, add your first device.

### Step 4. Start the server

    python3 -m snmpeye serve -c snmpeye.toml

Keep this terminal open. Open a browser at **http://127.0.0.1:9810/**.

**Check:** the page opens. The **System check** card at the top shows:

| Check | What you should see |
|---|---|
| Database | green, "0 devices stored" |
| Admin token | green, "set" |
| Device polling | grey, "no devices yet" |
| Host agents | grey, "no agents yet" |

Grey is normal at this point. Red means something needs fixing (see [Troubleshooting](troubleshooting.md)).

### Step 5. Add your first device

1. In the page, click **Devices** in the top bar.
2. Type your admin password in the box at the top and click **Sign in**. You stay signed in for 12 hours.
3. Click **Add device** and fill in:
   - **Name:** a short name, for example `office-router`. Letters, digits, `.`, `_` and `-` only.
   - **Host or IP:** the device address, for example `192.0.2.1`.
   - **SNMP port:** `161` unless the device uses another port.
   - **Community:** the read-only SNMP community of the device. Type it yourself. It is stored in the database file, which is readable only by you (mode 600).
   - **Metric profile:** `standard-router` for routers and switches, `linux-snmpd` for Linux servers running snmpd.
4. Click **Save**.
5. Click the device name, then **Test now**.

**Check:**

- "Reachable. N values read." means SNMP works. Go to the overview. **Device polling** is now green.
- "Not reachable: Timeout" means the address, the firewall or the community is wrong. See [SNMP devices](snmp-devices.md#troubleshooting-snmp).

Test SNMP by hand first if you are unsure:

    snmpget -v2c -c YOUR_COMMUNITY 192.0.2.1 1.3.6.1.2.1.1.3.0

### Step 6. Add this computer as a host (optional)

This sends this computer's CPU load, memory and disk to SNMPeye.

1. In `snmpeye.toml`, the `[[agent]]` block has `token_env = "SNMPEYE_TOKEN_WEB1"`. Rename the name to your computer name, for example `my-laptop`, and change the variable name if you like.
2. Create a token for it, in a second terminal:

       export SNMPEYE_TOKEN_MY_LAPTOP="$(openssl rand -hex 32)"

   Use the same variable name in the config file. Restart the server (Ctrl+C, then the Step 4 command). Run the agent in the first terminal:

       python3 -m snmpeye agent --server http://127.0.0.1:9810 --token-env SNMPEYE_TOKEN_MY_LAPTOP --once

   Use the token from the variable, and start the server with that variable set.

**Check:** the output says `sent metrics`. The **Host agents** card turns green, and the host appears in the overview table with its load.

### Step 7. See graphs

Click a device or a host name. Graphs appear for each metric. Use the buttons **1 hour**, **6 hours** or **24 hours** to change the range.

Graphs come from the server's memory. They are kept for the time set by `history_points` (6 hours by default). For longer history, use Prometheus and Grafana (see [Metrics](metrics.md)).

### Step 8. Get alerts (optional)

Add to `snmpeye.toml`:

    [[alert]]
    name = "device-down"
    metric = "up"
    op = "=="
    threshold = 0
    severity = "critical"

    [[notifier]]
    type = "slack"
    url_env = "SNMPEYE_SLACK_URL"

Set the variable with your Slack webhook address, restart the server, and see [Alerts](alerts.md) for other channels.

**Check:** switch off the device or change its community. After one poll, a message arrives and the overview shows the alert.

---

## Part 2: On a server for your team

Do Part 1 on the server first. Then make it reachable safely.

You need: a Linux server, a domain name pointing to it (DNS A record), and root or sudo access.

### Step 9. Install the production setup

    git clone https://github.com/easybdit/snmpeye.git ~/snmpeye-src
    cd ~/snmpeye-src
    sudo deploy/install.sh

The script stops with a message at each step that needs you. Follow the printed instructions. The full list is in [deploy/README.md](../deploy/README.md).

### Step 10. Login and certificate

1. Create the login for `/metrics` (you type the password yourself):

       sudo htpasswd -cB /etc/nginx/snmpeye.htpasswd your-name

2. Get the certificate with the command the script prints.
3. Run `sudo deploy/install.sh` again.

**Check:** `https://your-domain/` shows the setup wizard the first time, then the sign-in page. After you sign in, the System check card shows the same green items as Part 1.

### Step 11. Admin token on the server

Put the admin token in `/etc/snmpeye/env` (the file is readable only by the service user):

    sudo nano /etc/snmpeye/env        # add SNMPEYE_ADMIN_TOKEN=...
    sudo systemctl restart snmpeye

Then enable the database in `/etc/snmpeye/snmpeye.toml`, under `[server]`:

    database = "/var/lib/snmpeye/snmpeye.db"

Restart again: `sudo systemctl restart snmpeye`. The directory `/var/lib/snmpeye` is created and owned by the service user automatically.

**Check:** `sudo journalctl -u snmpeye -n 20` shows no errors, and the System check card shows the database as green.

### Step 12. Add devices and agents on the server

Repeat Steps 5 and 6 on the server's address. Each team member signs in with their own SNMPeye account (Devices page, Users). Only people who know the admin token can change devices.

---

## Part 3: Everyday use

- **Add a host agent:** Devices page → **Host agents** → type the host name → **Create agent**. Copy the token shown, put it on the host as `SNMPEYE_AGENT_TOKEN`. It is shown only once.
- **Make a metric template:** Devices page → **Metric templates** → name, description, and a JSON list of metrics. Pick it as the profile when adding a device.

- **Check that everything works:** open the overview and read the System check card. Any red item says what to fix.
- **Change a device:** Devices → click the name → edit → Save. Leave the community field empty to keep the current one.
- **Stop polling a device without deleting it:** untick **Polling enabled** and Save.
- **Delete a device:** click the name → **Delete**. Its history stays in memory until it expires.
- **Forgot the admin password?** Two ways:
  - On the sign-in box, click **Forgot password?**, enter your recovery code (shown once at setup) and a new password. All current sign-ins end.
  - On the server, as the service user: `sudo -u snmpeye snmpeye reset-admin -c /etc/snmpeye/snmpeye.toml`. It asks for the new password and prints a new recovery code.
- **Sign out:** the top bar shows your sign-in state. Use **Sign out** to end your session on this computer.

## Part 4: Using the API instead of the UI

Everything in the UI is also in the API. See [HTTP API](api.md) and the device endpoints:

    curl -X POST https://your-domain/api/v1/devices \
      -H "Authorization: Bearer $SNMPEYE_ADMIN_TOKEN" \
      -H "Content-Type: application/json" \
      -d '{"name":"office-router","host":"192.0.2.1","community":"YOUR_COMMUNITY","profile":"standard-router"}'

The bearer header is the admin token.

## Part 5: Checklist before you tell your team it is ready

- [ ] The System check card is green for database, admin token and polling.
- [ ] Every device shows "Reachable" in **Test now**.
- [ ] At least one alert reaches your phone or chat (send a test by stopping a device).
- [ ] The admin token is stored in a password manager, not in a chat.
- [ ] Only the team has the login. HTTPS shows a valid certificate in the browser.
- [ ] Backups: copy `/var/lib/snmpeye/snmpeye.db` regularly. It holds your devices.
- [ ] Updates: `cd ~/snmpeye-src && git pull && sudo deploy/install.sh && sudo systemctl restart snmpeye`.

If a step does not match what you see, send the exact message or the output of the failing command. Never send the admin token, the SNMP community or the login password.
