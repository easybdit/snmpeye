# Getting started

This guide takes you from nothing to a first working device in about 15 minutes.

## What you need

- A Linux machine that will run SNMPeye (any distribution with Python 3.11 or newer), or Docker.
- The net-snmp client tools: `snmpget` and `snmpwalk`. Debian and Ubuntu package: `snmp`. Fedora and RHEL package: `net-snmp-utils`.
- One SNMP-enabled device to try (a router, switch or server with `snmpd`).

## 1. Install

Choose one method. Details are in the [README](../README.md#install).

- **Docker:** `docker compose up -d`
- **Debian or Ubuntu:** `scripts/build-deb.sh`, then `sudo apt install ./dist/snmpeye_*.deb`
- **Source:** clone the repository and use `python3 -m snmpeye` directly

## 2. Check that SNMP works

Before you configure anything, test the device by hand:

    snmpget -v2c -c YOUR_COMMUNITY 192.0.2.1 1.3.6.1.2.1.1.1.0

You should see the device description. If you do not, fix SNMP on the device first (see [SNMP devices](snmp-devices.md)).

## 3. Write a configuration

Copy the example and edit it:

    cp examples/snmpeye.toml snmpeye.toml

Set the community in an environment variable, not in the file:

    export SNMPEYE_COMMUNITY_CORE='YOUR_COMMUNITY'

Edit the `[[target]]` block so that `host` is your device's address.

## 4. Test one poll

    python3 -m snmpeye check -c snmpeye.toml

Output for each target is `[ok]` with the samples, or `[down]` with the error. The command exits with `1` if a target is down, so it can be used in scripts.

## 5. Run the server

    python3 -m snmpeye serve -c snmpeye.toml

The server listens on `127.0.0.1:9810` by default. Check it in another terminal:

    curl http://127.0.0.1:9810/healthz            # ok
    curl http://127.0.0.1:9810/metrics            # Prometheus text
    curl http://127.0.0.1:9810/api/v1/targets     # JSON

## 6. Open the UI

Serve the `ui/` folder with any web server, for example:

    cd ui && python3 -m http.server 8080

Open http://localhost:8080. The page shows devices, hosts and alerts. Click a device or host name to see its graphs and choose the time range (1 hour, 6 hours or 24 hours).

The server also serves the UI itself, so with `python3 -m snmpeye serve` you can simply open **http://127.0.0.1:9810/**.

## 7. Add a host (optional)

See [Host agent](agent.md) to send CPU, memory and disk values from a Linux host.

## Next steps

- Add more devices and metrics: [Configuration](configuration.md) and [SNMP devices](snmp-devices.md).
- Get notified when something breaks: [Alerts](alerts.md).
- Show graphs in Grafana: [Metrics](metrics.md).
- Put it on the internet safely: [Production deployment](../deploy/README.md).
