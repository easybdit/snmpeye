# Changelog

All notable changes are listed here. The format follows Keep a Changelog.

## [Unreleased]

## [0.1.0] - 2026-12-27

### Added
- SNMP v2c and v3 polling through the net-snmp tools (`snmpget`, `snmpwalk`), with walk support.
- TOML configuration. Secrets come from environment variables.
- Background collector, so scrapes never wait for devices.
- Prometheus `/metrics`, with `snmpeye_up` and last poll age per target.
- Push agent for Linux hosts (load, memory, disk) with bearer-token auth and payload validation.
- Threshold alerts with state-change notifications: webhook, Slack, Telegram and email (SMTP, STARTTLS).
- JSON API: `/api/v1/targets`, `/api/v1/agents`, `/api/v1/alerts`.
- Static UI in `ui/`: English and Bangla, language picker, local time zones, alerts panel.
- Docker image and `docker-compose.yml` with Prometheus and Grafana, provisioned datasource and dashboard.
- Debian package built with `scripts/build-deb.sh`, with systemd units and a generic default config.
- `nfpm` configuration for an RPM package (not yet tested on Fedora or RHEL).
- Production deployment files for one host (systemd, nginx, install script).
- 32 tests, CI on Python 3.11 to 3.13.

### Not yet
- Persistent storage (agent data is kept in memory until the next push).
- SNMP traps.
- Real-device testing in CI.
