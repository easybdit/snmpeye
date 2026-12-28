# HTTP API

SNMPeye serves a small HTTP API. The UI uses the same endpoints, so anything the UI shows is available here.

Base URL: the address in `[server]`, for example `http://127.0.0.1:9810`. In production it is `https://your-domain`, with `require_login = true` (see [Production deployment](../deploy/README.md)).

All responses are UTF-8. JSON responses use `Content-Type: application/json`, and `/api/...` and `/metrics` send `Cache-Control: no-store`.

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/healthz` | none | Liveness check. Returns `ok`. |
| GET | `/metrics` | web server login in production | Prometheus text format. |
| GET | `/api/v1/targets` | sign-in with `require_login` | SNMP devices and their last poll. |
| GET | `/api/v1/agents` | sign-in with `require_login` | Hosts that pushed metrics. |
| GET | `/api/v1/alerts` | sign-in with `require_login` | Active alerts and recent events. |
| GET | `/api/v1/history` | sign-in with `require_login` | Recent values for graphs (`metric`, `since`, label filters). |
| GET | `/api/v1/series` | sign-in with `require_login` | Every series the history holds. |
| GET | `/api/v1/sla?days=30&goal=99.9` | sign-in with `require_login` | Availability per device against a goal. `/api/v1/reports/sla.csv` gives the same as CSV. |
| GET | `/api/v1/traps?limit=100&device=NAME` | sign-in with `require_login` | Received SNMP traps, newest first, and the receiver's counters. |
| GET | `/api/v1/status` | sign-in with `require_login` | Version, target count and history statistics. |
| POST | `/api/ingest` | agent token | Push host metrics from an agent. |

Any other path returns `404 not found`.

## GET /healthz

    200 OK
    ok

## GET /api/v1/targets

    [
      {
        "name": "core-router",
        "up": true,
        "error": "",
        "checked_at": 1798355939,
        "samples": [
          {"metric": "sys_uptime_seconds", "labels": {}, "value": 123.45},
          {"metric": "if_in_octets", "labels": {"ifIndex": "1"}, "value": 100.0}
        ]
      },
      {
        "name": "edge-switch",
        "up": false,
        "error": "Timeout: No Response from 192.0.2.2",
        "checked_at": 1798355939,
        "samples": []
      }
    ]

| Field | Meaning |
|---|---|
| `checked_at` | Unix time (seconds, UTC) of the last poll. `0` if never polled. |
| `error` | Empty when `up` is `true`. |

## GET /api/v1/agents

    [
      {
        "host": "web-1",
        "last_seen": 1798355940,
        "stale": false,
        "metrics": {
          "load1": 0.42,
          "memory_total_bytes": 8589934592,
          "memory_available_bytes": 4294967296
        }
      }
    ]

`stale` is `true` when the host has not sent for longer than the staleness limit (see [Host agent](agent.md#staleness)).

## GET /api/v1/alerts

    {
      "active": [
        {"rule": "device-down", "labels": {"target": "edge-switch"}}
      ],
      "history": [
        {
          "rule": "device-down",
          "state": "firing",
          "severity": "critical",
          "labels": {"target": "edge-switch"},
          "value": 0.0,
          "description": "An SNMP device stopped answering.",
          "timestamp": 1798355939,
          "title": "[FIRING] device-down (critical) on target=edge-switch: value 0"
        }
      ]
    }

`history` is newest first and keeps the last 200 events.

## GET /api/v1/history

Recent values for one metric. Any parameter other than `metric` and `since` is a label filter.

    GET /api/v1/history?metric=if_in_octets&target=core-router&since=3600

| Parameter | Default | Meaning |
|---|---|---|
| `metric` | required | Metric name, without the `snmpeye_` prefix. Agent values use `host_<name>`. |
| `since` | `3600` | Seconds back from now. Clamped to 60 s .. 7 days. |
| any other | | Label filter, for example `target=core-router` or `ifIndex=1`. |

    {
      "metric": "if_in_octets",
      "since": 3600,
      "series": [
        {"labels": {"target": "core-router", "ifIndex": "1"}, "points": [[1798355000.0, 9876.0], [1798355060.0, 9950.0]]}
      ]
    }

Each point is `[unix_time, value]`. History is kept in memory, `history_points` values per series (see [Configuration](configuration.md#server)). For longer periods use Prometheus.

## GET /api/v1/series

    [{"metric": "up", "labels": {"target": "core-router"}}, ...]

## GET /api/v1/status

    {"version": "0.1.0", "targets": 1, "ui": true,
     "history": {"series": 12, "dropped_series": 0, "max_points": 360, "max_series": 20000}}

## POST /api/ingest

Send one sample from an agent.

    curl -X POST https://monitor.example.com/api/ingest \
      -H "Authorization: Bearer $SNMPEYE_AGENT_TOKEN" \
      -H "Content-Type: application/json" \
      -d '{"ts": 1798355940, "metrics": {"load1": 0.42, "memory_total_bytes": 8589934592}}'

Rules:

- The `Authorization` header must be `Bearer <token>`. The token identifies the host. The `host` name is not sent in the body, so one host cannot send data for another.
- The body must be JSON with a `metrics` object. Names start with a letter or `_`, then letters, digits or `_`, up to 64 characters in total. Values must be finite numbers. Booleans and strings are refused.
- At most 100 metrics per request and at most 64 KB per body.

| Status | Meaning |
|---|---|
| `200 ok` | Stored. |
| `400` | Invalid JSON, bad name, bad value, or too many metrics. The message says which. |
| `401 unauthorized` | Missing or wrong token. |
| `413` | Body larger than 64 KB. |

## Using the API from scripts

Read the targets and fail if any is down:

    curl -fsS https://monitor.example.com/api/v1/targets -H "Authorization: Bearer $SNMPEYE_ADMIN_TOKEN" \
      | python3 -c 'import sys,json; t=json.load(sys.stdin); sys.exit(1 if any(not x["up"] for x in t) else 0)'

The header is needed when `require_login` is on.

---

## Setup, sign-in and recovery

The web UI uses these. Scripts normally do not need them.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/setup` | `{"needs_setup": bool, "database": bool, "signed_in": bool}` |
| POST | `/api/v1/setup` | First run only: `{"password", "confirm"}`. Returns the recovery code once. Sets the session cookie. |
| POST | `/api/v1/login` | `{"password"}`. Sets the session cookie (HttpOnly, SameSite=Strict, 12 h). Five failures in five minutes block the address for five minutes. |
| POST | `/api/v1/logout` | Ends the session. |
| POST | `/api/v1/recover` | `{"code", "password", "confirm"}`. Resets the password with the recovery code. Ends every session and returns a new recovery code. |

