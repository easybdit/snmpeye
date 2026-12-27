# SNMPeye

SNMP monitoring for network devices, plus a small push agent for Linux hosts.
Metrics go to Prometheus, and a separate web UI shows the status.

- **Pull (agentless):** the server polls routers, switches, OLTs and similar devices over SNMP v2c.
- **Push (agent):** a small agent on Linux hosts sends CPU load, memory and disk to the server with a token. This works behind NAT.
- **Prometheus:** `/metrics` for Prometheus and Grafana.
- **JSON API:** `/api/v1/targets` and `/api/v1/agents`, used by the UI.
- **UI:** a separate static page in [ui/](ui/). It does not need the server code.

Python 3.11 or newer. No pip dependencies. SNMP is done with the net-snmp tools.

## Install

Debian or Ubuntu:

    sudo apt install snmp python3

Fedora or RHEL:

    sudo dnf install net-snmp-utils python3

Then get the code:

    git clone https://github.com/easybdit/snmpeye.git
    cd snmpeye

## Configure

Copy and edit the example:

    cp examples/snmpeye.toml snmpeye.toml

Secrets are read from environment variables, not from the file:

    export SNMPEYE_COMMUNITY_CORE='your-community'
    export SNMPEYE_TOKEN_WEB1='a-long-random-token'

Generate a token with `openssl rand -hex 32`.

## Run the server

Check the devices once:

    python3 -m snmpeye check -c snmpeye.toml

Run the collector and HTTP server:

    python3 -m snmpeye serve -c snmpeye.toml

Then:

- `curl http://127.0.0.1:9810/metrics`
- `curl http://127.0.0.1:9810/api/v1/targets`
- `curl http://127.0.0.1:9810/healthz`

Put nginx in front for HTTPS. Do not expose port 9810 directly to the internet.

## Run the agent on a Linux host

    export SNMPEYE_AGENT_TOKEN='the-token-for-this-host'
    python3 -m snmpeye agent --server https://monitor.example.com --interval 60

Test once with `--once`. The name in the config must match the host name used for the token.

## Metrics

| Metric | Source | Labels |
|---|---|---|
| `snmpeye_up` | SNMP poll result | `target` |
| `snmpeye_last_poll_age_seconds` | SNMP poll time | `target` |
| `snmpeye_<name>` | your `[[target.metric]]` | `target` plus the walk label |
| `snmpeye_host_load1`, `_load5`, `_load15` | agent | `host` |
| `snmpeye_host_memory_total_bytes`, `_memory_available_bytes` | agent | `host` |
| `snmpeye_host_disk_total_bytes`, `_disk_used_bytes`, `_disk_available_bytes` | agent | `host` |

## UI

See [ui/README.md](ui/README.md). The UI is a static page. Serve it with nginx under the same host as the API.

## Tests

    python3 -m unittest discover -s tests -v

The tests use a fake `snmpget` and `snmpwalk`, so no device is needed.

## Status

Version 0.1.0 is an early release. See [PLAN.md](PLAN.md) for the roadmap:
alerts, persistent storage, Docker, and `.deb`/`.rpm` packages.

## Licence

GPL-3.0-or-later. See [LICENSE](LICENSE).
