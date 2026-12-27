# HTTP API

SNMPeye serves a small HTTP API. The UI uses the same endpoints, so anything the UI shows is available here.

Base URL: the address in `[server]`, for example `http://127.0.0.1:9810`. In production it is `https://your-domain`, behind the login (see [Production deployment](../deploy/README.md)).

All responses are UTF-8. JSON responses use `Content-Type: application/json`, and `/api/...` and `/metrics` send `Cache-Control: no-store`.

## Endpoints

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `/healthz` | none | Liveness check. Returns `ok`. |
| GET | `/metrics` | site login in production | Prometheus text format. |
| GET | `/api/v1/targets` | site login in production | SNMP devices and their last poll. |
| GET | `/api/v1/agents` | site login in production | Hosts that pushed metrics. |
| GET | `/api/v1/alerts` | site login in production | Active alerts and recent events. |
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

    curl -fsS https://monitor.example.com/api/v1/targets -u USER:PASSWORD \
      | python3 -c 'import sys,json; t=json.load(sys.stdin); sys.exit(1 if any(not x["up"] for x in t) else 0)'

Pass the site login with `-u` when the production login is on.
