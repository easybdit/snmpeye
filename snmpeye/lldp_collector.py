"""Collect LLDP neighbours from one device over SNMP.

Walks the LLDP-MIB lldpRemTable once and returns one row per neighbour, in
the shape that ``snmpeye.topology.topology_edges`` expects. Only remote-side
columns are read; no community strings or credentials are logged or returned.
"""

from __future__ import annotations

from snmpeye import snmp

LLDP_BASE = "1.0.8802.1.1.2.1.4.1.1"

COL_CHASSIS = "5"    # lldpRemChassisId
COL_PORT_ID = "7"    # lldpRemPortId
COL_PORT_DESC = "8"  # lldpRemPortDesc
COL_SYS_NAME = "9"   # lldpRemSysName

_FIELDS = {
    COL_CHASSIS: "remote_chassis",
    COL_PORT_ID: "remote_port",
    COL_PORT_DESC: "remote_port_desc",
    COL_SYS_NAME: "remote_sys_name",
}


def _clean(value: str) -> str:
    value = str(value).strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    return value


def collect_lldp(target: snmp.SnmpTarget) -> list[dict]:
    """Return LLDP neighbour rows for one device.

    Each row has exactly: local_port, remote_sys_name, remote_port,
    remote_chassis, remote_port_desc (all str, "" when missing). Rows with
    neither a remote sysName nor a remote chassis id are dropped.

    ``snmp.SnmpError`` from the walk propagates. A device without LLDP
    returns an empty list.
    """
    data = snmp.walk(target, LLDP_BASE)

    rows: dict[tuple[str, str, str], dict] = {}
    for suffix, value in data.items():
        parts = suffix.split(".")
        # suffix = column.timeMark.localPort.remIndex
        if len(parts) != 4:
            continue
        column, time_mark, local_port, rem_index = parts
        field = _FIELDS.get(column)
        if field is None:
            continue
        key = (time_mark, local_port, rem_index)
        row = rows.setdefault(key, {
            "local_port": local_port,
            "remote_sys_name": "",
            "remote_port": "",
            "remote_chassis": "",
            "remote_port_desc": "",
        })
        row[field] = _clean(value)

    return [
        row for row in rows.values()
        if row["remote_sys_name"] or row["remote_chassis"]
    ]
