"""Keeps the latest LLDP neighbours per device, refreshed in the background.

LLDP is walked less often than the normal polls (a full walk is larger and slower),
so the topology map reads this cache instead of walking on every page view.
"""

from __future__ import annotations

import logging
import threading
import time

from . import snmp, topology
from .lldp_collector import collect_lldp

log = logging.getLogger("snmpeye.topology")


class TopologyCache:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rows: dict[str, list[dict]] = {}
        self._checked: dict[str, float] = {}

    def update(self, name: str, rows: list[dict]) -> None:
        with self._lock:
            self._rows[name] = rows
            self._checked[name] = time.time()

    def forget(self, name: str) -> None:
        with self._lock:
            self._rows.pop(name, None)
            self._checked.pop(name, None)

    def snapshot(self) -> dict[str, list[dict]]:
        with self._lock:
            return {k: list(v) for k, v in self._rows.items()}

    def build(self, nodes: list[dict]) -> dict:
        """The map: nodes (name and up state) and the links between them."""
        edges = topology.topology_edges(self.snapshot())
        names = {n["name"] for n in nodes}
        for e in edges:
            for end in ("from", "to"):
                if e[end] and e[end] not in names:
                    names.add(e[end])
                    nodes.append({"name": e[end], "up": None})
        return {"nodes": nodes, "edges": edges}


def refresh_once(cache: TopologyCache, targets) -> None:
    """Walk LLDP on every target once. A device that fails keeps its last good data."""
    for target in targets:
        try:
            cache.update(target.name, collect_lldp(target.snmp))
        except snmp.SnmpError as exc:
            log.info("LLDP walk skipped for %s: %s", target.name, exc)
        except Exception:  # one bad device must not stop the others
            log.exception("LLDP walk failed for %s", target.name)


def run_loop(stop: threading.Event, cache: TopologyCache, provider, every: float) -> None:
    """Refresh every `every` seconds until stop is set. `provider()` returns the current targets."""
    while not stop.is_set():
        try:
            refresh_once(cache, provider())
        except Exception:
            log.exception("topology refresh cycle failed")
        stop.wait(every)
