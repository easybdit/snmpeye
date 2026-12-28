"""HTTP server: web UI, /metrics (Prometheus), /healthz, JSON API and agent push."""

from __future__ import annotations

import hmac
import ipaddress
import json
import logging
import math
import mimetypes
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .collector import Collector, Sample, poll_target
from .config import Config
from .exporter import render
from .history import History
from . import auth as authmod
from http.cookies import SimpleCookie
from .store import DeviceStore, StoreError, device_to_target
from .discovery import DiscoveryBusy, DiscoveryError, DiscoveryManager
from .inventory import build_inventory, inventory_summary
from . import graph_presets, map_layout, sla
from .maintenance import Maintenance
from .topology_cache import TopologyCache
from .reports import csv_filename, inventory_csv

log = logging.getLogger("snmpeye.server")

MAX_BODY = 64 * 1024
MAX_SINCE = 7 * 24 * 3600
METRIC_NAME_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")


class AgentStore:
    """Latest push from each agent. Every value is also written to the history."""

    def __init__(self, tokens: dict[str, str], history: History | None = None, devices=None):
        self._tokens = tokens  # host name -> token (config file)
        self._history = history
        self._devices = devices  # agents created in the UI/API (database)
        self._lock = threading.Lock()
        self._data: dict[str, tuple[float, dict[str, float]]] = {}

    def host_for_token(self, token: str) -> str | None:
        found = None
        for host, secret in self._tokens.items():
            # Compare every token so timing does not reveal which one matched.
            if hmac.compare_digest(token.encode(), secret.encode()):
                found = host
        if found is None and self._devices is not None:
            found = self._devices.agent_for_token(token)
        return found

    def update(self, host: str, metrics: dict[str, float]) -> None:
        now = time.time()
        with self._lock:
            self._data[host] = (now, metrics)
        if self._history is not None:
            for name, value in metrics.items():
                self._history.record(f"host_{name}", {"host": host}, now, value)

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


def find_ui_dir(configured: str = "") -> Path | None:
    """Where the web UI lives: the configured folder, a source checkout, or the Debian install."""
    candidates = []
    if configured:
        candidates.append(Path(configured))
    here = Path(__file__).resolve().parent
    candidates += [here.parent / "ui", Path("/usr/share/snmpeye/ui")]
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate.resolve()
    return None


