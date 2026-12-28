"""Load and validate the TOML configuration."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field

from .snmp import SnmpTarget

VALID_TYPES = {"gauge", "counter"}


class ConfigError(Exception):
    """The configuration file is missing a value or has a wrong value."""


@dataclass(frozen=True)
class MetricSpec:
    name: str
    oid: str
    type: str = "gauge"
    scale: float = 1.0
    walk: bool = False  # True: one sample per row (for example per interface)
    label: str = "index"  # label name used for walk rows
    label_oid: str = ""  # column that holds the label's text (a sensor name); empty: the row index
    where_oid: str = ""  # keep only rows whose value in this column equals `where`
    where: str = ""


@dataclass(frozen=True)
class TargetSpec:
    name: str
    snmp: SnmpTarget
    metrics: list[MetricSpec] = field(default_factory=list)


@dataclass(frozen=True)
class ServerSpec:
    listen_host: str = "127.0.0.1"
    listen_port: int = 9810
    interval: int = 60
    workers: int = 8
    history_points: int = 360  # values kept per series (360 x 60 s = 6 hours by default)
    serve_ui: bool = True
    ui_dir: str = ""  # empty: find the UI automatically
    discovery_networks: tuple = ()  # networks a scan may cover; empty = any (set this in production)
    database: str = ""  # SQLite file for devices added in the UI/API; empty: config file only
    require_login: bool = False  # True: reading the API needs a sign-in too, not only changes
    admin_token: str = ""  # from the environment (admin_token_env); empty: changes via API/UI are refused
    agent_tokens: dict[str, str] = field(default_factory=dict)  # host name -> token
    trap_listen: str = ""  # "address:port" for SNMP traps; empty: the receiver is off
    trap_community: str = ""  # from the environment (trap_community_env); empty: any community
    trap_accept_unknown: bool = False  # also keep traps from addresses that are not known devices
    trap_notify: tuple = ()  # trap names or OIDs that send a notification


@dataclass(frozen=True)
class Config:
    server: ServerSpec
    targets: list[TargetSpec]
    alerts: list[dict] = field(default_factory=list)  # validated in alerts.build_rules
    notifiers: list[dict] = field(default_factory=list)  # built in alerts.build_notifiers


def _secret(table: dict, key: str, env_key: str, where: str, default: str = "") -> str:
    """Read a secret from the config, or from the environment named by env_key."""
    if env_key in table:
        env_name = table[env_key]
        value = os.environ.get(env_name)
        if value is None:
            raise ConfigError(f"{where}: environment variable {env_name} is not set")
        return value
    return str(table.get(key, default))


def _parse_metric(raw: dict, where: str) -> MetricSpec:
    try:
        name = str(raw["name"])
        oid = str(raw["oid"]).strip(".")
    except KeyError as exc:
        raise ConfigError(f"{where}: metric needs 'name' and 'oid' ({exc})") from exc
    mtype = str(raw.get("type", "gauge"))
    if mtype not in VALID_TYPES:
        raise ConfigError(f"{where}: type must be gauge or counter, got {mtype!r}")
    return MetricSpec(
        name=name,
        oid=oid,
        type=mtype,
        scale=float(raw.get("scale", 1.0)),
        walk=bool(raw.get("walk", False)),
        label=str(raw.get("label", "index")),
        label_oid=str(raw.get("label_oid", "")).strip("."),
        where_oid=str(raw.get("where_oid", "")).strip("."),
        where=str(raw.get("where", "")),
    )


def _parse_target(raw: dict, index: int) -> TargetSpec:
    where = f"target #{index + 1}"
    try:
        name = str(raw["name"])
        host = str(raw["host"])
    except KeyError as exc:
        raise ConfigError(f"{where}: needs 'name' and 'host' ({exc})") from exc
    where = f"target {name!r}"
    version = str(raw.get("version", "2c"))
    snmp = SnmpTarget(
        host=host,
        version=version,
        community=_secret(raw, "community", "community_env", where, "public") if version != "3" else "",
        port=int(raw.get("port", 161)),
        timeout=float(raw.get("timeout", 2.0)),
        retries=int(raw.get("retries", 1)),
        user=str(raw.get("user", "")),
        auth_protocol=str(raw.get("auth_protocol", "")),
        auth_pass=_secret(raw, "auth_pass", "auth_pass_env", where) if raw.get("auth_pass_env") or raw.get("auth_pass") else "",
        priv_protocol=str(raw.get("priv_protocol", "")),
        priv_pass=_secret(raw, "priv_pass", "priv_pass_env", where) if raw.get("priv_pass_env") or raw.get("priv_pass") else "",
    )
    from . import profiles

    profile = raw.get("profile")
    profile_metrics: list[dict] = []
    if profile is not None:
        try:
            profile_metrics = profiles.metrics_for(str(profile))
        except KeyError as exc:
            known = ", ".join(profiles.names())
            raise ConfigError(f"{where}: unknown profile {profile!r} (known: {known})") from exc
    metrics = [_parse_metric(m, where) for m in profile_metrics + list(raw.get("metric", []))]
    if not metrics:
        raise ConfigError(f"{where}: needs a profile or at least one [[target.metric]]")
    return TargetSpec(name=name, snmp=snmp, metrics=metrics)


def parse_listen(text: str) -> tuple[str, int]:
    """Split "0.0.0.0:1162" or "[::]:1162" into address and port."""
    host, _, port = text.rpartition(":")
    if not host or not port.isdigit() or not 0 <= int(port) <= 65535:
        raise ConfigError(f'server.trap_listen: must be "address:port", got {text!r}')
    return host.strip("[]"), int(port)


def load(path: str) -> Config:
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError as exc:
        raise ConfigError(f"config file not found: {path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"config is not valid TOML: {exc}") from exc

    srv = data.get("server", {})
    server = ServerSpec(
        listen_host=str(srv.get("listen_host", "127.0.0.1")),
        listen_port=int(srv.get("listen_port", 9810)),
        interval=int(srv.get("interval", 60)),
        workers=int(srv.get("workers", 8)),
        history_points=int(srv.get("history_points", 360)),
        serve_ui=bool(srv.get("serve_ui", True)),
        ui_dir=str(srv.get("ui_dir", "")),
        discovery_networks=tuple(str(x) for x in srv.get("discovery_networks", [])),
        database=str(srv.get("database", "")),
        require_login=bool(srv.get("require_login", False)),
        admin_token=os.environ.get(str(srv.get("admin_token_env", "SNMPEYE_ADMIN_TOKEN")), ""),
        agent_tokens={
            str(a["name"]): _secret(a, "token", "token_env", f"agent {a.get('name')!r}")
            for a in data.get("agent", [])
        },
        trap_listen=str(srv.get("trap_listen", "")),
        trap_community=_secret(srv, "trap_community", "trap_community_env", "server"),
        trap_accept_unknown=bool(srv.get("trap_accept_unknown", False)),
        trap_notify=tuple(str(x) for x in srv.get("trap_notify", [])),
    )
    if server.trap_listen:
        parse_listen(server.trap_listen)
        if not server.database:
            raise ConfigError("server.trap_listen needs [server] database, where traps are stored")
    if server.require_login and not server.database:
        raise ConfigError("server.require_login needs [server] database, where the accounts are stored")
    if server.interval < 5:
        raise ConfigError("server.interval must be at least 5 seconds")

    targets = [_parse_target(t, i) for i, t in enumerate(data.get("target", []))]
    names = [t.name for t in targets]
    if len(names) != len(set(names)):
        raise ConfigError("target names must be unique")
    alerts = list(data.get("alert", []))
    notifiers = list(data.get("notifier", []))
    for i, rule in enumerate(alerts):
        for key in ("name", "metric", "op", "threshold"):
            if key not in rule:
                raise ConfigError(f"alert #{i + 1}: missing '{key}'")
    return Config(server=server, targets=targets, alerts=alerts, notifiers=notifiers)
