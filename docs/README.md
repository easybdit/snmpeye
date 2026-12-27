# SNMPeye documentation

| Guide | For | What it covers |
|---|---|---|
| [How to set up, step by step](how-to-setup.md) | new users | Full walkthrough: local test, team server, devices, agents, alerts |
| [Getting started](getting-started.md) | everyone | Install, first run, first device |
| [Configuration](configuration.md) | operators | Every setting in `snmpeye.toml` |
| [SNMP devices](snmp-devices.md) | network engineers | SNMP v2c and v3 setup, common OIDs, examples |
| [Device profiles](profiles.md) | everyone | Ready-made metric sets for routers and Linux servers |
| [Host agent](agent.md) | Linux admins | Installing the push agent on hosts |
| [Network discovery](discovery.md) | network engineers | Scan an address range for SNMP devices, add the ones you choose |
| [Responsible use](responsible-use.md) | everyone | Rules for scanning networks: authorisation, community strings, reporting misuse |
| [Alerts](alerts.md) | operators | Rules, severities, notifiers (webhook, Slack, Telegram, email) |
| [SNMP traps](traps.md) | network engineers | Receive v1 and v2c traps and informs |
| [Metrics](metrics.md) | Prometheus and Grafana users | Metric names, labels, example queries |
| [HTTP API](api.md) | developers | Endpoints, payloads, responses |
| [Web UI](../ui/README.md) | everyone | The status page, languages, adding a language |
| [Production deployment](../deploy/README.md) | server admins | HTTPS, login, firewall, fail2ban, updates |
| [Database](database.md) | server admins | SQLite or MariaDB, setup and backups |
| [Troubleshooting](troubleshooting.md) | everyone | Common errors and how to fix them |
| [Development](development.md) | contributors | Tests, layout, how to add a metric or a language |

Other files: [README](../README.md), [PLAN](../PLAN.md), [CHANGELOG](../CHANGELOG.md), [CONTRIBUTING](../CONTRIBUTING.md), [SECURITY](../SECURITY.md).