Passwords need at least 12 characters. A password change ends all earlier sessions.

Writes made by a browser session must send `X-Requested-With: snmpeye`. Scripts can use `Authorization: Bearer <SNMPEYE_ADMIN_TOKEN>` instead.

## Devices (write endpoints need admin access)

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/devices` | Add a device. Body: `name`, `host`, `community`, `profile` (built-in or template name), `port`, `version` (`1` or `2c`), `timeout`, `retries`, `enabled`. |
| PUT | `/api/v1/devices/<name>` | Change fields. Leave `community` out to keep the current one. |
| DELETE | `/api/v1/devices/<name>` | Delete. Returns 204. |
| POST | `/api/v1/devices/<name>/test` | Poll now. Returns `up`, `error`, `samples` and the first values. |

The community is never returned. A `GET` shows `"community": "set"` instead.

## Host agents (created in the UI or API)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/registered-agents` | Names and creation times. No tokens. |
| POST | `/api/v1/registered-agents` | Body `{"name"}`. Returns `{"name", "token"}`. **The token is shown only once.** |
| DELETE | `/api/v1/registered-agents/<name>` | Removes the agent. Its token stops working at once. |

Agents from the config file keep working as before.

## Metric templates (saved metric sets)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/templates` | Saved templates with their metrics. |
| POST | `/api/v1/templates` | Body `{"name", "description", "metrics": [...]}`. Metric fields are the same as `[[target.metric]]`. |
| DELETE | `/api/v1/templates/<name>` | Refused (422) while a device uses the template. |

A device uses a template by setting `profile` to the template name.

## Discovery (admin only)

