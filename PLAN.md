# SNMPeye: analysis and plan

## 1. What it is

SNMPeye is a **hybrid** monitoring system:

- **Pull (agentless):** the server polls network devices (routers, switches, OLTs, UPS, printers) over SNMP v2c or v3.
- **Push (agent):** a small agent on Linux hosts sends CPU, memory and disk values to the server over HTTPS, with a token.

Both feed one `/metrics` endpoint in Prometheus format, so Prometheus and Grafana work without changes.

## 2. Why hybrid

| Case | Pull (SNMP) | Push (agent) |
|---|---|---|
| Router, switch, OLT with no install rights | yes | no |
| Linux server behind NAT or a firewall | no (server cannot reach it) | yes (host connects out) |
| Interface traffic counters | yes, standard MIB | not needed |
| Process-level or custom data | limited | yes |

## 3. Design decisions

- **Python 3 standard library only.** No pip dependencies, so install is simple on Debian, RHEL and Alpine.
- **SNMP through the net-snmp CLI** (`snmpget`, `snmpwalk`). It is mature, supports v3, and is packaged on every distro. Output is parsed in one module, so a native library can replace it later.
- **Config in TOML** (`tomllib`, stdlib since Python 3.11).
- **Collector runs in the background.** `/metrics` serves the last results, so a slow device never blocks a Prometheus scrape.
- **Failures are data.** A failed target gives `snmpeye_up{target="x"} 0`, not a crash.
- **Secrets from environment variables** (for example `community_env`), not written in the config file.
- **Agent token** is compared with a constant-time check.

## 4. Phases (in order)

| Phase | Scope | Status |
|---|---|---|
| 0 | Repo, LICENSE (GPL-3.0), README, CHANGELOG, plan | done |
| 1 | SNMP wrapper, TOML config, background collector, `/metrics`, CLI `check` and `serve` | done |
| 2 | Push agent (`agent` command) and `/api/ingest` with token auth | done |
| 3 | Tests (fake `snmpget`/`snmpwalk`), GitHub Actions CI | done |
| 4 | Threshold alerts: webhook, Slack, Telegram, email | done |
| 5 | Web UI: English and Bangla, time zones, alerts panel | done |
| 6 | Docker image, `docker-compose` with Prometheus and Grafana | image built and tested on Python 3.14; the full compose stack is not tested yet |
| 7 | `.deb` package (built and tested); `.rpm` config (not built here) | `.deb` done, `.rpm` pending |
| 8 | Setup wizard, device database (SQLite or MariaDB), roles, audit log | done |
| 9 | Discovery, inventory and CSV, graph presets, LLDP map, alert hold and escalation | done |
| 10 | SLA report, alert schedules, graph template editor, SNMP traps, more maps, in-process SNMP | in progress |

## 5. Risks and limits (v0.1)

- Only SNMP GET and WALK are used. Traps are not received yet.
- Agent state is kept in memory. A server restart clears agent data until the next push. Persistence (SQLite) is planned.
- Real SNMP devices were not tested in v0.1. Tests use a fake `snmpget`. Tests against real `snmpd` need a host where it can be installed.
- The agent sends data over HTTP inside the LAN, or HTTPS in production. TLS is the reverse proxy's job (nginx) in v0.1.

## 6. Test plan

- Unit tests: config parsing, OID scaling, Prometheus text output, token check, agent payload.
- Fake-tool tests: `snmpget` and `snmpwalk` replaced by scripts in a temp PATH, covering success, timeout and bad output.
- Later: integration test against `snmpd` in CI (Docker service).
