"""Network discovery: find SNMP devices in an address range.

How it works:
  1. The admin gives an address range (CIDR or start-end) and a list of SNMP communities.
  2. Each address is asked, with each community in turn, for its system name, description
     and sysObjectID. The first community that answers is used.
  3. The result suggests a device name, a metric profile and the vendor (from the
     sysObjectID enterprise number). Nothing is added until the admin chooses.

Safety:
  - Only admins can start a scan (the API checks this).
  - The admin must confirm they are allowed to scan the network.
  - At most MAX_ADDRESSES addresses per scan.
  - Communities are used for the scan only. They are never stored and never returned.
"""

from __future__ import annotations

import ipaddress
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from . import snmp

MAX_ADDRESSES = 1024
MAX_COMMUNITIES = 10
MAX_CONCURRENCY = 32
KEEP_JOBS = 20
MAX_RUNNING_JOBS = 2  # more than this at once would load the server and the network

OID_SYS_DESCR = "1.3.6.1.2.1.1.1.0"
OID_SYS_NAME = "1.3.6.1.2.1.1.5.0"
OID_SYS_OBJECT_ID = "1.3.6.1.2.1.1.2.0"

# Enterprise numbers (IANA private enterprise registry) for vendors we can name.
VENDORS = {
    "9": "Cisco",
    "2011": "Huawei",
    "2636": "Juniper",
    "8072": "Net-SNMP (Linux)",
    "12356": "Fortinet",
    "14988": "MikroTik",
}


class DiscoveryError(ValueError):
    """The request is invalid. The message is safe to show the admin."""


class DiscoveryBusy(DiscoveryError):
    """Too many scans are running. Maps to HTTP 429."""


def expand_range(text: str, limit: int = MAX_ADDRESSES) -> list[str]:
    """Turn "10.0.0.0/24" or "10.0.0.1-10.0.0.50" into a list of addresses. Raises DiscoveryError."""
    text = (text or "").strip()
    if not text:
        raise DiscoveryError("range: enter a CIDR like 192.0.2.0/24 or a range like 192.0.2.10-192.0.2.40")
    try:
        if "-" in text:
            start_s, end_s = [p.strip() for p in text.split("-", 1)]
            start = ipaddress.ip_address(start_s)
            end = ipaddress.ip_address(end_s)
            if start.version != end.version or int(end) < int(start):
                raise DiscoveryError("range: the end address must be the same family and after the start")
            count = int(end) - int(start) + 1
            if count > limit:
                raise DiscoveryError(f"range: at most {limit} addresses per scan ({count} requested)")
            return [str(ipaddress.ip_address(int(start) + i)) for i in range(count)]
        net = ipaddress.ip_network(text, strict=False)
        # Count first, so a huge network is refused before any list is built.
        count = net.num_addresses - 2 if (net.version == 4 and net.num_addresses > 2) else net.num_addresses
        if count > limit:
            raise DiscoveryError(f"range: at most {limit} addresses per scan ({count} requested). Use a smaller range.")
        hosts = list(net.hosts()) if (net.version == 4 and net.num_addresses > 2) else list(net)
        return [str(h) for h in hosts]
    except ValueError as exc:
        if isinstance(exc, DiscoveryError):
            raise
        raise DiscoveryError("range: not a valid IP address, CIDR or range") from exc


def vendor_from_object_id(object_id: str) -> str:
    """Name the vendor from a sysObjectID such as .1.3.6.1.4.1.14988.1 (MikroTik)."""
    m = re.search(r"1\.3\.6\.1\.4\.1\.(\d+)", object_id or "")
    if not m:
        return ""
    return VENDORS.get(m.group(1), f"enterprise {m.group(1)}")


def suggest_profile(description: str) -> str:
    if "routeros" in (description or "").lower():
        return "mikrotik"
    return "linux-snmpd" if "linux" in (description or "").lower() else "standard-router"


def suggest_name(host: str, sys_name: str) -> str:
    base = sys_name.strip() if sys_name else ""
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip("-.")[:63]
    if not base or not re.match(r"^[A-Za-z0-9]", base):
        base = "device-" + host.replace(".", "-").replace(":", "-")
    return base[:63]


@dataclass
class Finding:
    host: str
    community_index: int  # index into the scan's community list; the community itself is not kept
    name: str
    sys_name: str
    description: str
    vendor: str
    profile: str