Scans an address range for SNMP devices. Nothing is added to the device list; see [Network discovery](discovery.md) for the steps and limits. Read [Responsible use](responsible-use.md) before scanning.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/v1/discovery` | Start a scan. Body: `range`, `communities` (list, at most 10), `confirm` (must be `true`). Returns `202` with the scan. |
| GET | `/api/v1/discovery/<id>` | Progress and results of one scan. |

Admin access: the admin token (`Authorization: Bearer <SNMPEYE_ADMIN_TOKEN>`) or a signed-in session with `X-Requested-With: snmpeye` for POST. Communities are never returned.

    curl -X POST https://monitor.example.com/api/v1/discovery \
      -H "Authorization: Bearer $SNMPEYE_ADMIN_TOKEN" \
      -H "Content-Type: application/json" \
      -d '{"range": "192.0.2.0/28", "communities": ["example-ro"], "confirm": true}'

`202` response (the scan runs in the background):

    {
      "id": "3f9c2a1b7d4e",
      "range": "192.0.2.0/28",
      "total": 14,
      "done": 0,
      "finished": false,
      "error": "",
      "findings": []
    }

Poll `GET /api/v1/discovery/3f9c2a1b7d4e` until `"finished": true`. Each finding has `host`, `community_index` (position in your list), `name`, `sys_name`, `description`, `vendor` and `profile`.

| Status | Meaning |
|---|---|
| `202` | Scan started. The body is the scan, with `id`, `total` and `done`. |
| `401` | Not signed in and no valid admin token. `code` is `login_required`. |
| `403` | Signed in but `X-Requested-With: snmpeye` is missing, or setup is not finished (`code` is `setup_required`). |
| `404` | `GET` for an unknown or expired scan id, or an unknown discovery path. |
| `422` | Invalid input. The message names the field: `range`, `communities`, `confirm` or `request`. For example, more than 1024 addresses, more than 10 communities, or `confirm` not `true`. |

## Error responses

Errors are JSON: `{"error": "message"}`.

| Status | Meaning |
|---|---|
| 401 | Not signed in, or a wrong token. `code` is `login_required` when a sign-in would help. |
| 403 | Changes are not allowed yet, or the `X-Requested-With` header is missing. `setup_required` means run the wizard first. |
| 404 | Not found. |
| 409 | For example, setup already done. |
| 422 | The input is invalid. The message names the field. |
| 429 | Too many failed sign-ins. Wait five minutes. |


## Users (admin only)

Sign-in takes `{"username", "password"}`. The username `admin` is the main administrator (the setup password). Other accounts have a role: `viewer` (read-only) or `admin`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/users` | List accounts (no password hashes). |
| POST | `/api/v1/users` | `{"username", "role", "password"}`. Username `admin` is reserved. Maximum 50 accounts. |
| PUT | `/api/v1/users/<name>` | `{"role"}` and/or `{"disabled": true/false}`. The `admin` account cannot be changed here. |
| DELETE | `/api/v1/users/<name>` | Delete. Returns 204. |

A viewer gets 403 on every write and on discovery. Reads (devices, inventory, graphs, alerts, reports) are allowed for both roles.

## Maintenance windows (write endpoints need admin access)

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/maintenance` | List windows. `active` is true for those that run now. |
| POST | `/api/v1/maintenance` | Add one. Body: `target` (device or host name, or `*`), `start` and `end` (Unix seconds, at most 30 days apart), `reason`. |
| DELETE | `/api/v1/maintenance/<id>` | Delete one. Returns 204. |

## Map layout (PUT needs admin access)

`GET /api/v1/map-layout` returns the hand-made part of the map. `PUT` replaces all of it:

    {"positions": {"core-router": [300, 120]},
     "links": [{"from": "core-router", "to": "isp", "label": "fibre"}]}

## Graph templates (write endpoints need admin access)

`GET`, `POST /api/v1/presets`, and `PUT`, `DELETE /api/v1/presets/<name>`. Built-in templates cannot be changed.

| Field | Meaning |
|---|---|
| `name`, `title`, `description`, `unit` | Text. |
| `metrics` | 1-12 metric names. |
| `rate` | `true`: draw counters per second. |
| `kind` | `line` or `area`. |
| `layout` | `separate` (one graph per metric), `combined` (one graph) or `per_index` (one graph per interface). |
| `styles` | Per metric: `label`, `color` (`#rrggbb`) and `factor` (8 turns bytes into bits). |
