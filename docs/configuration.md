# Configuration reference

SNMPeye reads one TOML file, passed with `-c`. Secrets are never written in this file. Each secret is read from an environment variable whose name you set in the file.

The file has these sections:

| Section | Repeats? | Purpose |
|---|---|---|
| `[server]` | no | HTTP address, poll interval, worker count |
| `[[agent]]` | yes | One entry per Linux host that pushes metrics |
| `[[target]]` | yes | One entry per SNMP device (may use a `profile`) |
| `[[target.metric]]` | yes, inside a target | One entry per OID to read |
| `[[alert]]` | yes | Alert rules |
| `[[notifier]]` | yes | Where alert messages go |

## `[server]`

| Key | Default | Meaning |
|---|---|---|
| `listen_host` | `127.0.0.1` | Address to listen on. Use `0.0.0.0` only inside a container or behind a firewall. |
| `listen_port` | `9810` | Port for `/metrics`, `/api/...` and `/healthz`. |
| `interval` | `60` | Seconds between SNMP polls and alert checks. Minimum 5. |
| `workers` | `8` | Devices polled in parallel. |
| `database` | empty | Where devices, the admin password hash, agents and templates are stored. A file path (SQLite), `env:NAME` (a MariaDB URL read from that environment variable) or a `mysql://` URL. See [Database](database.md). |
| `history_points` | `360` | Values kept per series for the built-in graphs. 360 at a 60 s interval is 6 hours. |
| `require_login` | `false` | `true`: the web UI opens with a sign-in page, and the API refuses reads without a sign-in or the admin token. `/healthz` and `/metrics` stay open, so protect `/metrics` in the web server. Needs `database`. Use `true` on every server that others can reach. |
| `admin_token_env` | `SNMPEYE_ADMIN_TOKEN` | Name of the environment variable that holds an optional admin token for scripts and the API. The web UI uses the admin password instead. |
| `serve_ui` | `true` | Serve the web UI at `/`. Set `false` when another web server serves it. |
| `trap_listen` | empty (off) | Address and port for SNMP traps, for example `0.0.0.0:1162`. Needs `database`. See [SNMP traps](traps.md). |
| `trap_community_env` | | Variable holding the community that traps must carry. Empty: any community. |
| `trap_accept_unknown` | `false` | Keep traps from addresses that are not known devices. |
| `trap_notify` | `[]` | Trap names or OIDs that send a notification, for example `["linkDown"]`. |
| `ui_dir` | auto | Folder with the UI files. Empty means: the `ui/` folder of a source checkout, or `/usr/share/snmpeye/ui` for the package. |

## `[[agent]]`

One entry for each host that will push metrics.

| Key | Required | Meaning |
|---|---|---|
| `name` | yes | Host name. It becomes the `host` label. Must be unique. |
| `token_env` | one of these | Name of the environment variable that holds the token. Recommended. |
| `token` | one of these | The token written in the file. Avoid this in production. |

An agent's token must match its `name`. A token for `web-1` cannot send data as `db-1`.

## `[[target]]`

One entry for each SNMP device.

| Key | Default | Meaning |
|---|---|---|
| `name` | required | Device name. It becomes the `target` label. Must be unique. |
| `host` | required | IP address or host name. |
| `version` | `2c` | `1`, `2c` or `3`. |
| `port` | `161` | UDP port. |
| `timeout` | `2.0` | Seconds to wait for one answer. |
| `retries` | `1` | Retries after a timeout. |
| `community_env` | | v1 and v2c: name of the variable holding the community. |
| `community` | `public` | v1 and v2c: the community written in the file. Avoid in production. |
| `profile` | | Name of a ready-made metric set, for example `standard-router`. See [Device profiles](profiles.md). Its metrics come before your own `[[target.metric]]` blocks. |
| `user` | | v3: SNMP user name. |
| `auth_protocol` | `SHA` | v3: `MD5` or `SHA`. Other values are passed to net-snmp as they are. |
| `auth_pass_env` | | v3: variable holding the authentication password. |
| `priv_protocol` | `AES` | v3: privacy protocol, for example `AES` or `DES`. |
| `priv_pass_env` | | v3: variable holding the privacy password. |

For v3, leave out the privacy password to use authentication only. Leave out both passwords to use no security (not recommended).

## `[[target.metric]]`

One entry per value to read. Put these under a `[[target]]`.

| Key | Default | Meaning |
|---|---|---|
| `name` | required | Metric name. It becomes `snmpeye_<name>`. Letters, digits and `_` only. |
| `oid` | required | Numeric OID, for example `1.3.6.1.2.1.1.3.0`. A leading dot is removed. |
| `type` | `gauge` | `gauge` for values that go up and down. `counter` for values that only increase. |
| `scale` | `1.0` | Multiply the raw value by this. Example: TimeTicks use `0.01` to get seconds. |
| `walk` | `false` | `true` reads every row under the OID, one sample per row. |
| `label` | `index` | Label name for the walk rows, for example `ifIndex`. Rows labelled `ifIndex` get their interface names automatically. |
| `label_oid` | | A column with the text for the label, for example a sensor name. Empty: the row index. |
| `where_oid`, `where` | | Keep only the rows whose value in this column equals `where`. |

Example:

    [[target.metric]]
    name = "if_in_octets"
    oid = "1.3.6.1.2.1.2.2.1.10"
    type = "counter"
    walk = true
    label = "ifIndex"

## `[[alert]]`

| Key | Required | Meaning |
|---|---|---|
| `name` | yes | Rule name, shown in notifications. |
| `metric` | yes | `up` for "device answers", or a metric name such as `host_load1`. |
| `op` | yes | `>`, `>=`, `<`, `<=`, `==` or `!=`. |
| `threshold` | yes | Number to compare with. |
| `target` | no | Only this device or host. Empty means all. |
| `severity` | no | `info`, `warning` (default) or `critical`. |
| `description` | no | Text sent with the notification. |

See [Alerts](alerts.md) for examples.

## `[[notifier]]`

| `type` | Keys |
|---|---|
| `webhook` | `url_env`: variable holding the URL. Sends JSON. |
| `slack` | `url_env`: variable holding a Slack-compatible incoming webhook URL. |
| `telegram` | `token_env`: bot token variable. `chat_id`: the chat to send to. |
| `email` | `smtp_host`, `smtp_port` (default 587), `from`, `to` (list), `username`, `password_env`, `starttls` (default true). |

## Environment variables

SNMPeye reads secrets only from the environment. Set them in your service manager, in a `.env` file for Docker, or in `/etc/snmpeye/env` for the Debian package.

    SNMPEYE_COMMUNITY_CORE=your-community
    SNMPEYE_AGENT_TOKEN=a-long-random-token
    SNMPEYE_SLACK_URL=https://hooks.slack.com/services/...

A missing variable stops the server at startup. The error message names the variable.

## A complete example

See [examples/snmpeye.toml](../examples/snmpeye.toml) for a working file and [docker/snmpeye.toml](../docker/snmpeye.toml) for the container version.
