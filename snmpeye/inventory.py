"""Per-device inventory summary for the admin dashboard.

Pure apart from the history read. Never includes credentials or communities.
"""

from __future__ import annotations

from typing import Any


def _device_result(results: list, name: str):
    for result in results:
        if getattr(result, "name", None) == name:
            return result
    return None


def _interfaces(samples: list) -> int:
    seen = set()
    for sample in samples:
        if sample.metric != "if_in_octets":
            continue
        for label_name, label_value in sample.labels:
            if label_name == "ifIndex":
                seen.add(label_value)
    return len(seen)


def _cpu_percent(samples: list) -> float | None:
    values = [float(s.value) for s in samples if s.metric == "cpu_load_percent"]
    if not values:
        return None
    return sum(values) / len(values)


def _uptime_seconds(samples: list) -> float | None:
    for sample in samples:
        if sample.metric == "sys_uptime_seconds":
            return float(sample.value)
    return None


def _availability_percent(history, name: str, now: float, window: float) -> float | None:
    if history is None:
        return None
    try:
        series = history.query("up", {"target": name}, since=now - window)
    except Exception:
        return None
    total = 0
    up_points = 0
    for item in series or []:
        for point in item.get("points", []):
            total += 1
            if float(point[1]) >= 1:
                up_points += 1
    if total == 0:
        return None
    return up_points * 100.0 / total


def build_inventory(devices: list[dict], results: list, history, now: float,
                    window: float = 86400.0) -> list[dict]:
    """One summary dict per device, in the order given."""
    rows: list[dict[str, Any]] = []
    for device in devices:
        name = device.get("name")
        result = _device_result(results, name)
        polled = result is not None
        samples = list(getattr(result, "samples", None) or []) if polled else []
        rows.append({
            "name": name,
            "host": device.get("host"),
            "profile": device.get("profile"),
            "enabled": device.get("enabled"),
            "polled": polled,
            "up": bool(result.up) if polled else None,
            "last_poll": int(result.checked_at or 0) if polled else 0,
            "error": (getattr(result, "error", "") or "") if polled else "",
            "interfaces": _interfaces(samples),
            "cpu_percent": _cpu_percent(samples),
            "uptime_seconds": _uptime_seconds(samples),
            "availability_percent": _availability_percent(history, name, now, window),
        })
    return rows


def inventory_summary(rows: list[dict]) -> dict:
    """Counts over the rows returned by build_inventory."""
    return {
        "total": len(rows),
        "polled": sum(1 for r in rows if r.get("polled")),
        "up": sum(1 for r in rows if r.get("up") is True),
        "down": sum(1 for r in rows if r.get("polled") and r.get("up") is False),
        "not_polled": sum(1 for r in rows if not r.get("polled")),
        "enabled": sum(1 for r in rows if r.get("enabled")),
    }