def make_handler(collector: Collector, store: AgentStore, stale_after: float, alerts=None,
                 history: History | None = None, ui_dir: Path | None = None,
                 devices: DeviceStore | None = None, admin_token: str = "",
                 sessions: authmod.Sessions | None = None, limiter: authmod.LoginLimiter | None = None,
                 discovery: DiscoveryManager | None = None, topology: TopologyCache | None = None,
                 maintenance: Maintenance | None = None, interval: int = 60,
                 require_login: bool = False):
    sessions = sessions or authmod.Sessions()
    limiter = limiter or authmod.LoginLimiter()
    discovery = discovery or DiscoveryManager()
    topology = topology or TopologyCache()
    if maintenance is None and devices is not None:
        maintenance = Maintenance(devices)

    class Handler(BaseHTTPRequestHandler):
        server_version = "snmpeye"

        def log_message(self, fmt, *args):  # quieter than the default
            log.debug("%s - %s", self.address_string(), fmt % args)

        def _send(self, code: int, body: bytes | str, ctype: str = "text/plain; charset=utf-8",
                  no_store: bool = False) -> None:
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            # Defence in depth: the reverse proxy sets these too.
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            if no_store:
                self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _json(self, code: int, obj: object) -> None:
            self._send(code, json.dumps(obj), "application/json; charset=utf-8", no_store=True)

        def _static(self, rel: str) -> None:
            if ui_dir is None:
                return self._send(404, "web UI is not installed\n")
            target = (ui_dir / rel).resolve()
            # Refuse anything that resolves outside the UI folder (for example "../").
            if target != ui_dir and ui_dir not in target.parents:
                return self._send(404, "not found\n")
            if not target.is_file():
                return self._send(404, "not found\n")
            ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            self._send(200, target.read_bytes(), ctype)

        def _history(self, query: dict[str, list[str]]) -> None:
            if history is None:
                return self._json(200, {"metric": "", "series": []})
            metric = (query.pop("metric", [""]) or [""])[0]
            if not metric:
                return self._json(400, {"error": "metric is required"})
            try:
                since_s = int((query.pop("since", ["3600"]) or ["3600"])[0])
            except ValueError:
                return self._json(400, {"error": "since must be a number of seconds"})
            since_s = max(60, min(since_s, MAX_SINCE))
            filters = {k: v[0] for k, v in query.items() if v}
            series = history.query(metric, filters, since=time.time() - since_s)
            self._json(200, {"metric": metric, "since": since_s, "series": series})

        # ------------------------------------------------------------ devices

        def _who(self) -> tuple[str, str]:
            """(actor, role) for the audit log. Scripts with the admin token show as 'admin-token'."""
            current = self._session()
            if current is not None:
                return current[1], current[0]
            if self.headers.get("Authorization", "").startswith("Bearer "):
                return "admin-token", "admin"
            return "anonymous", ""

        def _audit(self, action: str, target: str = "", detail: str = "", who: tuple[str, str] | None = None) -> None:
            if devices is None:
                return
            actor, role = who if who is not None else self._who()
            try:
                devices.record_audit(actor, role, action, target, self._address(), detail)
            except Exception:  # auditing must never break the request; the failure is logged instead
                log.exception("audit write failed")

        def _address(self) -> str:
            """The visitor's address. A proxy on this machine passes it on in X-Forwarded-For; the last entry
            is the one the proxy wrote. The header is ignored from anywhere else, because anyone can send it."""
            peer = self.client_address[0]
            if peer not in ("127.0.0.1", "::1"):
                return peer
            last = self.headers.get("X-Forwarded-For", "").split(",")[-1].strip()
            try:
                return str(ipaddress.ip_address(last))
            except ValueError:
                return peer

        def _read_error(self, path: str) -> tuple[int, dict] | None:
            """None when this GET may be answered; otherwise (status, body). Only used with require_login."""
            if not require_login or not path.startswith("/api/") or path == "/api/v1/setup":
                return None
            if path == "/api/v1/status" and self._needs_setup():
                return None  # the setup wizard checks the database with it
            auth_header = self.headers.get("Authorization", "")
            token = auth_header[7:] if auth_header.startswith("Bearer ") else ""
            if admin_token and token and hmac.compare_digest(token.encode(), admin_token.encode()):
                return None
            if self._session_ok():
                return None
            return 401, {"error": "sign in first", "code": "login_required"}

        def _session_id(self) -> str:
            raw = self.headers.get("Cookie", "")
            if not raw:
                return ""
            jar = SimpleCookie()
            try:
                jar.load(raw)
            except Exception:
                return ""
            morsel = jar.get("snmpeye_session")
            return morsel.value if morsel else ""

        def _session(self) -> tuple[str, str] | None:
            """(role, user) of a valid session, or None. A session counts only if it started after the last password change."""
            floor = 0.0
            if devices is not None:
                raw = devices.get_setting("password_changed_at")
                floor = float(raw) if raw else 0.0
            return sessions.info(self._session_id(), not_before=floor)

        def _session_ok(self) -> bool:
            return self._session() is not None

        def _needs_setup(self) -> bool:
            return devices is not None and devices.get_setting("admin_password_hash") is None and not admin_token

        def _admin_error(self) -> tuple[int, dict] | None:
            """None when the request may change devices; otherwise (status, body).

            Allowed with either the admin token (scripts) or a signed-in browser session
            (the UI). A session request must also send the X-Requested-With header, which a
            cross-site page cannot add without a preflight; the cookie is SameSite=Strict.
            """
            auth_header = self.headers.get("Authorization", "")
            token = auth_header[7:] if auth_header.startswith("Bearer ") else ""
            if admin_token and token and hmac.compare_digest(token.encode(), admin_token.encode()):
                return None
            current = self._session()
            if current is not None:
                if self.headers.get("X-Requested-With", "") != "snmpeye":
                    return 403, {"error": "missing X-Requested-With header"}
                if current[0] != "admin":
                    return 403, {"error": "a viewer can look but not change; ask an admin", "code": "forbidden"}
                return None
            if self._needs_setup():
                return 403, {"error": "setup required: open the page and run the setup wizard", "code": "setup_required"}
            return 401, {"error": "sign in as admin to change devices", "code": "login_required"}

        def _cookie_header(self, value: str, max_age: int) -> str:
            secure = "; Secure" if self.headers.get("X-Forwarded-Proto", "") == "https" else ""
            return f"snmpeye_session={value}; Path=/; HttpOnly; SameSite=Strict; Max-Age={max_age}{secure}"

        def _auth_route(self, method: str, path: str) -> None:
            address = self._address()
            if method == "GET" and path == "/api/v1/setup":
                current = self._session()
                return self._json(200, {"needs_setup": self._needs_setup(), "database": devices is not None,
                                        "signed_in": current is not None,
                                        "login_required": require_login,
                                        "role": current[0] if current else "",
                                        "user": current[1] if current else ""})
            if method == "POST" and path == "/api/v1/setup":
                if not self._needs_setup():
                    return self._json(409, {"error": "setup is already done"})
                try:
                    body = self._read_json()
                except StoreError as exc:
                    return self._json(422, {"error": str(exc)})
                password = str(body.get("password", "")) if isinstance(body, dict) else ""
                confirm = str(body.get("confirm", "")) if isinstance(body, dict) else ""
                problem = authmod.check_new_password(password, confirm)
                if problem:
                    return self._json(422, {"error": problem})
                if not devices.set_setting_if_absent("admin_password_hash", authmod.hash_password(password)):
                    return self._json(409, {"error": "setup is already done"})
                self._audit("auth.setup", "admin", "admin password created in the wizard")
                code = authmod.generate_recovery_code()
                devices.set_setting("recovery_hash", authmod.hash_password(authmod.normalize_recovery_code(code)))
                sid = sessions.create()
                return self._json_cookie(201, {"ok": True, "recovery_code": code},
                                         self._cookie_header(sid, authmod.SESSION_SECONDS))
            if method == "POST" and path == "/api/v1/login":
                if limiter.blocked(address):
                    return self._json(429, {"error": "too many failed attempts; wait 5 minutes"})
                try:
                    body = self._read_json()
                except StoreError as exc:
                    return self._json(422, {"error": str(exc)})
                if not isinstance(body, dict):
                    return self._json(422, {"error": "send password (and username for a viewer)"})
                password = str(body.get("password", ""))
                username = str(body.get("username", "") or "admin").strip()
                if username == "admin":
                    stored = devices.get_setting("admin_password_hash") if devices is not None else None
                    role = "admin"
                else:
                    account = devices.get_user(username) if devices is not None else None
                    stored = account["password_hash"] if account and not account["disabled"] else None
                    role = account["role"] if account else "viewer"
                if not stored or not authmod.verify_password(password, stored):
                    limiter.failed(address)
                    self._audit("auth.failed", username, "wrong password or unknown or disabled account", who=(username, ""))
                    return self._json(401, {"error": "wrong username or password"})
                limiter.succeeded(address)
                sid = sessions.create(role, username)
                self._audit("auth.login", username, f"role {role}", who=(username, role))
                return self._json_cookie(200, {"ok": True, "role": role}, self._cookie_header(sid, authmod.SESSION_SECONDS))
            if method == "POST" and path == "/api/v1/recover":
                if devices is None:
                    return self._json(404, {"error": "the database is not configured"})
                key = "recover:" + address
                if limiter.blocked(key):
                    return self._json(429, {"error": "too many failed attempts; wait 5 minutes"})
                try:
                    body = self._read_json()
                except StoreError as exc:
                    return self._json(422, {"error": str(exc)})
                if not isinstance(body, dict):
                    return self._json(422, {"error": "send code, password and confirm"})
                stored = devices.get_setting("recovery_hash")
                code = authmod.normalize_recovery_code(str(body.get("code", "")))
                if not stored or len(code) != 20 or not authmod.verify_password(code, stored):
                    limiter.failed(key)
                    return self._json(401, {"error": "the recovery code is wrong"})
                password = str(body.get("password", ""))
                problem = authmod.check_new_password(password, str(body.get("confirm", "")))
                if problem:
                    return self._json(422, {"error": problem})
                limiter.succeeded(key)
                new_code = authmod.generate_recovery_code()
                devices.set_setting("admin_password_hash", authmod.hash_password(password))
                devices.set_setting("recovery_hash", authmod.hash_password(authmod.normalize_recovery_code(new_code)))
                devices.set_setting("password_changed_at", repr(time.time()))
                self._audit("auth.recover", "admin", "password reset with a recovery code; all sessions ended")
                sessions.revoke_all()
                sid = sessions.create()
                return self._json_cookie(200, {"ok": True, "recovery_code": new_code},
                                         self._cookie_header(sid, authmod.SESSION_SECONDS))
            if method == "POST" and path == "/api/v1/logout":
                self._audit("auth.logout", "", "")
                sessions.revoke(self._session_id())
                return self._json_cookie(200, {"ok": True}, self._cookie_header("", 0))
            return self._json(404, {"error": "not found"})

        def _json_cookie(self, code: int, obj: object, cookie: str) -> None:
            data = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Set-Cookie", cookie)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(data)

        def _read_json(self, limit: int = 16 * 1024) -> object:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise StoreError("request: bad Content-Length")
            if length <= 0 or length > limit:
                raise StoreError(f"request: body must be JSON, at most {limit // 1024} KB")
            try:
                return json.loads(self.rfile.read(length).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                raise StoreError("request: body is not valid JSON")

        def _status(self) -> dict:
            """Health summary for the UI's System check card. Never includes secrets."""
            results = collector.snapshot()
            up = sum(1 for r in results if r.up)
            polled = [r.checked_at for r in results if r.checked_at]
            agents = store.hosts(stale_after)
            checks = []
            if devices is None:
                checks.append({"id": "database", "ok": None, "detail": "not configured"})
            else:
                try:
                    count = len(devices.list())
                    checks.append({"id": "database", "ok": True, "detail": f"{count} devices stored"})
                except Exception as exc:  # report, never crash the status page
                    checks.append({"id": "database", "ok": False, "detail": str(exc)})
            if admin_token:
                token_check = {"id": "admin_token", "ok": True, "detail": "admin token set (scripts and API)"}
            elif devices is not None and devices.get_setting("admin_password_hash") is not None:
                token_check = {"id": "admin_token", "ok": True, "detail": "admin password set in the wizard"}
            else:
                token_check = {"id": "admin_token", "ok": False,
                               "detail": "no admin password yet: create it in the setup wizard"}
            checks.append(token_check)
            checks.append({"id": "polling", "ok": (up == len(results) and len(results) > 0) if results else None,
                           "detail": f"{up} of {len(results)} devices answering" if results else "no devices yet"})
            fresh_agents = [a for a in agents if not a["stale"]]
            checks.append({"id": "agents", "ok": (len(fresh_agents) > 0) if agents else None,
                           "detail": f"{len(fresh_agents)} of {len(agents)} reporting" if agents else "no agents yet"})
            return {
                "version": __version__,
                "targets": len(results),
                "targets_up": up,
                "last_poll": max(polled) if polled else 0,
                "ui": ui_dir is not None,
                "needs_setup": self._needs_setup(),
                "history": history.stats() if history is not None else None,
                "checks": checks,
            }

        def _users_route(self, method: str, path: str) -> None:
            if devices is None:
                return self._json(404, {"error": "the database is not configured"})
            denied = self._admin_error()
            if denied:
                return self._json(*denied)
            rest = path[len("/api/v1/users"):].strip("/")
            try:
                if method == "GET" and not rest:
                    return self._json(200, devices.list_users())
                if method == "POST" and not rest:
                    body = self._read_json()
                    if not isinstance(body, dict):
                        raise StoreError("request: send username, role and password")
                    problem = authmod.check_new_password(str(body.get("password", "")), str(body.get("password", "")))
                    if problem:
                        raise StoreError(problem)
                    created = devices.create_user(str(body.get("username", "")).strip(), authmod.hash_password(str(body["password"])),
                                                  str(body.get("role", "viewer")))
                    self._audit("user.create", created["username"], f"role {created['role']}")
                    return self._json(201, created)
                if method == "PUT" and rest:
                    if rest == "admin":
                        raise StoreError("the main administrator account cannot be changed here")
                    body = self._read_json()
                    if not isinstance(body, dict):
                        raise StoreError("request: send role and/or disabled")
                    kwargs = {}
                    if "role" in body:
                        kwargs["role"] = str(body["role"])
                    if "disabled" in body:
                        kwargs["disabled"] = body["disabled"] is True
                    devices.update_user(rest, **kwargs)
                    self._audit("user.update", rest, ", ".join(f"{k}={v}" for k, v in kwargs.items()))
                    return self._json(200, {"username": rest, **{k: v for k, v in kwargs.items()}})
                if method == "DELETE" and rest:
                    if rest == "admin":
                        raise StoreError("the main administrator account cannot be deleted")
                    if devices.delete_user(rest):
                        self._audit("user.delete", rest, "")
                        return self._send(204, b"", no_store=True)
                    return self._json(404, {"error": "no such user"})
                return self._json(404, {"error": "not found"})
            except KeyError:
                return self._json(404, {"error": "no such user"})
            except StoreError as exc:
                return self._json(422, {"error": str(exc)})

        def _discovery_route(self, method: str, path: str) -> None:
            rest = path[len("/api/v1/discovery"):].strip("/")
            if method == "GET" and rest:
                denied = self._admin_error()
                if denied:
                    return self._json(*denied)
                job = discovery.get(rest)
                return self._json(200, job.public()) if job else self._json(404, {"error": "no such scan"})
            denied = self._admin_error()
            if denied:
                return self._json(*denied)
            if method == "POST" and not rest:
                try:
                    body = self._read_json()
                    if not isinstance(body, dict):
                        raise DiscoveryError("request: send range, communities and confirm")
                    communities = body.get("communities", [])
                    if not isinstance(communities, list) or not all(isinstance(c, str) for c in communities):
                        raise DiscoveryError("communities: a list of strings")
                    job = discovery.start(str(body.get("range", "")), communities, body.get("confirm") is True)
                    self._audit("discovery.start", str(body.get("range", "")), f"{len(communities)} communities, not stored")
                except DiscoveryBusy as exc:
                    return self._json(429, {"error": str(exc)})
                except (DiscoveryError, StoreError) as exc:
                    return self._json(422, {"error": str(exc)})
                # Communities are not echoed back; the scan forgets them when it ends.
                return self._json(202, job.public())
            return self._json(404, {"error": "not found"})

        def _template_route(self, method: str, path: str) -> None:
            if devices is None:
                return self._json(404, {"error": "the database is not configured (set [server] database)"})
            rest = path[len("/api/v1/templates"):].strip("/")
            if method == "GET" and not rest:
                return self._json(200, devices.list_templates())
            denied = self._admin_error()
            if denied:
                return self._json(*denied)
            try:
                if method == "POST" and not rest:
                    tpl = devices.create_template(self._read_json())
                    self._audit("template.create", tpl["name"], f"{len(tpl['metrics'])} metrics")
                    return self._json(201, tpl)
                if method == "DELETE" and rest:
                    if devices.delete_template(rest):
                        self._audit("template.delete", rest, "")
                        return self._send(204, b"", no_store=True)
                    return self._json(404, {"error": "no such template"})
                return self._json(404, {"error": "not found"})
            except StoreError as exc:
                return self._json(422, {"error": str(exc)})

        def _custom_presets(self) -> list[dict]:
            raw = devices.get_setting("graph_presets") if devices is not None else None
            try:
                return json.loads(raw) if raw else []
            except ValueError:
                return []

        def _known_metrics(self) -> set[str]:
            known = {s["metric"] for s in history.series()} if history is not None else set()
            known |= {x.metric for r in collector.snapshot() for x in r.samples}
            return known

        def _presets_route(self, method: str, path: str) -> None:
            rest = path[len("/api/v1/presets"):].strip("/")
            if method == "GET" and not rest:
                return self._json(200, graph_presets.all_presets(self._custom_presets()))
            denied = self._admin_error()
            if denied:
                return self._json(*denied)
            try:
                if method == "POST" and not rest:
                    body = self._read_json()
                    if not isinstance(body, dict):
                        raise StoreError("request: send name, title, metrics, unit and rate")
                    clean = graph_presets.validate_preset(body, self._known_metrics())
                    custom = self._custom_presets()
                    if any(p["name"] == clean["name"] for p in custom):
                        raise StoreError(f"name: {clean['name']!r} already exists")
                    if len(custom) >= graph_presets.MAX_CUSTOM:
                        raise StoreError(f"at most {graph_presets.MAX_CUSTOM} custom presets; delete one first")
                    custom.append(clean)
                    devices.set_setting("graph_presets", json.dumps(custom))
                    self._audit("preset.create", clean["name"], f"{len(clean['metrics'])} metrics")
                    return self._json(201, {**clean, "builtin": False})
                if method == "PUT" and rest:
                    custom = self._custom_presets()
                    at = next((i for i, p in enumerate(custom) if p["name"] == rest), None)
                    if at is None:
                        return self._json(404, {"error": "no such preset (built-in presets cannot be changed)"})
                    body = self._read_json()
                    if not isinstance(body, dict):
                        raise StoreError("request: send title, metrics, unit and rate")
                    custom[at] = graph_presets.validate_preset({**body, "name": rest}, self._known_metrics())
                    devices.set_setting("graph_presets", json.dumps(custom))
                    self._audit("preset.update", rest, f"{len(custom[at]['metrics'])} metrics")
                    return self._json(200, {**custom[at], "builtin": False})
                if method == "DELETE" and rest:
                    custom = self._custom_presets()
                    kept = [p for p in custom if p["name"] != rest]
                    if len(kept) == len(custom):
                        return self._json(404, {"error": "no such preset (built-in presets cannot be removed)"})
                    devices.set_setting("graph_presets", json.dumps(kept))
                    self._audit("preset.delete", rest, "")
                    return self._send(204, b"", no_store=True)
                return self._json(404, {"error": "not found"})
            except (ValueError, StoreError) as exc:
                return self._json(422, {"error": str(exc)})

        # ------------------------------------------------------------ SLA, maintenance, traps, map

        def _sla_route(self, query: dict[str, list[str]], as_csv: bool) -> None:
            if devices is None:
                return self._json(404, {"error": "the database is not configured (set [server] database)"})
            try:
                days = int((query.get("days") or ["30"])[0])
                goal = float((query.get("goal") or ["99.9"])[0])
            except ValueError:
                return self._json(400, {"error": "days and goal must be numbers"})
            if not 1 <= days <= sla.MAX_DAYS or not 0 < goal <= 100:
                return self._json(400, {"error": f"days: 1 to {sla.MAX_DAYS}; goal: more than 0, at most 100"})
            now = time.time()
            since = sla.first_day(now, days)
            names = collector.target_names()
            report = sla.build_sla(devices.list_availability(since), names, goal, interval)
            if not as_csv:
                return self._json(200, {"days": days, "since": since, "goal": goal, "devices": report})
            self._csv(sla.sla_csv(report), f"snmpeye-sla-{days}d-{sla.day_of(now)}.csv")

        def _csv(self, text: str, filename: str) -> None:
            data = text.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _maintenance_route(self, method: str, path: str) -> None:
            if maintenance is None:
                return self._json(404, {"error": "the database is not configured (set [server] database)"})
            rest = path[len("/api/v1/maintenance"):].strip("/")
            if method == "GET" and not rest:
                now = time.time()
                return self._json(200, [{**w, "active": w["start"] <= now < w["end"]} for w in maintenance.list()])
            denied = self._admin_error()
            if denied:
                return self._json(*denied)
            try:
                if method == "POST" and not rest:
                    window = maintenance.add(self._read_json())
                    self._audit("maintenance.create", window["target"],
                                f"{sla.day_of(window['start'])}, {(window['end'] - window['start']) // 60} minutes. {window['reason']}")
                    return self._json(201, window)
                if method == "DELETE" and rest:
                    window = maintenance.delete(rest)
                    if window is None:
                        return self._json(404, {"error": "no such maintenance window"})
                    self._audit("maintenance.delete", window["target"], window["reason"])
                    return self._send(204, b"", no_store=True)
                return self._json(404, {"error": "not found"})
            except (ValueError, StoreError) as exc:
                return self._json(422, {"error": str(exc)})

        def _traps_route(self, query: dict[str, list[str]]) -> None:
            receiver = getattr(self.server, "traps", None)
            try:
                limit = int((query.get("limit") or ["100"])[0])
            except ValueError:
                return self._json(400, {"error": "limit must be a number"})
            rows = devices.list_traps(limit, (query.get("device") or [""])[0]) if devices is not None else []
            self._json(200, {"listening": receiver is not None, "traps": rows,
                             "counts": dict(receiver.counts) if receiver is not None else None})

        def _layout(self) -> dict:
            raw = devices.get_setting(map_layout.KEY) if devices is not None else None
            try:
                return json.loads(raw) if raw else map_layout.EMPTY
            except ValueError:
                return map_layout.EMPTY

        def _map_route(self, method: str) -> None:
            if method == "GET":
                return self._json(200, self._layout())
            if devices is None:
                return self._json(404, {"error": "the database is not configured (set [server] database)"})
            denied = self._admin_error()
            if denied:
                return self._json(*denied)
            try:
                clean = map_layout.validate(self._read_json(128 * 1024))
            except (ValueError, StoreError) as exc:
                return self._json(422, {"error": str(exc)})
            devices.set_setting(map_layout.KEY, json.dumps(clean))
            self._audit("map.update", "", f"{len(clean['positions'])} positions, {len(clean['links'])} links")
            self._json(200, clean)

        def _audit_route(self, method: str, path: str) -> None:
            denied = self._admin_error()
            if denied:
                return self._json(*denied)
            if devices is None:
                return self._json(200, [])
            query = parse_qs(urlsplit(self.path).query)
            limit = (query.get("limit", ["200"]) or ["200"])[0]
            try:
                self._json(200, devices.list_audit(int(limit)))
            except ValueError:
                self._json(422, {"error": "limit must be a number"})

        def _agent_route(self, method: str, path: str) -> None:
            if devices is None:
                return self._json(404, {"error": "the database is not configured (set [server] database)"})
            rest = path[len("/api/v1/registered-agents"):].strip("/")
            if method == "GET" and not rest:
                return self._json(200, devices.list_agents())
            denied = self._admin_error()
            if denied:
                return self._json(*denied)
            try:
                if method == "POST" and not rest:
                    body = self._read_json()
                    name = str(body.get("name", "")) if isinstance(body, dict) else ""
                    token = devices.create_agent(name)
                    self._audit("agent.create", name, "token shown once, not stored")
                    # The token is returned only now; the server keeps just its hash.
                    return self._json(201, {"name": name, "token": token})
                if method == "DELETE" and rest:
                    if devices.delete_agent(rest):
                        self._audit("agent.delete", rest, "")
                        return self._send(204, b"", no_store=True)
                    return self._json(404, {"error": "no such agent"})
                return self._json(404, {"error": "not found"})
            except StoreError as exc:
                return self._json(422, {"error": str(exc)})

        def _device_route(self, method: str, path: str) -> None:
            if devices is None:
                return self._json(404, {"error": "the device database is not configured (set [server] database)"})
            parts = path[len("/api/v1/devices"):].strip("/").split("/") if path != "/api/v1/devices" else []
            name = parts[0] if parts else ""
            action = parts[1] if len(parts) > 1 else ""
            try:
                if method == "GET" and not name:
                    return self._json(200, devices.list())
                if method == "GET" and name and not action:
                    dev = devices.get(name)
                    return self._json(200, dev) if dev else self._json(404, {"error": "no such device"})
                # Everything below changes state or runs a poll: admin only.
                denied = self._admin_error()
                if denied:
                    return self._json(*denied)
                if method == "POST" and not name:
                    dev = devices.create(self._read_json())
                    self._audit("device.create", dev["name"], f"host {dev['host']}, profile {dev['profile'] or '-'}")
                    return self._json(201, dev)
                if method == "PUT" and name and not action:
                    dev = devices.update(name, self._read_json())
                    self._audit("device.update", name, "settings changed (community not shown)")
                    return self._json(200, dev)
                if method == "DELETE" and name and not action:
                    if devices.delete(name):
                        self._audit("device.delete", name, "")
                        return self._send(204, b"", no_store=True)
                    return self._json(404, {"error": "no such device"})
                if method == "POST" and name and action == "test":
                    target = devices.device_target(name)
                    if target is None:
                        return self._json(404, {"error": "no such device"})
                    res = poll_target(target)
                    self._audit("device.test", name, "up" if res.up else "down")
                    return self._json(200, {"up": res.up, "error": res.error, "samples": len(res.samples),
                                            "values": [{"metric": x.metric, "labels": dict(x.labels), "value": x.value}
                                                       for x in res.samples[:50]]})
                return self._json(404, {"error": "not found"})
            except KeyError:
                return self._json(404, {"error": "no such device"})
            except StoreError as exc:
                return self._json(422, {"error": str(exc)})

        def do_PUT(self):  # noqa: N802
            path = urlsplit(self.path).path
            if path.startswith("/api/v1/devices"):
                return self._device_route("PUT", path)
            if path.startswith("/api/v1/users"):
                return self._users_route("PUT", path)
            if path.startswith("/api/v1/presets"):
                return self._presets_route("PUT", path)
            if path == "/api/v1/map-layout":
                return self._map_route("PUT")
            self._json(404, {"error": "not found"})

        def do_DELETE(self):  # noqa: N802
            path = urlsplit(self.path).path
            if path.startswith("/api/v1/users"):
                return self._users_route("DELETE", path)
            if path.startswith("/api/v1/presets"):
                return self._presets_route("DELETE", path)
            if path.startswith("/api/v1/maintenance"):
                return self._maintenance_route("DELETE", path)
            if path.startswith("/api/v1/registered-agents"):
                return self._agent_route("DELETE", path)
            if path.startswith("/api/v1/templates"):
                return self._template_route("DELETE", path)
            if path.startswith("/api/v1/devices"):
                return self._device_route("DELETE", path)
            self._json(404, {"error": "not found"})

        def do_GET(self):  # noqa: N802
            parts = urlsplit(self.path)
            path, query = parts.path, parse_qs(parts.query, keep_blank_values=True)
            denied = self._read_error(path)
            if denied:
                return self._json(*denied)
            if path == "/metrics":
                body = render(collector.snapshot(), store.samples(stale_after))
                self._send(200, body, "text/plain; version=0.0.4; charset=utf-8", no_store=True)
            elif path == "/healthz":
                self._send(200, "ok\n")
            elif path == "/api/v1/targets":
                self._json(200, [
                    {
                        "name": r.name,
                        "up": r.up,
                        "error": r.error,
                        "checked_at": int(r.checked_at),
                        "if_names": r.if_names,
                        "samples": [
                            {"metric": s.metric, "labels": dict(s.labels), "value": s.value}
                            for s in r.samples
                        ],
                    }
                    for r in collector.snapshot()
                ])
            elif path == "/api/v1/agents":
                self._json(200, store.hosts(stale_after))
            elif path == "/api/v1/alerts":
                if alerts is None:
                    self._json(200, {"active": [], "history": []})
                else:
                    self._json(200, {"active": alerts.active(), "history": alerts.history()})
            elif path == "/api/v1/history":
                self._history(query)
            elif path == "/api/v1/topology":
                nodes = [{"name": r.name, "up": r.up} for r in collector.snapshot()]
                self._json(200, map_layout.add_links(topology.build(nodes), self._layout()["links"]))
            elif path == "/api/v1/map-layout":
                self._map_route("GET")
            elif path == "/api/v1/sla":
                self._sla_route(query, as_csv=False)
            elif path == "/api/v1/reports/sla.csv":
                self._sla_route(query, as_csv=True)
            elif path == "/api/v1/maintenance":
                self._maintenance_route("GET", path)
            elif path == "/api/v1/traps":
                self._traps_route(query)
            elif path == "/api/v1/inventory":
                if devices is None:
                    return self._json(200, {"summary": inventory_summary([]), "devices": []})
                rows = build_inventory(devices.list(), collector.snapshot(), history, time.time())
                self._json(200, {"summary": inventory_summary(rows), "devices": rows})
            elif path == "/api/v1/reports/devices.csv":
                if devices is None:
                    return self._send(404, "the device database is not configured\n")
                rows = build_inventory(devices.list(), collector.snapshot(), history, time.time())
                self._csv(inventory_csv(rows), csv_filename(time.time()))
            elif path == "/api/v1/availability":
                if history is None:
                    return self._json(200, {"percent": None, "samples": 0})
                name = (query.get("target", [""]) or [""])[0]
                if not name:
                    return self._json(400, {"error": "target is required"})
                try:
                    since_s = max(60, min(int((query.get("since", ["86400"]) or ["86400"])[0]), MAX_SINCE))
                except ValueError:
                    return self._json(400, {"error": "since must be a number of seconds"})
                points = []
                for series in history.query("up", {"target": name}, since=time.time() - since_s):
                    points.extend(series["points"])
                up = sum(1 for _, v in points if v >= 1)
                self._json(200, {"target": name, "since": since_s, "samples": len(points), "up": up,
                                 "percent": round(100.0 * up / len(points), 3) if points else None})
            elif path == "/api/v1/series":
                self._json(200, history.series() if history is not None else [])
            elif path == "/api/v1/status":
                self._json(200, self._status())
            elif path in ("/api/v1/setup",):
                self._auth_route("GET", path)
            elif path.startswith("/api/v1/registered-agents"):
                self._agent_route("GET", path)
            elif path.startswith("/api/v1/templates"):
                self._template_route("GET", path)
            elif path.startswith("/api/v1/discovery"):
                self._discovery_route("GET", path)
            elif path.startswith("/api/v1/users"):
                self._users_route("GET", path)
            elif path == "/api/v1/audit":
                self._audit_route("GET", path)
            elif path.startswith("/api/v1/presets"):
                self._presets_route("GET", path)
            elif path.startswith("/api/v1/devices"):
                self._device_route("GET", path)
            elif path.startswith("/api/"):
                self._json(404, {"error": "not found"})
            elif path in ("/", "/index.html"):
                self._static("index.html")
            else:
                self._static(path.lstrip("/"))

        def do_POST(self):  # noqa: N802
            path = urlsplit(self.path).path
            if path in ("/api/v1/setup", "/api/v1/login", "/api/v1/logout", "/api/v1/recover"):
                return self._auth_route("POST", path)
            if path.startswith("/api/v1/registered-agents"):
                return self._agent_route("POST", path)
            if path.startswith("/api/v1/templates"):
                return self._template_route("POST", path)
            if path.startswith("/api/v1/discovery"):
                return self._discovery_route("POST", path)
            if path == "/api/v1/maintenance":
                return self._maintenance_route("POST", path)
            if path.startswith("/api/v1/users"):
                return self._users_route("POST", path)
            if path.startswith("/api/v1/presets"):
                return self._presets_route("POST", path)
            if path.startswith("/api/v1/devices"):
                return self._device_route("POST", path)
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


def build_server(config: Config, collector: Collector, alerts=None,
                 history: History | None = None, devices: DeviceStore | None = None,
                 topology_cache: TopologyCache | None = None,
                 maintenance: Maintenance | None = None) -> ThreadingHTTPServer:
    topology_cache = topology_cache or TopologyCache()
    store = AgentStore(config.server.agent_tokens, history, devices)
    stale_after = max(300.0, config.server.interval * 5)
    ui_dir = find_ui_dir(config.server.ui_dir) if config.server.serve_ui else None
    handler = make_handler(collector, store, stale_after, alerts, history, ui_dir,
                           devices, config.server.admin_token,
                           discovery=DiscoveryManager(allowed_networks=config.server.discovery_networks),
                           topology=topology_cache, maintenance=maintenance, interval=config.server.interval,
                           require_login=config.server.require_login)
    httpd = ThreadingHTTPServer((config.server.listen_host, config.server.listen_port), handler)
    httpd.daemon_threads = True
    httpd.store = store  # the alert loop reads agent values from here
    httpd.topology = topology_cache
    httpd.traps = None  # the trap receiver, when it is on (set by cli.py)
    httpd.stale_after = stale_after
    return httpd
