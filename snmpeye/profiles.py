"""Ready-made metric sets (profiles) for common devices.

Only OIDs from published standards are used here:
  - MIB-II (RFC 1213) and IF-MIB (RFC 2863, 64-bit counters from RFC 2863 ifXTable)
  - HOST-RESOURCES-MIB (RFC 2790) for Linux and other hosts running snmpd
  - UCD-SNMP-MIB (net-snmp) for memory and disk on Linux

Vendor-specific OIDs need a real capture from the device first (see docs/profiles.md).
The `mikrotik` profile was checked on an RB3011UiAS on 2026-12-28. OLT, ONU, Huawei
and others are NOT here yet.

Each profile is a list of dicts with the same keys as [[target.metric]].
config.py turns them into MetricSpec objects.
"""

from __future__ import annotations

_INTERFACES = [
    {"name": "sys_uptime_seconds", "oid": "1.3.6.1.2.1.1.3.0", "scale": 0.01},
    {"name": "if_in_octets", "oid": "1.3.6.1.2.1.31.1.1.1.6", "type": "counter", "walk": True, "label": "ifIndex"},
    {"name": "if_out_octets", "oid": "1.3.6.1.2.1.31.1.1.1.10", "type": "counter", "walk": True, "label": "ifIndex"},
    {"name": "if_oper_status", "oid": "1.3.6.1.2.1.2.2.1.8", "walk": True, "label": "ifIndex"},
    {"name": "if_in_errors", "oid": "1.3.6.1.2.1.2.2.1.14", "type": "counter", "walk": True, "label": "ifIndex"},
    {"name": "if_out_errors", "oid": "1.3.6.1.2.1.2.2.1.20", "type": "counter", "walk": True, "label": "ifIndex"},
]

# MIKROTIK-MIB gauge table: one row per sensor, with its name, value and unit (1 = celsius).
_MTXR_GAUGE = "1.3.6.1.4.1.14988.1.1.3.100.1"

PROFILES: dict[str, dict] = {
    "standard-router": {
        "description": "Any router or switch with MIB-II and IF-MIB (uptime, interface traffic, status, errors).",
        "metrics": _INTERFACES,
    },
    "mikrotik": {
        "description": "MikroTik RouterOS: everything in standard-router, plus CPU, memory and temperature.",
        "metrics": _INTERFACES + [
            {"name": "cpu_load_percent", "oid": "1.3.6.1.2.1.25.3.3.1.2", "walk": True, "label": "cpu"},
            # hrStorage row 65536 is "main memory" on RouterOS, in units of 1024 bytes
            {"name": "memory_total_bytes", "oid": "1.3.6.1.2.1.25.2.3.1.5.65536", "scale": 1024.0},
            {"name": "memory_used_bytes", "oid": "1.3.6.1.2.1.25.2.3.1.6.65536", "scale": 1024.0},
            {"name": "temperature_celsius", "oid": _MTXR_GAUGE + ".3", "walk": True, "label": "sensor",
             "label_oid": _MTXR_GAUGE + ".2", "where_oid": _MTXR_GAUGE + ".4", "where": "1"},
        ],
    },
    "linux-snmpd": {
        "description": "A Linux server running snmpd (net-snmp): CPU, memory, load and disk.",
        "metrics": [
            {"name": "sys_uptime_seconds", "oid": "1.3.6.1.2.1.1.3.0", "scale": 0.01},
            {"name": "cpu_load_percent", "oid": "1.3.6.1.2.1.25.3.3.1.2", "walk": True, "label": "cpu"},
            {"name": "load1", "oid": "1.3.6.1.4.1.2021.10.1.3.1"},
            {"name": "load5", "oid": "1.3.6.1.4.1.2021.10.1.3.2"},
            {"name": "load15", "oid": "1.3.6.1.4.1.2021.10.1.3.3"},
            {"name": "memory_total_kb", "oid": "1.3.6.1.4.1.2021.4.5.0"},
            {"name": "memory_available_kb", "oid": "1.3.6.1.4.1.2021.4.6.0"},
            {"name": "disk_used_percent", "oid": "1.3.6.1.4.1.2021.9.1.9", "walk": True, "label": "disk"},
        ],
    },
}


def names() -> list[str]:
    return sorted(PROFILES)


def metrics_for(name: str) -> list[dict]:
    """Return a copy of the metric dicts for a profile. Raises KeyError for unknown names."""
    return [dict(m) for m in PROFILES[name]["metrics"]]
