"""SQLite storage for devices (and later agents). Standard library only.

Devices added through the API or the UI live here. Devices in the config file
stay in the config file; both kinds are polled together. A device name must be
unique across both.

Secrets: the SNMP community is stored in the database file. The file is created
with mode 0600 and must stay readable only by the service user. The UI never
sends a community back in a response.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import sqlite3
import threading
import time
from typing import Any

from . import profiles
from .config import ConfigError, MetricSpec, TargetSpec, _parse_metric
from .snmp import SnmpTarget

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
HOSTNAME_RE = re.compile(r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    host        TEXT NOT NULL,
    version     TEXT NOT NULL DEFAULT '2c',
    port        INTEGER NOT NULL DEFAULT 161,
    community   TEXT NOT NULL DEFAULT '',
    profile     TEXT NOT NULL DEFAULT '',
    metrics     TEXT NOT NULL DEFAULT '[]',
    timeout     REAL NOT NULL DEFAULT 2.0,
    retries     INTEGER NOT NULL DEFAULT 1,
    enabled     INTEGER NOT NULL DEFAULT 1,
    created_at  INTEGER NOT NULL,
    updated_at  INTEGER NOT NULL
);
"""

TEMPLATES_SCHEMA = """
CREATE TABLE IF NOT EXISTS templates (
    name         TEXT PRIMARY KEY,
    description  TEXT NOT NULL DEFAULT '',
    metrics      TEXT NOT NULL,
    created_at   INTEGER NOT NULL
);
"""

AGENTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    name        TEXT PRIMARY KEY,
    token_hash  TEXT NOT NULL UNIQUE,
    created_at  INTEGER NOT NULL
);
"""

SETTINGS_SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

FIELDS = ("host", "version", "port", "community", "profile", "metrics", "timeout", "retries", "enabled")


class StoreError(ValueError):
    """Invalid input or a conflict. The message is safe to show to the user."""


def validate_device(data: dict[str, Any], *, partial: bool = False, reserved: set[str] = frozenset(),
                    templates: set[str] = frozenset()) -> dict[str, Any]:
    """Check and normalise a device. With partial=True only the given keys are checked."""
    out: dict[str, Any] = {}
    if not partial or "name" in data:
        name = str(data.get("name", "")).strip()
        if not NAME_RE.match(name):
            raise StoreError("name: 1 to 63 letters, digits, '.', '_' or '-', starting with a letter or digit")
        if name in reserved:
            raise StoreError(f"name: {name!r} is already defined in the config file")
        out["name"] = name
    if not partial or "host" in data:
        host = str(data.get("host", "")).strip()
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if not HOSTNAME_RE.match(host):
                raise StoreError("host: enter an IP address or a host name")
        out["host"] = host
    if not partial or "version" in data:
        version = str(data.get("version", "2c"))
        if version not in ("1", "2c"):
            raise StoreError("version: use 1 or 2c here (SNMPv3 is set in the config file)")
        out["version"] = version
    if not partial or "port" in data:
        try:
            port = int(data.get("port", 161))
        except (TypeError, ValueError):
            raise StoreError("port: must be a number")
        if not 1 <= port <= 65535:
            raise StoreError("port: must be between 1 and 65535")
        out["port"] = port
    if not partial or "community" in data:
        community = str(data.get("community", ""))
        if not community or len(community) > 128 or any(c in community for c in "\r\n\t"):
            raise StoreError("community: required, up to 128 characters, no spaces or line breaks")
        out["community"] = community
    if not partial or "profile" in data:
        profile = str(data.get("profile", "") or "")
        known = sorted(set(profiles.names()) | set(templates))
        if profile and profile not in known:
            raise StoreError(f"profile: unknown profile {profile!r} (known: {', '.join(known)})")
        out["profile"] = profile
    if not partial or "metrics" in data:
        raw = data.get("metrics", [])
        if not isinstance(raw, list) or len(raw) > 50:
            raise StoreError("metrics: a list of up to 50 metric definitions")
        try:
            checked = [_metric_dict(_parse_metric(m, "device metric")) for m in raw]
        except (ConfigError, TypeError, KeyError, ValueError) as exc:
            raise StoreError(f"metrics: {exc}") from exc
        out["metrics"] = checked
    if not partial or "timeout" in data:
        try:
            timeout = float(data.get("timeout", 2.0))
        except (TypeError, ValueError):
            raise StoreError("timeout: must be a number")
        if not 0.5 <= timeout <= 30:
            raise StoreError("timeout: between 0.5 and 30 seconds")
        out["timeout"] = timeout
    if not partial or "retries" in data:
        try:
            retries = int(data.get("retries", 1))
        except (TypeError, ValueError):
            raise StoreError("retries: must be a number")
        if not 0 <= retries <= 5:
            raise StoreError("retries: between 0 and 5")
        out["retries"] = retries
    if not partial or "enabled" in data:
        out["enabled"] = bool(data.get("enabled", True))
    if not partial and not out.get("profile") and not out.get("metrics"):
        raise StoreError("metrics: choose a profile or add at least one metric")
    return out


def _metric_dict(m: MetricSpec) -> dict[str, Any]:
    return {"name": m.name, "oid": m.oid, "type": m.type, "scale": m.scale, "walk": m.walk, "label": m.label}


def _row_to_device(row: sqlite3.Row, *, reveal: bool = False) -> dict[str, Any]:
    device = {
        "name": row["name"],
        "host": row["host"],
        "version": row["version"],
        "port": row["port"],
        "community": row["community"] if reveal else ("set" if row["community"] else ""),
        "profile": row["profile"],
        "metrics": json.loads(row["metrics"]),
        "timeout": row["timeout"],
        "retries": row["retries"],
        "enabled": bool(row["enabled"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    return device


def device_to_target(device: dict[str, Any], templates: dict[str, list[dict]] | None = None) -> TargetSpec:
    """Build a poll target from a stored device. Built-in profile or saved template metrics come first."""
    metrics: list[MetricSpec] = []
    if device["profile"]:
        if templates and device["profile"] in templates:
            metrics = [MetricSpec(**m) for m in templates[device["profile"]]]
        else:
            metrics = [MetricSpec(**m) for m in profiles.metrics_for(device["profile"])]
    metrics += [MetricSpec(**m) for m in device["metrics"]]
    snmp = SnmpTarget(host=device["host"], version=device["version"], community=device["community"],
                      port=device["port"], timeout=device["timeout"], retries=device["retries"])
    return TargetSpec(name=device["name"], snmp=snmp, metrics=metrics)


class DeviceStore:
    def __init__(self, path: str, reserved_names: set[str] = frozenset()):
        self.path = path
        self.reserved = set(reserved_names)
        self._lock = threading.Lock()
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        if not os.path.exists(path):
            # Create the file private to the owner before SQLite writes secrets into it.
            os.close(os.open(path, os.O_CREAT | os.O_WRONLY, 0o600))
        self._db = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA + SETTINGS_SCHEMA + AGENTS_SCHEMA + TEMPLATES_SCHEMA)
        self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ------------------------------------------------------------ agents

    @staticmethod
    def _token_hash(token: str) -> str:
        import hashlib
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def list_agents(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute("SELECT name, created_at FROM agents ORDER BY name").fetchall()
        return [{"name": r["name"], "created_at": r["created_at"]} for r in rows]

    def create_agent(self, name: str) -> str:
        """Create an agent and return its token. The token is never stored, only its hash."""
        import secrets
        if not NAME_RE.match(name):
            raise StoreError("name: 1 to 63 letters, digits, '.', '_' or '-', starting with a letter or digit")
        token = secrets.token_urlsafe(32)
        with self._lock:
            try:
                self._db.execute("INSERT INTO agents (name, token_hash, created_at) VALUES (?,?,?)",
                                 (name, self._token_hash(token), int(time.time())))
                self._db.commit()
            except sqlite3.IntegrityError:
                raise StoreError(f"name: an agent named {name!r} already exists")
        return token

    def delete_agent(self, name: str) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM agents WHERE name = ?", (name,))
            self._db.commit()
        return cur.rowcount > 0

    def agent_for_token(self, token: str) -> str | None:
        if not token:
            return None
        with self._lock:
            row = self._db.execute("SELECT name FROM agents WHERE token_hash = ?", (self._token_hash(token),)).fetchone()
        return row["name"] if row else None

    # ------------------------------------------------------------ settings

    def get_setting(self, key: str) -> str | None:
        with self._lock:
            row = self._db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self._db.execute("INSERT INTO settings (key, value) VALUES (?, ?)"
                             " ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
            self._db.commit()

    def set_setting_if_absent(self, key: str, value: str) -> bool:
        """Store a value only when the key is not set yet. Returns True when it was stored."""
        with self._lock:
            cur = self._db.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (key, value))
            self._db.commit()
        return cur.rowcount == 1

    # ------------------------------------------------------------ queries

    def list(self, *, reveal: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute("SELECT * FROM devices ORDER BY name").fetchall()
        return [_row_to_device(r, reveal=reveal) for r in rows]

    def get(self, name: str, *, reveal: bool = False) -> dict[str, Any] | None:
        with self._lock:
            row = self._db.execute("SELECT * FROM devices WHERE name = ?", (name,)).fetchone()
        return _row_to_device(row, reveal=reveal) if row else None

    def targets(self) -> list[TargetSpec]:
        """Enabled devices as poll targets (called every poll cycle)."""
        tpl = self.template_metrics()
        return [device_to_target(d, tpl) for d in self.list(reveal=True) if d["enabled"]]

    def template_metrics(self) -> dict[str, list[dict]]:
        return {t["name"]: t["metrics"] for t in self.list_templates()}

    def device_target(self, name: str) -> TargetSpec | None:
        dev = self.get(name, reveal=True)
        return device_to_target(dev, self.template_metrics()) if dev else None

    # ------------------------------------------------------------ templates (saved metric sets)

    def list_templates(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute("SELECT name, description, metrics, created_at FROM templates ORDER BY name").fetchall()
        return [{"name": r["name"], "description": r["description"], "metrics": json.loads(r["metrics"]),
                 "created_at": r["created_at"]} for r in rows]

    def create_template(self, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name", "")).strip()
        if not NAME_RE.match(name):
            raise StoreError("name: 1 to 63 letters, digits, '.', '_' or '-', starting with a letter or digit")
        if name in profiles.names():
            raise StoreError(f"name: {name!r} is a built-in profile")
        raw = data.get("metrics", [])
        if not isinstance(raw, list) or not raw or len(raw) > 50:
            raise StoreError("metrics: a list of 1 to 50 metric definitions")
        try:
            metrics = [_metric_dict(_parse_metric(m, "template metric")) for m in raw]
        except (ConfigError, TypeError, KeyError, ValueError, AttributeError) as exc:
            raise StoreError(f"metrics: {exc}") from exc
        description = str(data.get("description", ""))[:200]
        with self._lock:
            try:
                self._db.execute("INSERT INTO templates (name, description, metrics, created_at) VALUES (?,?,?,?)",
                                 (name, description, json.dumps(metrics), int(time.time())))
                self._db.commit()
            except sqlite3.IntegrityError:
                raise StoreError(f"name: template {name!r} already exists")
        return {"name": name, "description": description, "metrics": metrics}

    def delete_template(self, name: str) -> bool:
        with self._lock:
            used = self._db.execute("SELECT COUNT(*) FROM devices WHERE profile = ?", (name,)).fetchone()[0]
            if used:
                raise StoreError(f"template {name!r} is used by {used} device(s); change those devices first")
            cur = self._db.execute("DELETE FROM templates WHERE name = ?", (name,))
            self._db.commit()
        return cur.rowcount > 0

    # ------------------------------------------------------------ changes

    def create(self, data: dict[str, Any]) -> dict[str, Any]:
        clean = validate_device(data, reserved=self.reserved, templates=set(self.template_metrics()))
        now = int(time.time())
        with self._lock:
            try:
                self._db.execute(
                    "INSERT INTO devices (name, host, version, port, community, profile, metrics, timeout, retries, enabled, created_at, updated_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (clean["name"], clean["host"], clean["version"], clean["port"], clean["community"],
                     clean["profile"], json.dumps(clean["metrics"]), clean["timeout"], clean["retries"],
                     int(clean["enabled"]), now, now),
                )
                self._db.commit()
            except sqlite3.IntegrityError:
                raise StoreError(f"name: {clean['name']!r} already exists")
        return self.get(clean["name"])  # type: ignore[return-value]

    def update(self, name: str, data: dict[str, Any]) -> dict[str, Any]:
        current = self.get(name, reveal=True)
        if current is None:
            raise KeyError(name)
        if "name" in data and data["name"] != name:
            raise StoreError("name: renaming is not supported; create a new device instead")
        clean = validate_device({k: v for k, v in data.items() if k in FIELDS}, partial=True,
                                templates=set(self.template_metrics()))
        merged = {**current, **clean}
        if not merged["community"]:
            raise StoreError("community: required")
        if not merged["profile"] and not merged["metrics"]:
            raise StoreError("metrics: choose a profile or add at least one metric")
        with self._lock:
            self._db.execute(
                "UPDATE devices SET host=?, version=?, port=?, community=?, profile=?, metrics=?, timeout=?,"
                " retries=?, enabled=?, updated_at=? WHERE name=?",
                (merged["host"], merged["version"], merged["port"], merged["community"], merged["profile"],
                 json.dumps(merged["metrics"]), merged["timeout"], merged["retries"], int(merged["enabled"]),
                 int(time.time()), name),
            )
            self._db.commit()
        return self.get(name)  # type: ignore[return-value]

    def delete(self, name: str) -> bool:
        with self._lock:
            cur = self._db.execute("DELETE FROM devices WHERE name = ?", (name,))
            self._db.commit()
        return cur.rowcount > 0
