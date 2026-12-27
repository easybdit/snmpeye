"""Push agent for Linux hosts: reads /proc and sends values to the server.

The host connects out to the server, so it works behind NAT and firewalls.
Only the standard library is used.
"""

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request

log = logging.getLogger("snmpeye.agent")

MAX_METRICS = 100


def _meminfo(path: str = "/proc/meminfo") -> dict[str, float]:
    values: dict[str, float] = {}
    with open(path, encoding="ascii") as fh:
        for line in fh:
            key, _, rest = line.partition(":")
            parts = rest.split()
            if parts:
                values[key.strip()] = float(parts[0]) * 1024  # kB -> bytes
    return values


def collect(root: str = "/", proc: str = "/proc") -> dict[str, float]:
    """Return a flat {metric name: value} dict for this host."""
    metrics: dict[str, float] = {}
    with open(os.path.join(proc, "loadavg"), encoding="ascii") as fh:
        load1, load5, load15 = (float(x) for x in fh.read().split()[:3])
    metrics["load1"] = load1
    metrics["load5"] = load5
    metrics["load15"] = load15

    mem = _meminfo(os.path.join(proc, "meminfo"))
    if "MemTotal" in mem and "MemAvailable" in mem:
        metrics["memory_total_bytes"] = mem["MemTotal"]
        metrics["memory_available_bytes"] = mem["MemAvailable"]

    st = os.statvfs(root)
    total = st.f_blocks * st.f_frsize
    free = st.f_bavail * st.f_frsize
    metrics["disk_total_bytes"] = float(total)
    metrics["disk_used_bytes"] = float(total - st.f_bfree * st.f_frsize)
    metrics["disk_available_bytes"] = float(free)
    return metrics


def build_payload(metrics: dict[str, float]) -> bytes:
    if len(metrics) > MAX_METRICS:
        raise ValueError(f"too many metrics: {len(metrics)} > {MAX_METRICS}")
    return json.dumps({"ts": int(time.time()), "metrics": metrics}).encode("utf-8")


def send(server_url: str, token: str, metrics: dict[str, float], timeout: float = 10.0) -> None:
    body = build_payload(metrics)
    req = urllib.request.Request(
        server_url.rstrip("/") + "/api/ingest",
        data=body,
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (URL is configured by the admin)
        if resp.status != 200:
            raise RuntimeError(f"server answered {resp.status}")


def run(server_url: str, token: str, interval: int, once: bool = False) -> None:
    while True:
        try:
            send(server_url, token, collect())
            log.info("sent metrics to %s", server_url)
        except (OSError, urllib.error.URLError, RuntimeError, ValueError) as exc:
            log.warning("send failed: %s", exc)
            if once:
                raise
        if once:
            return
        time.sleep(interval)
