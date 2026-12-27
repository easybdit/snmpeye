# Integrations

SNMPeye connects to the tools you already use. Each section gives a copy-paste setup.

## Prometheus

SNMPeye serves Prometheus text format on `/metrics`. Add a scrape job:

    scrape_configs:
      - job_name: snmpeye
        scrape_interval: 60s
        metrics_path: /metrics
        static_configs:
          - targets: ["127.0.0.1:9810"]

If SNMPeye is behind the production login, add `basic_auth` or scrape the container directly on its Docker network (`snmpeye:9810`). Every metric name and label is listed in [Metrics](metrics.md).

Useful queries:

    count(snmpeye_up == 0)                                   # devices that do not answer
    rate(snmpeye_if_in_octets[5m]) * 8                       # bits per second per interface
    100 * (1 - snmpeye_host_memory_available_bytes / snmpeye_host_memory_total_bytes)

## Grafana

1. Add a Prometheus data source that points at your Prometheus server.
2. Import the dashboard in `docker/grafana/dashboards/snmpeye-overview.json` (**Dashboards → New → Import**).

The Docker setup provisions both automatically; see [docker-compose.yml](../docker-compose.yml).

## Slack

Create an incoming webhook in Slack, store its URL in an environment variable, then add:

    [[notifier]]
    type = "slack"
    url_env = "SNMPEYE_SLACK_URL"

Mattermost accepts the same format.

## Telegram

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy its token.
2. Send the bot a message, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` to find your `chat id`.
3. Add:

        [[notifier]]
        type = "telegram"
        token_env = "SNMPEYE_TELEGRAM_TOKEN"
        chat_id = 123456789

## Email (SMTP)

    [[notifier]]
    type = "email"
    smtp_host = "smtp.example.com"
    smtp_port = 587
    from = "snmpeye@example.com"
    to = ["noc@example.com"]
    username = "snmpeye@example.com"
    password_env = "SNMPEYE_SMTP_PASSWORD"
    starttls = true

## Any webhook (n8n, Node-RED, Zapier, your own code)

    [[notifier]]
    type = "webhook"
    url_env = "SNMPEYE_WEBHOOK_URL"

SNMPeye sends a JSON body with `rule`, `state` (`firing` or `resolved`), `severity`, `labels`, `value`, `description`, `timestamp` and a ready `title`. Your tool can route it anywhere.

## Host agents

Every Linux host can send its load, memory and disk. Create an agent on the **Devices** page, copy the token once, then run on the host:

    export SNMPEYE_AGENT_TOKEN='the-token'
    python3 -m snmpeye agent --server https://monitor.example.com --interval 60

A systemd unit is in [deploy/snmpeye-agent.service](../deploy/snmpeye-agent.service).

## Scripts and automation

Use the HTTP API. For example, list devices that are down:

    curl -s http://127.0.0.1:9810/api/v1/targets | python3 -c 'import sys,json; print([t["name"] for t in json.load(sys.stdin) if not t["up"]])'

Add a device from a script (needs the admin token):

    curl -X POST http://127.0.0.1:9810/api/v1/devices \
      -H "Authorization: Bearer $SNMPEYE_ADMIN_TOKEN" -H "Content-Type: application/json" \
      -d '{"name":"sw-1","host":"192.0.2.10","community":"public","profile":"standard-router"}'

See [HTTP API](api.md) for every endpoint.

## Network devices

- **MikroTik RouterOS:** enable SNMP under **IP → SNMP**, then use `profile = "standard-router"`.
- **Linux servers:** install `snmpd` and use `profile = "linux-snmpd"`, or install the host agent.
- **OLT and ONU equipment:** standard interface data works through the profiles. Vendor-specific OIDs are not included yet; see [Device profiles](profiles.md).
