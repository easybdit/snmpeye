# Changelog

All notable changes are listed here. The format follows Keep a Changelog.

## [0.1.0] - unreleased

### Added
- SNMP v2c and v3 polling through the net-snmp tools (`snmpget`, `snmpwalk`).
- TOML configuration with secrets read from environment variables.
- Background collector that keeps the last results, so scrapes never block on devices.
- Prometheus `/metrics` endpoint, with `snmpeye_up` and last poll age per target.
- Push agent for Linux hosts (load, memory, disk) with bearer token auth.
- `/api/ingest` for agents with payload validation and a 64 KB size limit.
- JSON API: `/api/v1/targets` and `/api/v1/agents`.
- Separate static UI in `ui/` that uses only the JSON API.
- Unit tests with a fake `snmpget` and `snmpwalk`.
- CLI commands: `check`, `serve`, `agent`.
