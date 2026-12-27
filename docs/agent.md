# Host agent

The agent runs on a Linux host and sends its own values to SNMPeye over HTTPS. Use it for servers that you cannot or do not want to poll with SNMP, and for hosts behind NAT or a firewall, because the host connects out to the server.

## What it sends

| Metric | Meaning |
|---|---|
| `load1`, `load5`, `load15` | Load averages from `/proc/loadavg`. |
| `memory_total_bytes` | Total memory. |
| `memory_available_bytes` | Memory the system can use without swapping. |
| `disk_total_bytes`, `disk_used_bytes`, `disk_available_bytes` | Usage of the root file system `/`. |

Each value appears in `/metrics` as `snmpeye_host_<name>{host="<name>"}`.

## 1. Add the host to the server

In the server's `snmpeye.toml`:

    [[agent]]
    name = "web-1"
    token_env = "SNMPEYE_TOKEN_WEB1"

On the server, set the token (generate a new one per host):

    openssl rand -hex 32

## 2. Run the agent on the host

Once, to test:

    export SNMPEYE_AGENT_TOKEN='the-token-for-web-1'
    python3 -m snmpeye agent --server https://monitor.example.com --once

The output should say `sent metrics`. If it does not, see [Troubleshooting](troubleshooting.md#agent).

Run it all the time with systemd. Use the unit from `deploy/snmpeye-agent.service` or this minimal one:

    [Unit]
    Description=SNMPeye agent
    After=network-online.target
    Wants=network-online.target

    [Service]
    User=snmpeye
    EnvironmentFile=/etc/snmpeye/agent.env
    ExecStart=/usr/bin/python3 -m snmpeye agent --server https://monitor.example.com --interval 60
    Restart=on-failure

    [Install]
    WantedBy=multi-user.target

`/etc/snmpeye/agent.env` contains `SNMPEYE_AGENT_TOKEN=...` and is readable only by the service user (`chmod 0640`).

## Options

| Option | Default | Meaning |
|---|---|---|
| `--server` | required | Base URL of the server. Use HTTPS in production. |
| `--token-env` | `SNMPEYE_AGENT_TOKEN` | Name of the variable that holds the token. |
| `--interval` | `60` | Seconds between pushes. |
| `--once` | off | Send one sample and exit. |

## Staleness

If an agent does not send for longer than the larger of 300 seconds and five intervals, its values are no longer exported and the host shows as "stale" in the UI. An alert on `host_load1` stays firing until the host sends again.

## Security

- Each host has its own token. Rotating one host's token does not affect the others.
- The agent sends only the metrics above. It does not read files or run commands beyond `/proc` and `statvfs`.
- The server checks the payload: names must be simple, values must be finite numbers, and at most 100 values are accepted per push.
