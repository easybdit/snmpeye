"""Availability per device over many days, from daily counts kept in the database.

Each poll adds one sample to the device's row for that UTC day. Polls made
during a maintenance window are left out, so planned work does not count.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone

from .reports import _text

MAX_DAYS = 366


def day_of(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%d")


def first_day(now: float, days: int) -> str:
    """The first UTC day of a period of `days` days that ends today."""
    return day_of((datetime.fromtimestamp(now, tz=timezone.utc) - timedelta(days=days - 1)).timestamp())


def build_sla(rows: list[dict], names: list[str], goal: float, interval: int) -> list[dict]:
    """One line per device in `names`. `rows` hold target, day, samples and up."""
    by_target: dict[str, list[dict]] = {name: [] for name in names}
    for row in rows:
        if row["target"] in by_target:
            by_target[row["target"]].append(row)
    out = []
    for name, days in by_target.items():
        samples = sum(d["samples"] for d in days)
        up = sum(d["up"] for d in days)
        percent = 100.0 * up / samples if samples else None
        worst = min(days, key=lambda d: d["up"] / d["samples"], default=None)
        out.append({
            "target": name,
            "days_with_data": len(days),
            "samples": samples,
            "percent": round(percent, 4) if percent is not None else None,
            "downtime_minutes": round((samples - up) * interval / 60, 1),
            "worst_day": worst["day"] if worst and worst["up"] < worst["samples"] else "",
            "worst_percent": round(100.0 * worst["up"] / worst["samples"], 4) if worst else None,
            "goal": goal,
            "meets_goal": percent >= goal if percent is not None else None,
            "daily": [{"day": d["day"], "percent": round(100.0 * d["up"] / d["samples"], 3)}
                      for d in sorted(days, key=lambda d: d["day"])],
        })
    # Worst first; devices without data last.
    out.sort(key=lambda r: (r["percent"] is None, r["percent"] or 0.0, r["target"]))
    return out


def sla_csv(report: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["device", "availability_percent", "goal_percent", "meets_goal", "downtime_minutes",
                     "worst_day_utc", "worst_day_percent", "days_with_data", "samples"])
    for r in report:
        writer.writerow([_text(r["target"]), "" if r["percent"] is None else r["percent"], r["goal"],
                         "" if r["meets_goal"] is None else ("yes" if r["meets_goal"] else "no"),
                         r["downtime_minutes"], r["worst_day"],
                         "" if r["worst_percent"] is None else r["worst_percent"], r["days_with_data"], r["samples"]])
    return buf.getvalue()
