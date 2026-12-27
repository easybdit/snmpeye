"""LLDP neighbour parsing from SNMP walk output, for the network map.

Reads LLDP-MIB lldpRemTable rows (OID prefix 1.0.8802.1.1.2.1.4.1.1) as
printed by ``snmpwalk -On``. Only the remote-side columns are used; no
community strings, tokens or passwords are read or emitted.
"""

import re

LLDP_PREFIX = "1.0.8802.1.1.2.1.4.1.1"

COL_CHASSIS = "5"    # lldpRemChassisId
COL_PORT_ID = "7"    # lldpRemPortId
COL_PORT_DESC = "8"  # lldpRemPortDesc
COL_SYS_NAME = "9"   # lldpRemSysName

_LINE = re.compile(r"^\s*\.?(\d+(?:\.\d+)*)\s*=\s*([A-Za-z][A-Za-z-]*):\s?(.*?)\s*$")
_FIELDS = {
    COL_CHASSIS: "remote_chassis",
    COL_PORT_ID: "remote_port",
    COL_PORT_DESC: "remote_port_desc",
    COL_SYS_NAME: "remote_sys_name",
}


def _unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    return value


def parse_lldp_walk(text: str) -> list[dict]:
    """Parse snmpwalk text into one dict per (time mark, local port, index) row.

    Rows without a remote sysName or chassis id are dropped. Missing fields
    are empty strings. Hex-STRING values are kept as hex text without prefix.
    """
    rows: dict[tuple, dict] = {}
    for line in text.splitlines():
        match = _LINE.match(line)
        if not match:
            continue
        oid, _type, raw = match.groups()
        parts = oid.split(".")
        prefix = LLDP_PREFIX.split(".")
        if parts[: len(prefix)] != prefix:
            continue
        rest = parts[len(prefix):]
        if len(rest) < 4:
            continue
        column, time_mark, local_port = rest[0], rest[1], rest[2]
        field = _FIELDS.get(column)
        if field is None:
            continue
        key = (time_mark, local_port, ".".join(rest[3:]))
        row = rows.setdefault(key, {
            "local_port": local_port,
            "remote_sys_name": "",
            "remote_port": "",
            "remote_chassis": "",
            "remote_port_desc": "",
        })
        row[field] = _unquote(raw)

    return [row for row in rows.values()
            if row["remote_sys_name"] or row["remote_chassis"]]


def neighbours_by_port(rows: list[dict]) -> dict[str, list[dict]]:
    """Group parsed neighbour rows by their local port."""
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row["local_port"], []).append(row)
    return grouped


def topology_edges(devices: dict[str, list[dict]]) -> list[dict]:
    """Build one edge per neighbour. Rows with no remote name are skipped."""
    edges = []
    for device, rows in devices.items():
        for row in rows:
            to = row.get("remote_sys_name") or row.get("remote_chassis") or ""
            if not to:
                continue
            edges.append({
                "from": device,
                "from_port": row["local_port"],
                "to": to,
                "to_port": row.get("remote_port", ""),
            })
    return edges
