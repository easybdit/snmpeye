"""Graph presets: named, reusable ways to draw a set of metrics (like Cacti graph templates).

Built-in presets ship with SNMPeye. Custom presets are validated with
`validate_preset` before they are stored, so the browser can trust their shape.
"""

from __future__ import annotations

import math
import re

NAME_RE = re.compile(r"[A-Za-z0-9._-]{1,63}")
METRIC_RE = re.compile(r"[a-z][a-z0-9_]{0,63}")
COLOR_RE = re.compile(r"#[0-9a-fA-F]{6}")
KINDS = ("line", "area")
# separate: one graph per metric. combined: all metrics in one graph.
# per_index: like combined, with one graph for each interface (or other label value).
LAYOUTS = ("separate", "combined", "per_index")
MAX_CUSTOM = 100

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
    "interface-bandwidth": {
        "name": "interface-bandwidth",
        "title": "Interface bandwidth",
        "description": "Inbound and outbound bits per second, one graph per interface.",
        "metrics": ["if_in_octets", "if_out_octets"],
        "unit": "bit/s",
        "rate": True,
        "kind": "area",
        "layout": "per_index",
        "styles": {"if_in_octets": {"label": "In", "color": "#15803d", "factor": 8},
                   "if_out_octets": {"label": "Out", "color": "#3b6fe0", "factor": 8}},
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

    kind = data.get("kind", "line")
    if kind not in KINDS:
        raise ValueError(f"kind: must be one of {', '.join(KINDS)}")
    layout = data.get("layout", "separate")
    if layout not in LAYOUTS:
        raise ValueError(f"layout: must be one of {', '.join(LAYOUTS)}")

    return {
        "name": name,
        "title": title,
        "description": description,
        "metrics": clean_metrics,
        "unit": unit,
        "rate": rate,
        "kind": kind,
        "layout": layout,
        "styles": _styles(data.get("styles", {}), clean_metrics),
    }


def _styles(raw: object, metrics: list[str]) -> dict[str, dict]:
    """Optional label, colour and factor per metric."""
    if not isinstance(raw, dict):
        raise ValueError("styles: must be an object of metric name to style")
    out = {}
    for metric, style in raw.items():
        if metric not in metrics:
            raise ValueError(f"styles: {metric!r} is not in the metric list")
        if not isinstance(style, dict):
            raise ValueError(f"styles: {metric!r} must be an object")
        color = style.get("color", "")
        if not isinstance(color, str) or (color and not COLOR_RE.fullmatch(color)):
            raise ValueError(f"styles: the colour of {metric!r} must look like #3b6fe0")
        factor = style.get("factor", 1)
        if isinstance(factor, bool) or not isinstance(factor, (int, float)) or not math.isfinite(factor) or factor == 0:
            raise ValueError(f"styles: the factor of {metric!r} must be a number other than 0")
        out[metric] = {"label": _text({"label": style.get("label", "")}, "label", 40), "color": color, "factor": factor}
    return out


def all_presets(custom: list[dict]) -> list[dict]:
    """Built-in presets first, then custom ones; each gets a `builtin` flag."""
    defaults = {"kind": "line", "layout": "separate", "styles": {}}  # presets saved by older versions lack these
    out = [{**defaults, **p, "builtin": True} for p in BUILTIN_PRESETS.values()]
    out.extend({**defaults, **p, "builtin": False} for p in custom)
    return out


def find_preset(name: str, custom: list[dict]) -> dict | None:
    """Look a preset up by name among built-in and custom presets."""
    for preset in all_presets(custom):
        if preset["name"] == name:
            return preset
    return None
