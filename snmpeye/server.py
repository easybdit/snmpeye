"""HTTP server: /metrics (Prometheus), /healthz, and /api/ingest (agent push)."""

from __future__ import annotations

import hmac
import json
import logging
import math
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .collector import Collector, Sample
from .config import Config
from .exporter import render

log = logging.getLogger("snmpeye.server")

MAX_BODY = 64 * 1024
METRIC_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")


class AgentStore:
    """Latest push from each agent, kept in memory (SQLite persistence is planned)."""

    def __init__(self, tokens: dict[str, str]):
        self._tokens = tokens  # host name -> token
        self._lock = threading.Lock()
        self._data: dict[str, tuple[float, dict[str, float]]] = {}

    def host_for_token(self, token: str) -> str | None:
        found = None
        for host, secret in self._tokens.items():
            # Compare every token so timing does not reveal which one matched.
            if hmac.compare_digest(token.encode(), secret.encode()):
                found = host
        return found

    def update(self, host: str, metrics: dict[str, float]) -> None:
        with self._lock:
            self._data[host] = (time.time(), metrics)

    def hosts(self, stale_after: float) -> list[dict]:
        now = time.time()
        with self._lock:
            return [
                {
                    "host": host,
                    "last_seen": int(seen),
                    "stale": now - seen > stale_after,
                    "metrics": dict(metrics),
                }
                for host, (seen, metrics) in sorted(self._data.items())
            ]

    def samples(self, stale_after: float) -> list[Sample]:
        now = time.time()
        out: list[Sample] = []
        with self._lock:
            for host, (seen, metrics) in self._data.items():
                if now - seen > stale_after:
                    continue
                for name, value in metrics.items():
                    kind = "counter" if name.endswith("_total") else "gauge"
                    out.append(Sample(f"host_{name}", (("host", host),), value, kind))
        return out


def validate_payload(payload: object) -> dict[str, float]:
    """Check an agent payload and return clean {name: float}. Raises ValueError."""
    if not isinstance(payload, dict) or not isinstance(payload.get("metrics"), dict):
        raise ValueError("payload must be an object with a 'metrics' object")
    metrics = payload["metrics"]
    if len(metrics) > 100:
        raise ValueError("too many metrics")
    clean: dict[str, float] = {}
    for name, value in metrics.items():
        if not isinstance(name, str) or not METRIC_NAME_RE.match(name):
            raise ValueError(f"bad metric name: {name!r}")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"metric {name} must be a number")
        if math.isnan(value) or math.isinf(value):
            raise ValueError(f"metric {name} must be finite")
        clean[name] = float(value)
    return clean


def make_handler(collector: Collector, store: AgentStore, stale_after: float, alerts=None):
    class Handler(BaseHTTPRequestHandler):
        server_version = "snmpeye"

        def log_message(self, fmt, *args):  # quieter than the default
            log.debug("%s - %s", self.address_string(), fmt % args)

        def _send(self, code: int, body: str, ctype: str = "text/plain; charset=utf-8") -> None:
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            # Defence in depth: the reverse proxy sets these too.
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            if self.path.startswith(("/api/", "/metrics")):
                self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):  # noqa: N802
            if self.path == "/metrics":
                body = render(collector.snapshot(), store.samples(stale_after))
                self._send(200, body, "text/plain; version=0.0.4; charset=utf-8")
            elif self.path == "/healthz":
                self._send(200, "ok\n")
            elif self.path == "/api/v1/targets":
                self._send_json(200, [
                    {
                        "name": r.name,
                        "up": r.up,
                        "error": r.error,
                        "checked_at": int(r.checked_at),
                        "samples": [
                            {"metric": s.metric, "labels": dict(s.labels), "value": s.value}
                            for s in r.samples
                        ],
                    }
                    for r in collector.snapshot()
                ])
            elif self.path == "/api/v1/agents":
                self._send_json(200, store.hosts(stale_after))
            elif self.path == "/api/v1/alerts":
                if alerts is None:
                    self._send_json(200, {"active": [], "history": []})
                else:
                    self._send_json(200, {"active": alerts.active(), "history": alerts.history()})
            else:
                self._send(404, "not found\n")

        def _send_json(self, code: int, obj: object) -> None:
            self._send(code, json.dumps(obj), "application/json; charset=utf-8")

        def do_POST(self):  # noqa: N802
            if self.path != "/api/ingest":
                return self._send(404, "not found\n")
            auth = self.headers.get("Authorization", "")
            token = auth[7:] if auth.startswith("Bearer ") else ""
            host = store.host_for_token(token) if token else None
            if host is None:
                return self._send(401, "unauthorized\n")
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                return self._send(400, "bad length\n")
            if length <= 0 or length > MAX_BODY:
                return self._send(413 if length > MAX_BODY else 400, "bad body size\n")
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                metrics = validate_payload(payload)
            except (ValueError, UnicodeDecodeError) as exc:
                return self._send(400, f"invalid payload: {exc}\n")
            store.update(host, metrics)
            self._send(200, "ok\n")

    return Handler


def build_server(config: Config, collector: Collector, alerts=None) -> ThreadingHTTPServer:
    store = AgentStore(config.server.agent_tokens)
    stale_after = max(300.0, config.server.interval * 5)
    handler = make_handler(collector, store, stale_after, alerts)
    httpd = ThreadingHTTPServer((config.server.listen_host, config.server.listen_port), handler)
    httpd.daemon_threads = True
    httpd.store = store  # the alert loop reads agent values from here
    httpd.stale_after = stale_after
    return httpd
