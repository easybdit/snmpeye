# SNMPeye: open-source SNMP network monitoring

**SNMPeye is a free, self-hosted SNMP monitoring tool for routers, switches, OLTs and Linux servers.** It polls devices over SNMP v2c and v3, collects host metrics with a small agent, exports everything to Prometheus and Grafana, sends alerts, and gives you a web dashboard with graphs. It runs on one small server or on your laptop, with no database server to install.

[![Licence: GPL v3](https://img.shields.io/badge/licence-GPL--3.0--or--later-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)
[![No pip dependencies](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](pyproject.toml)

**Good fit if you are looking for:** an open-source SNMP monitoring tool, a lightweight alternative to Cacti or LibreNMS for a small network, a self-hosted monitor for ISPs, offices and labs, or an SNMP exporter for Prometheus and Grafana.

## Why SNMPeye

- **Set up in minutes:** `snmpeye init`, then `snmpeye serve`, then the setup wizard in your browser. No database server to install.
- **Agentless first:** SNMP v1, v2c and v3 for routers, switches, OLTs and similar devices. A small agent for Linux hosts when SNMP is not an option.
- **Built-in dashboard:** device and host pages, graphs for 1 hour, 6 hours and 24 hours, alerts, and a System check card. English and Bangla.
- **Prometheus and Grafana ready:** a `/metrics` endpoint, and a Grafana dashboard you can import.
- **Alerts where you work:** webhook, Slack, Telegram and email. A notification is sent when something changes, not on every check.
- **Admin and viewer roles:** viewers look, admins change. Every admin action is in an audit log.
- **Network discovery:** scan an address range for SNMP devices (admin only, with confirmation and limits). Nothing is added without a click.
- **Inventory, uptime and CSV:** state, interfaces, CPU and availability per device, downloadable as a spreadsheet.
- **Network map:** LLDP neighbours drawn as a map. Drag devices into place and add your own links.
- **Graph templates:** choose metrics, colours, line or area, and one graph or one per interface, with a live preview.
- **SLA report:** availability per device against your goal, with CSV download.
- **Alert schedules, maintenance and escalation:** quiet hours, planned work, and more people told when a problem lasts.
- **SNMP traps:** receive v1 and v2c traps and informs (off by default).
- **Safe by default:** the admin password is set in the browser and stored only as a hash. Recovery codes, rate-limited sign-in, HTTPS-only production setup and fail2ban rules are included.
- **Small and transparent:** Python standard library only. No third-party packages on the server.

## Quick start

    git clone https://github.com/easybdit/snmpeye.git && cd snmpeye
    python3 -m snmpeye init          # writes snmpeye.toml with a database
    python3 -m snmpeye serve -c snmpeye.toml

Open http://127.0.0.1:9810/, create your admin password in the setup wizard, then add your first device on the **Devices** page. The full walkthrough is in [docs/how-to-setup.md](docs/how-to-setup.md).

Also available: a Docker image ([docker-compose.yml](docker-compose.yml)) with Prometheus and Grafana, and Debian and RPM packages (`scripts/build-deb.sh`, `scripts/build-rpm.sh`).

## How SNMPeye compares

| | SNMPeye | Cacti | LibreNMS | Zabbix |
|---|---|---|---|---|
| Main focus | SNMP devices and small hosts, simple setup | Graphs from RRD files | Network device discovery and alerts | Full monitoring platform |
| Database to run | none (SQLite file) | MySQL or MariaDB | MySQL or MariaDB | PostgreSQL or MySQL |
| Language | Python (standard library) | PHP | PHP | C and PHP |
| Built-in agent | yes, small Linux agent | no | no | yes |
| Prometheus endpoint | yes | no | no | no |

SNMPeye is deliberately smaller than these tools. If you run a large network with thousands of devices, a full platform such as LibreNMS or Zabbix may suit you better.

## Who uses it

Small ISPs and their OLT and MikroTik routers, offices with a few switches and servers, schools and labs, and hobbyists who want SNMP graphs without a heavy stack.

## Install

Choose one.

### 1. Docker (any OS with Docker)

    git clone https://github.com/easybdit/snmpeye.git && cd snmpeye
    cp .env.example .env                       # add the SNMP community and agent token
    mkdir -p .secrets && openssl rand -base64 24 > .secrets/grafana_admin_password
    docker compose up -d

Then open Grafana at http://127.0.0.1:3000 (user `admin`), Prometheus at
http://127.0.0.1:9090, and SNMPeye at http://127.0.0.1:9810. All ports are bound to
localhost. Put a reverse proxy with HTTPS in front before you expose them.

The image is built on Alpine and has no pip and no net-snmp tools. For SNMPv3 devices build it with
`docker compose build --build-arg SNMPV3=1`. Open CVEs of the base image are listed in [CHANGELOG.md](CHANGELOG.md) under Security.

### 2. Debian or Ubuntu package

    scripts/build-deb.sh                       # or download a release .deb
    sudo apt install ./dist/snmpeye_0.1.0_all.deb
    sudo nano /etc/snmpeye/env                 # set SNMPEYE_* values
    sudo systemctl enable --now snmpeye

### 3. Fedora or RHEL 10 package

    scripts/build-rpm.sh                       # needs nfpm, or Docker (see the script)
    sudo dnf install ./dist/snmpeye-0.1.0-1.noarch.rpm
    sudo systemctl enable --now snmpeye

### 4. From source

    python3 -m snmpeye check -c examples/snmpeye.toml

Requires Python 3.11+. Only SNMPv3 devices also need the net-snmp tools (`snmp` on Debian, `net-snmp-utils` on Fedora and RHEL).

## Configure

Start from [examples/snmpeye.toml](examples/snmpeye.toml). Secrets are read from environment
variables and never stored in the config file:

    export SNMPEYE_COMMUNITY_CORE='your-community'
    export SNMPEYE_AGENT_TOKEN="$(openssl rand -hex 32)"

Run the server:

    python3 -m snmpeye serve -c snmpeye.toml

Run an agent on a Linux host (use the token that matches the agent name in the config):

    export SNMPEYE_AGENT_TOKEN='the-token-for-this-host'
    python3 -m snmpeye agent --server https://monitor.example.com --interval 60

## Alerts

    [[alert]]
    name = "device-down"
    metric = "up"          # 1 when the device answers, 0 when it does not
    op = "=="
    threshold = 0
    severity = "critical"

    [[notifier]]
    type = "slack"
    url_env = "SNMPEYE_SLACK_URL"

Notifier types: `webhook`, `slack`, `telegram`, `email`. See the examples for all options.

## Metrics

| Metric | Source | Labels |
|---|---|---|
| `snmpeye_up` | SNMP poll result (1 or 0) | `target` |
| `snmpeye_last_poll_age_seconds` | time since the last poll | `target` |
| `snmpeye_<name>` | your `[[target.metric]]` | `target` plus the walk label |
| `snmpeye_host_load1`, `_load5`, `_load15` | agent | `host` |
| `snmpeye_host_memory_total_bytes`, `_memory_available_bytes` | agent | `host` |
| `snmpeye_host_disk_total_bytes`, `_disk_used_bytes`, `_disk_available_bytes` | agent | `host` |

## Documentation

For AI assistants: a short machine-readable summary is in [llms.txt](llms.txt).

| Guide | For |
|---|---|
| [Getting started](docs/getting-started.md) | everyone: first device in about 15 minutes |
| [How to set up, step by step](docs/how-to-setup.md) | new users: local test and team server |
| [Configuration](docs/configuration.md) | every setting |
| [Database](docs/database.md) | SQLite or MariaDB |
| [Integrations](docs/integrations.md) | Prometheus, Grafana, Slack, Telegram, email, webhooks |
| [SNMP devices](docs/snmp-devices.md) and [profiles](docs/profiles.md) | routers, switches, Linux |
| [Host agent](docs/agent.md) and [alerts](docs/alerts.md) | hosts and notifications |
| [SNMP traps](docs/traps.md) | receiving traps from devices |
| [HTTP API](docs/api.md) | scripts and automation |
| [Troubleshooting](docs/troubleshooting.md) | common problems and fixes |
| [Production deployment](deploy/README.md) | HTTPS, login, firewall |

Full guides are in [docs/](docs/): getting started, configuration, SNMP devices, host agent, alerts, metrics, HTTP API, troubleshooting and development.

## Languages and time zones

- The UI detects the browser language and offers a picker. English is the default.
- Times are shown in the visitor's own time zone. The API always uses UTC epoch seconds.
- To add a language, see [ui/README.md](ui/README.md#adding-a-language).

## Security

- The HTTP server listens on localhost by default. Use a reverse proxy with HTTPS.
- Reading the API is open by default, for use on localhost. Set `require_login = true` on a server that others can reach: the UI then opens with a sign-in page and the API refuses signed-out requests. See [deploy/README.md](deploy/README.md) for the full checklist.
- Agent tokens are compared in constant time. Each token maps to one agent name.
- Report security issues privately. See [SECURITY.md](SECURITY.md).

## Development

    python3 -m unittest discover -s tests -v

The tests bring their own small SNMP agent, so no device is needed. CI runs on Python 3.11 to 3.14.
See [CONTRIBUTING.md](CONTRIBUTING.md) before you open a pull request.

## Roadmap

Still to come: SNMPv3 without the net-snmp tools, device names and traffic on map links, and tests with more device brands. See [PLAN.md](PLAN.md) and [CHANGELOG.md](CHANGELOG.md).

## Licence

Copyright (C) 2026 Md Murad Hosen.

GPL-3.0-or-later. See [LICENSE](LICENSE).
