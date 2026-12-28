# Metrics

SNMPeye exposes everything at `/metrics` in the Prometheus text format. Prometheus scrapes it, and Grafana reads from Prometheus.

## Built-in metrics

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `snmpeye_up` | gauge | `target` | `1` if the last poll succeeded, `0` if not. |
| `snmpeye_last_poll_age_seconds` | gauge | `target` | Seconds since the last poll. `-1` if there was none yet. |

## Your SNMP metrics

Each `[[target.metric]]` becomes `snmpeye_<name>`. Labels are:

- `target`: the device name
- interface names are in `snmpeye_if_info{target, ifIndex, ifName} 1`; join on `target` and `ifIndex`
- the walk label, for example `ifIndex` or `cpu`, when `walk = true`

Example output:

    snmpeye_sys_uptime_seconds{target="core-router"} 123456.78
    snmpeye_if_in_octets{target="core-router",ifIndex="1"} 9876543210

## Agent metrics

| Metric | Type | Labels |
|---|---|---|
| `snmpeye_host_load1`, `_load5`, `_load15` | gauge | `host` |
| `snmpeye_host_memory_total_bytes` | gauge | `host` |
| `snmpeye_host_memory_available_bytes` | gauge | `host` |
| `snmpeye_host_disk_total_bytes` | gauge | `host` |
| `snmpeye_host_disk_used_bytes` | gauge | `host` |
| `snmpeye_host_disk_available_bytes` | gauge | `host` |

All agent values are exported as `gauge`.

## Prometheus configuration

    scrape_configs:
      - job_name: snmpeye
        metrics_path: /metrics
        static_configs:
          - targets: ["snmpeye.example.com:443"]
        scheme: https
        basic_auth:
          username: prometheus
          password_file: /etc/prometheus/snmpeye-password

If SNMPeye and Prometheus run on the same Docker network, scrape `snmpeye:9810` directly instead and skip the login.

## Example queries

Devices that are down:

    count(snmpeye_up == 0)

Traffic in bits per second per interface:

    rate(snmpeye_if_in_octets[5m]) * 8

Memory in use as a percentage on each host:

    100 * (1 - snmpeye_host_memory_available_bytes / snmpeye_host_memory_total_bytes)

Disk use as a percentage:

    100 * snmpeye_host_disk_used_bytes / snmpeye_host_disk_total_bytes

How old the last poll is (alert when above 5 minutes):

    snmpeye_last_poll_age_seconds > 300

## Grafana

The Docker bundle includes a provisioned Prometheus data source and the dashboard `docker/grafana/dashboards/snmpeye-overview.json`. Import it manually into any other Grafana with **Dashboards → New → Import**.

## Cardinality

Every interface and CPU is one time series. A device with 500 interfaces creates 500 series per interface metric. Keep walks to the rows you need.
