# Development

## Layout

    snmpeye/
      snmp.py        get and walk; uses snmp_native.py, or the net-snmp tools for v3
      snmp_native.py built-in SNMP v1 and v2c client
      ber.py         packet encoding for the client and the trap receiver
      traps.py       SNMP trap receiver
      sla.py         availability report
      maintenance.py maintenance windows
      map_layout.py  saved positions and links of the map
      config.py      TOML loading and validation
      collector.py   background polling, Sample and TargetResult types
      exporter.py    Prometheus text output
      alerts.py      rules, state changes, notifiers
      server.py      HTTP server: /metrics, /api/..., /api/ingest
      agent.py       host agent (reads /proc, pushes to the server)
      cli.py         command line: check, serve, agent
    webui/           UI source (Vue 3 + Tailwind, built with Node.js)
    ui/              generated UI build served by the server (see ui/README.md)
    tests/           unit and HTTP tests (standard library unittest)
    deploy/          production files for one server
    docker/          container config, Prometheus and Grafana provisioning
    packaging/       Debian and RPM packaging
    scripts/         build-deb.sh, build-rpm.sh

The server code uses only the Python standard library. Please keep it that way unless there is a strong reason to change it.

## Run the tests

    python3 -m unittest discover -s tests -v

The tests bring a small SNMP agent, and replace `snmpget` and `snmpwalk` with scripts, so no device is needed. The HTTP tests start a real server on a free port.

## Adding a metric from a device

Nothing in the code changes. Add a `[[target.metric]]` block to the config. See [SNMP devices](snmp-devices.md).

Adding a metric the agent sends:

1. Add the value to `agent.collect()` in `snmpeye/agent.py`.
2. Add a test for it in `tests/test_snmpeye.py`.
3. Document it in [Metrics](metrics.md).

## Adding an alert notifier

1. Add a class with a `send(event)` method in `snmpeye/alerts.py`. Use `_post_json` for HTTP services.
2. Add a branch to `build_notifier()`. Read secrets with `secret("key")` so they come from the environment.
3. Add tests in `tests/test_alerts.py`.
4. Document it in [Alerts](alerts.md).

## Adding a language to the UI

See [ui/README.md](../ui/README.md#adding-a-language). The tests check that every key exists in every language.

## Build the UI

The UI source is in `webui/` (Vue 3 and Tailwind CSS). The build writes to `ui/`, which the server serves. Users do not need Node.js; only developers who change the UI do.

    cd webui && npm install && npm run build

Commit the regenerated files in `ui/` together with the source change. Then run the Python tests, which check the translation keys and that `ui/index.html` only points at files that exist:

    PYTHONPATH=. python3 -m unittest discover -s tests

For a live development server with hot reload, run `npm run dev` in `webui/`.

Playwright is optional. Use it only for browser checks of the built page, such as a headless run that opens each page and looks for console errors. The unit tests do not need a browser.

## Before you open a pull request

- The tests pass.
- `CHANGELOG.md` has a line under "Unreleased".
- Docs are updated for any setting or endpoint you change.
- No secrets, real IP addresses or customer data are in the commit.

See [CONTRIBUTING.md](../CONTRIBUTING.md).

## Packaging

    scripts/build-deb.sh          # dist/snmpeye_<version>_all.deb
    docker compose build          # image snmpeye:<version>

The RPM build uses `packaging/nfpm.yaml` with nfpm. It has not been tested on Fedora or RHEL yet.
