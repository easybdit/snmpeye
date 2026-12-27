"""Graph presets: named, reusable ways to draw a set of metrics (like Cacti graph templates).

Built-in presets ship with SNMPeye. Custom presets are validated with
`validate_preset` before they are stored, so the browser can trust their shape.
"""

from __future__ import annotations

import re

NAME_RE = re.compile(r"[A-Za-z0-9._-]{1,63}")
METRIC_RE = re.compile(r"[a-z][a-z0-9_]{0,63}")

BUILTIN_PRESETS: dict[str, dict] = {
    "interface-traffic": {
        "name": "interface-traffic",
        "title": "Interface traffic",
        "description": "Inbound and outbound octets per second on an interface.",
        "metrics": ["if_in_octets", "if_out_octets"],
        "unit": "bytes/s",
        "rate": True,
        "kind": "line",
    },
    "interface-errors": {
        "name": "interface-errors",
        "title": "Interface errors",
        "description": "Inbound and outbound errors per second on an interface.",
        "metrics": ["if_in_errors", "if_out_errors"],
        "unit": "errors/s",
        "rate": True,
        "kind": "line",
    },
    "system-uptime": {
        "name": "system-uptime",
        "title": "Uptime",
        "description": "System uptime in seconds.",
        "metrics": ["sys_uptime_seconds"],
        "unit": "s",
        "rate": False,
        "kind": "line",
    },
    "host-resources": {
        "name": "host-resources",
        "title": "Host resources",
        "description": "Load average, available memory and used disk space of a host.",
        "metrics": ["host_load1", "host_memory_available_bytes", "host_disk_used_bytes"],
        "unit": "",
        "rate": False,
        "kind": "line",
    },
}


def _text(data: dict, field: str, max_len: int, min_len: int = 0) -> str:
    value = data.get(field)
    if not isinstance(value, str):
        raise ValueError(f"{field}: must be a string")
    value = value.strip()
    if len(value) < min_len:
        raise ValueError(f"{field}: must be at least {min_len} characters")
    if len(value) > max_len:
        raise ValueError(f"{field}: must be at most {max_len} characters")
    return value


def validate_preset(data: dict, known_metrics: set[str]) -> dict:
    """Check a custom preset and return a clean copy. Raises ValueError naming the bad field."""
    if not isinstance(data, dict):
        raise ValueError("preset: must be an object")

    name = data.get("name")
    if not isinstance(name, str) or not NAME_RE.fullmatch(name):
        raise ValueError("name: must be 1-63 letters, digits, '.', '_' or '-'")
    if name in BUILTIN_PRESETS:
        raise ValueError("name: is reserved for a built-in preset")

    title = _text(data, "title", 80, min_len=1)
    description = _text(data, "description", 200)
    unit = _text(data, "unit", 12)

    metrics = data.get("metrics")
    if not isinstance(metrics, list) or not 1 <= len(metrics) <= 12:
        raise ValueError("metrics: must be a list of 1-12 metric names")
    clean_metrics = []
    for metric in metrics:
        if not isinstance(metric, str):
            raise ValueError("metrics: every metric must be a string")
        # Known metrics pass; otherwise a plain name (host_* names match the same pattern).
        if metric not in known_metrics and not METRIC_RE.fullmatch(metric):
            raise ValueError(f"metrics: invalid metric name {metric!r}")
        clean_metrics.append(metric)

    rate = data.get("rate")
    if not isinstance(rate, bool):
        raise ValueError("rate: must be true or false")

    return {
        "name": name,
        "title": title,
        "description": description,
        "metrics": clean_metrics,
        "unit": unit,
        "rate": rate,
        "kind": "line",
    }


def all_presets(custom: list[dict]) -> list[dict]:
    """Built-in presets first, then custom ones; each gets a `builtin` flag."""
    out = [{**p, "builtin": True} for p in BUILTIN_PRESETS.values()]
    out.extend({**p, "builtin": False} for p in custom)
    return out


def find_preset(name: str, custom: list[dict]) -> dict | None:
    """Look a preset up by name among built-in and custom presets."""
    for preset in all_presets(custom):
        if preset["name"] == name:
            return preset
    return None
