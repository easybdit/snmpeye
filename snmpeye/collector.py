"""Poll SNMP targets in the background and keep the latest samples."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from . import snmp
from .config import Config, MetricSpec, TargetSpec

log = logging.getLogger("snmpeye.collector")


@dataclass(frozen=True)
class Sample:
    metric: str
    labels: tuple[tuple[str, str], ...]  # sorted (name, value) pairs
    value: float
    kind: str  # "gauge" or "counter"


@dataclass
class TargetResult:
    name: str
    up: bool
    error: str = ""
    samples: list[Sample] = field(default_factory=list)
    checked_at: float = 0.0


def _poll_metric(target: TargetSpec, metric: MetricSpec) -> list[Sample]:
    if not metric.walk:
        raw = snmp.get(target.snmp, metric.oid)
        if snmp.is_missing(raw):
            return []  # the device answers but does not have this value; it is still up
        return [Sample(metric.name, (), snmp.parse_number(raw) * metric.scale, metric.type)]
    samples = []
    for index, raw in snmp.walk(target.snmp, metric.oid).items():
        try:
            value = snmp.parse_number(raw) * metric.scale
        except snmp.SnmpError:
            continue  # skip rows that are not numeric (for example "No Such Instance")
        samples.append(Sample(metric.name, ((metric.label, index),), value, metric.type))
    return samples


def poll_target(target: TargetSpec) -> TargetResult:
    """Poll every metric of one target. Any SNMP error marks the target down."""
    now = time.time()
    samples: list[Sample] = []
    try:
        for metric in target.metrics:
            samples.extend(_poll_metric(target, metric))
    except snmp.SnmpError as exc:
        log.warning("target %s down: %s", target.name, exc)
        return TargetResult(target.name, up=False, error=str(exc), checked_at=now)
    return TargetResult(target.name, up=True, samples=samples, checked_at=now)


class Collector:
    """Runs poll_target for every target on an interval in a daemon thread."""

    def __init__(self, config: Config, history=None, targets=None, on_results=None):
        self._config = config
        self._history = history
        # Called every cycle: returns the current targets (config file + database devices).
        self._targets = targets or (lambda: list(config.targets))
        self._on_results = on_results  # called after every cycle with the list of results
        self._lock = threading.Lock()
        self._results: dict[str, TargetResult] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def snapshot(self) -> list[TargetResult]:
        with self._lock:
            return [self._results[t.name] for t in self._targets() if t.name in self._results]

    def target_names(self) -> list[str]:
        return [t.name for t in self._targets()]

    def poll_once(self) -> None:
        targets = self._targets()
        if not targets:
            return
        workers = max(1, min(self._config.server.workers, len(targets)))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(poll_target, targets))
        with self._lock:
            for result in results:
                self._results[result.name] = result
        if self._history is not None:
            for result in results:
                self._history.record("up", {"target": result.name}, result.checked_at, 1.0 if result.up else 0.0)
                for s in result.samples:
                    self._history.record(s.metric, {"target": result.name, **dict(s.labels)},
                                         result.checked_at, s.value)
        if self._on_results is not None:
            self._on_results(results)

    def _loop(self) -> None:
        interval = self._config.server.interval
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                self.poll_once()
            except Exception:  # keep the loop alive whatever happens
                log.exception("collector cycle failed")
            wait = max(0.0, interval - (time.monotonic() - started))
            self._stop.wait(wait)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="snmpeye-collector", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
