# Changelog

All notable changes are listed here. The format follows Keep a Changelog.

## [Unreleased]

### Added
- Audit log: every admin change, discovery scan, device test and sign-in (success, failure, sign-out, password reset) is recorded with who, when and from which address. Passwords, tokens and communities are never recorded. Admins see it on the Devices page or at `GET /api/v1/audit`.
- Graph presets: built-in presets (interface traffic, interface errors, uptime, host resources) and admin-defined custom presets. The device page has a preset selector. API: `GET/POST /api/v1/presets`, `DELETE /api/v1/presets/<name>`.
- Inventory: per-device state, interface count, CPU and availability, with a CSV download (`/api/v1/reports/devices.csv`). Formula-safe, no community in the output.
- Device availability (uptime) from the in-memory history, shown on each device page.
- Discovery allowed networks: `[server] discovery_networks = ["192.0.2.0/24"]` refuses scans outside them.
- Alert hold time (`hold = N`): a rule fires only after N consecutive matches.
- Alert escalation (`escalate_after`, `escalate_to`): one extra event per firing episode, sent only to the named notifiers.
- Network topology map: LLDP neighbours are walked every 5 minutes in the background and drawn as an SVG map on the overview. API: `GET /api/v1/topology`.
- Browser end-to-end test is in `tests/browser/` (optional, needs Node.js).
- Admin and viewer roles. A viewer can look at devices, graphs, alerts, inventory and reports, but cannot change anything or start discovery. Admins manage accounts on the Devices page (Users panel) or through `/api/v1/users`.
- Sign-in takes a username (`admin` for the main account). Design: `docs/design-roles.md`.
- Network discovery: an admin scans a CIDR or start-end range (at most 1024 addresses) with up to 10 SNMP communities. The scan needs a confirmation tick, and nothing is added until you click Add. API: `POST /api/v1/discovery`, `GET /api/v1/discovery/<id>`. Vendors are named from sysObjectID. Communities are not stored or returned. A responsible-use policy is in `docs/responsible-use.md`.
- MariaDB and MySQL support for the device database (optional, `pip install "snmpeye[mysql]"`). Set `database = "env:SNMPEYE_DATABASE_URL"`. SQLite stays the default and existing SQLite data is unchanged.

### Changed
- The web UI is rewritten in Vue 3 with Tailwind CSS. The source is in `webui/`, and the built files in `ui/` are served by the server. Users need no Node.js; only developers who change the UI run the build.

### Security
- Docker image: pip is upgraded in the base image, which clears five published pip advisories (Grype scan, 2026-12-27).
- Docker image: 17 Debian 13 base-package CVEs are still open (util-linux, systemd, glibc, ncurses, perl, sqlite, net-snmp, and others). Debian has not shipped fixes for them to this image yet, so Trivy, Grype and debsecan all report them. The only net-snmp entry, CVE-2026-89147, is an snmpd (agent) denial of service; the image contains the client tools only. The image is rebuilt and rescanned after each Debian security update.
- Python: no open advisory for any installed Python package, and none in the SNMPeye code (standard library only). The base image moved from Python 3.12 to 3.13 (the 3.12 interpreter had Medium and Low CVEs with fixes only in 3.13 and later). The optional PyMySQL extra is not in the image.

### Known issues
- `snmpeye init` writes `listen_host = "127.0.0.1"`. Inside a container that is unreachable from the host, so use `0.0.0.0` in the config for `docker run` (the compose file already does this).

### Fixed
- Graphs with only a few points (a new agent or device) show every value as a dot and the latest value, so the data is visible at once.

### Added
- Host agents managed in the UI: create an agent (token shown once, stored only as a hash), list, remove. API: `GET/POST /api/v1/registered-agents`, `DELETE /api/v1/registered-agents/<name>`. Config-file agents keep working.
- Metric templates in the database: save a metric set once, use it as a device profile. API: `GET/POST /api/v1/templates`, `DELETE /api/v1/templates/<name>` (refused while a device uses it).
- Admin password recovery: a recovery code is shown once at setup; "Forgot password?" on the sign-in box resets the password with it. The code is single-use and replaced after each reset.
- `snmpeye reset-admin -c <config>`: set a new admin password from the server terminal.
- A password change ends every existing sign-in.
- Setup wizard polish: three-step progress, responsive layout, password generator (20 characters from the browser's secure random source, shown once with copy), show-password option, 12-character minimum.
- Fixed: the wizard skipped its welcome step when the database was already working, and the setup state now loads before any other data.
- First-run setup wizard in the UI: check the database, create the admin password in the browser (stored only as a PBKDF2-SHA256 hash), then add the first device.
- Admin sign-in with a session cookie (HttpOnly, SameSite=Strict, 12 h). Changes need the session and the `X-Requested-With` header, or the admin token for scripts. Failed sign-ins are rate limited (5 per 5 minutes per address).
- Device database (SQLite, standard library). Devices added in the UI or API are stored in `[server] database`, and polled with the config-file devices. Stored with mode 0600.
- Device API: `GET/POST /api/v1/devices`, `GET/PUT/DELETE /api/v1/devices/<name>`, `POST /api/v1/devices/<name>/test`. Changes need the admin token (`SNMPEYE_ADMIN_TOKEN`). The community is never returned.
- Devices page in the UI: add, edit, enable or disable, test, delete.
- System check card on the overview (database, admin token, polling, agents) from `/api/v1/status`.
- Step-by-step guide for new users: `docs/how-to-setup.md`.
- Interactive web UI: overview with search and an "only down" filter, a page for each device and host with graphs and 1 h / 6 h / 24 h ranges, latest values, and a modern light and dark design. Charts are plain SVG, with no external libraries.
- Built-in history (in memory) for graphs, with `/api/v1/history`, `/api/v1/series` and `/api/v1/status`. Configurable with `history_points`.
- The server serves the UI itself (`serve_ui`), so local use needs only one command.
- Device profiles `standard-router` and `linux-snmpd` (standard OIDs only) and `snmpeye profiles` command.

### Documentation
- Full documentation in `docs/`: getting started, configuration, SNMP devices, host agent, alerts, metrics, HTTP API, troubleshooting and development.

### Security
- Production nginx: HTTPS only with HTTP redirect, TLS 1.2 and 1.3, HSTS, CSP, `X-Frame-Options: DENY`, `nosniff`, strict referrer, COOP/CORP, `server_tokens off`.
- Login (bcrypt basic auth) for the whole site and `/metrics`. Agents keep their own token on `/api/ingest`.
- Per-IP rate limits for the site and for agent pushes. Hidden files are never served.
- Bootstrap step: the login is never sent over plain HTTP. The certificate is requested before HTTPS is enabled.
- API and metrics responses use `Cache-Control: no-store`; all responses carry basic security headers.
- fail2ban filter and jail for failed logins (regex tested with fail2ban-regex).
- Production checklist in `deploy/README.md`.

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
