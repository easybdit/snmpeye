# Alerts

SNMPeye checks alert rules after every poll. When a rule starts to match, it sends a **firing** notification. When it stops matching, it sends one **resolved** notification. Repeated checks that still match send nothing, so you are not flooded.

## Rules

A rule compares one value with a number:

    [[alert]]
    name = "device-down"
    metric = "up"          # 1 = answers, 0 = does not answer
    op = "=="
    threshold = 0
    severity = "critical"
    description = "An SNMP device stopped answering."

| Field | Meaning |
|---|---|
| `metric` | `up` (device reachable) or any metric name. Host metrics use the name without the prefix, for example `host_load1`. |
| `op` | `>`, `>=`, `<`, `<=`, `==`, `!=` |
| `threshold` | Number to compare with. |
| `target` | Optional. Only this device name or host name. |
| `severity` | `info`, `warning` (default) or `critical`. |

### Active hours

By default a rule notifies at any time. These fields limit it:

    active_hours = "08:00-20:00"          # "22:00-06:00" passes midnight
    active_days = ["sun", "mon", "tue", "wed", "thu"]
    timezone = "Asia/Dhaka"               # default UTC

Outside these hours the alert is shown in the UI but not sent. If it is still firing when the hours begin, it is sent then. If it has cleared, nothing is sent. For a window that passes midnight, the day is the one on which it starts.

### Escalation

Tell more people when an alert keeps firing. Each step is sent once, `after` seconds from the first notification:

    [[alert]]
    name = "device-down"
    metric = "up"
    op = "=="
    threshold = 0
    escalation = [
      { after = 900, to = ["lead"] },
      { after = 3600, to = ["manager"] },
    ]

    [[notifier]]
    name = "lead"
    type = "email"
    escalation_only = true                # gets escalations only, not every alert
    # ... the other email fields

`to` holds notifier names. A notifier without `name` is called by its type (`slack`, `email`, ...). An `escalation_only` notifier that got an escalation also hears when that alert is resolved. `escalate_after` and `escalate_to` are the short form for a single step.

### Maintenance

Plan work on the **Events** page. During a window, alerts for that device (or for everything) are shown but not sent, and polls are not counted in the SLA report. An alert that is still firing at the end is sent then.

### Examples

Device down:

    [[alert]]
    name = "device-down"
    metric = "up"
    op = "=="
    threshold = 0
    severity = "critical"

Host load too high on one host:

    [[alert]]
    name = "web-1-load"
    metric = "host_load1"
    target = "web-1"
    op = ">"
    threshold = 4
    severity = "warning"

Disk used above 85 GB (an absolute value, because SNMPeye does not calculate percentages yet):

    [[alert]]
    name = "web-1-disk-used"
    metric = "host_disk_used_bytes"
    target = "web-1"
    op = ">"
    threshold = 85000000000      # 85 GB
    severity = "critical"

## Silent sources

If a device stops answering, its `up` value is 0, so `device-down` fires. If an agent stops sending, its last values are no longer evaluated. An alert that is already firing stays firing until the value is seen again, so a silent host does not look "recovered".

## Notifiers

Each notifier receives every event, unless it is `escalation_only`. A failing notifier logs a warning and the others still work.

### Webhook (any tool that accepts JSON)

    [[notifier]]
    type = "webhook"
    url_env = "SNMPEYE_WEBHOOK_URL"

Each POST body looks like this:

    {
      "rule": "device-down",
      "state": "firing",
      "severity": "critical",
      "labels": {"target": "core-router"},
      "value": 0.0,
      "description": "An SNMP device stopped answering.",
      "timestamp": 1798355939,
      "title": "[FIRING] device-down (critical) on target=core-router: value 0"
    }

### Slack (and Slack-compatible services)

    [[notifier]]
    type = "slack"
    url_env = "SNMPEYE_SLACK_URL"

Create an incoming webhook in Slack and store its URL in the variable. Mattermost accepts the same format.

### Telegram

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the token.
2. Get your chat ID (for example by messaging the bot and reading the `getUpdates` result).

        [[notifier]]
        type = "telegram"
        token_env = "SNMPEYE_TELEGRAM_TOKEN"
        chat_id = 123456789

### Email (SMTP)

    [[notifier]]
    type = "email"
    smtp_host = "smtp.example.com"
    smtp_port = 587
    from = "snmpeye@example.com"
    to = ["noc@example.com", "oncall@example.com"]
    username = "snmpeye@example.com"
    password_env = "SNMPEYE_SMTP_PASSWORD"
    starttls = true

SNMPeye uses STARTTLS (usually port 587). Implicit TLS on port 465 is not supported in this version. Set `starttls = false` only for an internal relay you trust.

## Where to see alerts

- The UI: the **Alerts** section shows active alerts and the last 50 events.
- The API: `GET /api/v1/alerts` keeps the last 200 events (see [HTTP API](api.md)).
- The notification channels.

Alert history is kept in memory. It is cleared when the server restarts.

## Tips

- Start with `device-down` and one host rule. Add more after you see the noise level.
- Use `severity` in your routing (for example send only `critical` to the phone).
- Set `description` so the person who gets the message knows what to check.