@dataclass
class Job:
    id: str
    range_text: str
    total: int
    created: float = field(default_factory=time.time)
    done: int = 0
    finished: bool = False
    error: str = ""
    findings: list[Finding] = field(default_factory=list)
    communities: list[str] = field(default_factory=list, repr=False)  # kept in memory while the scan runs

    def public(self) -> dict:
        return {
            "id": self.id,
            "range": self.range_text,
            "total": self.total,
            "done": self.done,
            "finished": self.finished,
            "error": self.error,
            "findings": [
                {"host": f.host, "community_index": f.community_index, "name": f.name, "sys_name": f.sys_name,
                 "description": f.description, "vendor": f.vendor, "profile": f.profile}
                for f in self.findings
            ],
        }


def probe(host: str, communities: list[str], timeout: float = 1.0) -> Finding | None:
    """Ask one address with each community. Returns the first device that answers, or None."""
    for index, community in enumerate(communities):
        target = snmp.SnmpTarget(host=host, version="2c", community=community, timeout=timeout, retries=0)
        try:
            object_id = snmp.get(target, OID_SYS_OBJECT_ID)
        except snmp.SnmpError:
            continue
        try:
            description = snmp.get(target, OID_SYS_DESCR)
        except snmp.SnmpError:
            description = ""
        try:
            sys_name = snmp.get(target, OID_SYS_NAME)
        except snmp.SnmpError:
            sys_name = ""
        return Finding(
            host=host,
            community_index=index,
            name=suggest_name(host, sys_name),
            sys_name=sys_name,
            description=description,
            vendor=vendor_from_object_id(object_id),
            profile=suggest_profile(description),
        )
    return None


class DiscoveryManager:
    """Runs scans in background threads and keeps the most recent results in memory."""

    def __init__(self, timeout: float = 1.0, allowed_networks: tuple = ()):
        self._timeout = timeout
        self._allowed = [ipaddress.ip_network(n, strict=False) for n in allowed_networks]
        self._lock = threading.Lock()
        self._jobs: dict[str, Job] = {}

    def start(self, range_text: str, communities: list[str], confirmed: bool) -> Job:
        if confirmed is not True:  # only a real JSON true counts, not the string "false"
            raise DiscoveryError("confirm: tick the box to confirm you are allowed to scan this network")
        clean = [c for c in communities if c]
        if not clean:
            raise DiscoveryError("communities: enter at least one SNMP community")
        if len(clean) > MAX_COMMUNITIES:
            raise DiscoveryError(f"communities: at most {MAX_COMMUNITIES} per scan")
        if any(len(c) > 128 or any(ch in c for ch in "\r\n\t") for c in clean):
            raise DiscoveryError("communities: each one up to 128 characters, no spaces or line breaks")
        addresses = expand_range(range_text)
        if self._allowed:
            for host in addresses:
                ip = ipaddress.ip_address(host)
                if not any(ip in net for net in self._allowed):
                    raise DiscoveryError(f"range: {host} is outside the networks this server may scan")
        with self._lock:
            running = sum(1 for j in self._jobs.values() if not j.finished)
        if running >= MAX_RUNNING_JOBS:
            raise DiscoveryBusy(f"busy: {running} scans are already running; wait for one to finish")
        job = Job(id=uuid.uuid4().hex[:12], range_text=range_text.strip(), total=len(addresses), communities=clean)
        with self._lock:
            self._jobs[job.id] = job
            for old in sorted(self._jobs.values(), key=lambda j: j.created)[:-KEEP_JOBS]:
                self._jobs.pop(old.id, None)
        threading.Thread(target=self._run, args=(job, addresses), name=f"discovery-{job.id}", daemon=True).start()
        return job

    def _run(self, job: Job, addresses: list[str]) -> None:
        def one(host: str) -> None:
            try:
                found = probe(host, job.communities, self._timeout)
            except Exception as exc:  # one bad address must not stop the scan
                found = None
                job.error = job.error or f"probe failed: {exc}"[:200]
            with self._lock:
                job.done += 1
                if found is not None:
                    job.findings.append(found)
        try:
            with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
                list(pool.map(one, addresses))
        finally:
            with self._lock:
                job.findings.sort(key=lambda f: ipaddress.ip_address(f.host))
                job.communities = []  # forget the communities as soon as the scan ends
                job.finished = True

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            return self._jobs.get(job_id)
