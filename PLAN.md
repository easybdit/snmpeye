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
- **SNMP v1 and v2c are built in** (`ber.py`, `snmp_native.py`). SNMPv3 goes through the net-snmp CLI, because its encryption is not in the Python standard library.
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
| 6 | Docker image, `docker-compose` with Prometheus and Grafana | done, the full stack was started and checked |
| 7 | `.deb` package (built and tested); `.rpm` package | done, `.rpm` installed and started on Fedora |
| 8 | Setup wizard, device database (SQLite or MariaDB), roles, audit log | done |
| 9 | Discovery, inventory and CSV, graph presets, LLDP map, alert hold and escalation | done |
| 10 | SLA report, alert schedules, maintenance, graph template editor, SNMP traps, map editing, built-in SNMP client | done |

## 5. Risks and limits (v0.1)

- Only reading is supported (get and walk), plus receiving v1 and v2c traps. SNMPv3 traps are not received.
- Agent state is kept in memory. A server restart clears agent data until the next push. Persistence (SQLite) is planned.
- Tested with a real net-snmp `snmpd`. Routers, switches and OLTs from other vendors are not tested yet.
- The agent sends data over HTTP inside the LAN, or HTTPS in production. TLS is the reverse proxy's job (nginx) in v0.1.

## 6. Test plan

- Unit tests: config parsing, OID scaling, Prometheus text output, token check, agent payload.
- Fake-tool tests: `snmpget` and `snmpwalk` replaced by scripts in a temp PATH, covering success, timeout and bad output.
- The built-in client is tested against a small agent in `tests/test_snmp_native.py` that speaks real SNMP packets.
- Later: integration test against `snmpd` in CI.
