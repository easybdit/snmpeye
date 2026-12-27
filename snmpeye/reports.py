"""CSV reports for admins and spreadsheets.

Input rows are the dicts produced by ``snmpeye.inventory.build_inventory``.
Missing keys are treated as empty; no credentials are ever written.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

HEADER = [
    "name",
    "host",
    "profile",
    "enabled",
    "state",
    "last_poll_utc",
    "interfaces",
    "cpu_percent",
    "uptime_hours",
    "availability_percent",
    "error",
]

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _text(value) -> str:
    """Text cell: None -> '', and neutralise spreadsheet formula injection."""
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


def _number(value, digits: int) -> str:
    """Numeric cell: never prefixed; empty when missing or not a number."""
    if value is None or isinstance(value, bool):
        return ""
    try:
        return f"{round(float(value), digits):.{digits}f}"
    except (TypeError, ValueError):
        return ""


def _state(row: dict) -> str:
    if row.get("polled") is False:
        return "not polled"
    up = row.get("up")
    if up is True:
        return "up"
    if up is False:
        return "down"
    return ""


def _last_poll(value) -> str:
    if not value or isinstance(value, bool):
        return ""
    try:
        stamp = float(value)
        return datetime.fromtimestamp(stamp, tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _interfaces(value) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return str(len(value))
    if isinstance(value, bool):
        return ""
    if isinstance(value, int):
        return str(value)
    return ""


def _enabled(value) -> str:
    if value is None:
        return ""
    return "true" if value else "false"


def _uptime_hours(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    try:
        return f"{float(value) / 3600:.1f}"
    except (TypeError, ValueError):
        return ""


def inventory_csv(rows: list[dict]) -> str:
    """Render inventory rows as CSV text (header first, CRLF line endings)."""
    buf = io.StringIO()
    writer = csv.writer(buf)  # default dialect: \r\n, QUOTE_MINIMAL
    writer.writerow(HEADER)
    for row in rows or []:
        row = row or {}
        writer.writerow([
            _text(row.get("name")),
            _text(row.get("host")),
            _text(row.get("profile")),
            _enabled(row.get("enabled")),
            _text(_state(row)),
            _last_poll(row.get("last_poll")),
            _interfaces(row.get("interfaces")),
            _number(row.get("cpu_percent"), 1),
            _uptime_hours(row.get("uptime_seconds")),
            _number(row.get("availability_percent"), 1),
            _text(row.get("error")),
        ])
    return buf.getvalue()


def csv_filename(now: float) -> str:
    """File name such as snmpeye-devices-20261227-1000.csv (UTC)."""
    return datetime.fromtimestamp(now, tz=timezone.utc).strftime(
        "snmpeye-devices-%Y%m%d-%H%M.csv"
    )
