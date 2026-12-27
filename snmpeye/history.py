"""In-memory history of recent values, so graphs work without Prometheus.

Each series (metric + labels) keeps its last `max_points` values in a ring
buffer. Memory is bounded: at most `max_series` series are kept, and new
series beyond that limit are counted as dropped instead of growing memory.
Prometheus remains the place for long-term storage.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass, field


@dataclass
class _Series:
    metric: str
    labels: dict[str, str]
    points: deque = field(default_factory=deque)  # (timestamp, value), oldest first


class History:
    def __init__(self, max_points: int = 360, max_series: int = 20000):
        if max_points < 2:
            raise ValueError("max_points must be at least 2")
        self.max_points = max_points
        self.max_series = max_series
        self.dropped_series = 0
        self._lock = threading.Lock()
        self._series: dict[tuple[str, tuple], _Series] = {}

    def record(self, metric: str, labels: dict[str, str], timestamp: float, value: float) -> None:
        key = (metric, tuple(sorted(labels.items())))
        with self._lock:
            series = self._series.get(key)
            if series is None:
                if len(self._series) >= self.max_series:
                    self.dropped_series += 1
                    return
                series = _Series(metric, dict(labels), deque(maxlen=self.max_points))
                self._series[key] = series
            series.points.append((float(timestamp), float(value)))

    def series(self) -> list[dict]:
        """Every known series, without points: metric and labels only."""
        with self._lock:
            return [{"metric": s.metric, "labels": dict(s.labels)} for s in self._series.values()]

    def query(self, metric: str, filters: dict[str, str] | None = None,
              since: float = 0.0) -> list[dict]:
        """Series named `metric` whose labels contain every filter, with points at or after `since`."""
        filters = filters or {}
        out = []
        with self._lock:
            for s in self._series.values():
                if s.metric != metric:
                    continue
                if any(s.labels.get(k) != v for k, v in filters.items()):
                    continue
                points = [[ts, v] for ts, v in s.points if ts >= since]
                out.append({"labels": dict(s.labels), "points": points})
        out.sort(key=lambda item: sorted(item["labels"].items()))
        return out

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {"series": len(self._series), "dropped_series": self.dropped_series,
                    "max_points": self.max_points, "max_series": self.max_series}
