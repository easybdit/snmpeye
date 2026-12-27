# SNMPeye

SNMP monitoring for network devices, with a small push agent for Linux hosts.
Metrics go to Prometheus and Grafana. A web UI shows the status and alerts.
The UI is available in English and Bangla, and new languages are easy to add.

- **Agentless polling:** SNMP v2c and v3 for routers, switches, OLTs, UPS units, printers and similar devices.
- **Push agent:** a small agent on Linux hosts sends load, memory and disk values over HTTPS with a token. It works behind NAT and firewalls.
- **Prometheus:** `/metrics` for Prometheus and Grafana.
- **Alerts:** threshold rules, with notifications by webhook, Slack, Telegram or email. Only state changes send a message.
- **JSON API:** `/api/v1/targets`, `/api/v1/agents`, `/api/v1/alerts`.
- **UI:** a separate static page in [ui/](ui/). It needs no build step and uses only the API.
- **Device profiles:** ready-made metric sets for routers and Linux servers, built only from published standards. See [docs/profiles.md](docs/profiles.md).
- **Light footprint:** Python 3.11+ standard library only. SNMP uses the net-snmp tools.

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

### 2. Debian or Ubuntu package

    scripts/build-deb.sh                       # or download a release .deb
    sudo apt install ./dist/snmpeye_0.1.0_all.deb
    sudo nano /etc/snmpeye/env                 # set SNMPEYE_* values
    sudo systemctl enable --now snmpeye

### 3. From source

    python3 -m snmpeye check -c examples/snmpeye.toml

Requires Python 3.11+ and the net-snmp tools (`snmp` on Debian, `net-snmp-utils` on Fedora and RHEL).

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

Full guides are in [docs/](docs/): getting started, configuration, SNMP devices, host agent, alerts, metrics, HTTP API, troubleshooting and development.

## Languages and time zones

- The UI detects the browser language and offers a picker. English is the default.
- Times are shown in the visitor's own time zone. The API always uses UTC epoch seconds.
- To add a language, see [ui/README.md](ui/README.md#adding-a-language).

## Security

- The HTTP server listens on localhost by default. Use a reverse proxy with HTTPS.
- The API has no login of its own. The production setup puts the whole site behind a bcrypt login over HTTPS. See [deploy/README.md](deploy/README.md) for the full checklist.
- Agent tokens are compared in constant time. Each token maps to one agent name.
- Report security issues privately. See [SECURITY.md](SECURITY.md).

## Development

    python3 -m unittest discover -s tests -v

The tests use a fake `snmpget` and `snmpwalk`, so no device is needed. CI runs on Python 3.11 to 3.13.
See [CONTRIBUTING.md](CONTRIBUTING.md) before you open a pull request.

## Roadmap

See [PLAN.md](PLAN.md): persistent storage, traps, a dashboard for device details, and an RPM package.

## Licence

Copyright (C) 2026 Md Murad Hosen.

GPL-3.0-or-later. See [LICENSE](LICENSE).
