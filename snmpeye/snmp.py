"""SNMP access through the net-snmp command-line tools (snmpget, snmpwalk).

Only the standard library is used. Output is parsed in one place so the
backend can be replaced later without touching the collector.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field


class SnmpError(Exception):
    """Raised when a device does not answer or the answer cannot be parsed."""


@dataclass(frozen=True)
class SnmpTarget:
    host: str
    version: str = "2c"
    community: str = "public"
    port: int = 161
    timeout: float = 2.0
    retries: int = 1
    # SNMP v3 fields (used when version == "3")
    user: str = ""
    auth_protocol: str = ""
    auth_pass: str = ""
    priv_protocol: str = ""
    priv_pass: str = ""
    extra: dict = field(default_factory=dict)

    def auth_args(self) -> list[str]:
        if self.version in ("1", "2c"):
            return ["-v", self.version, "-c", self.community]
        if self.version == "3":
            args = ["-v", "3", "-u", self.user]
            if self.auth_pass:
                args += ["-a", self.auth_protocol or "SHA", "-A", self.auth_pass]
                if self.priv_pass:
                    args += ["-x", self.priv_protocol or "AES", "-X", self.priv_pass]
                    args += ["-l", "authPriv"]
                else:
                    args += ["-l", "authNoPriv"]
            else:
                args += ["-l", "noAuthNoPriv"]
            return args
        raise SnmpError(f"unsupported SNMP version: {self.version}")

    def endpoint(self) -> str:
        return f"{self.host}:{self.port}"


def _require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        raise SnmpError(f"'{name}' not found; install the net-snmp client tools")
    return path


def _run(tool: str, target: SnmpTarget, oid: str, extra_flags: list[str]) -> str:
    cmd = [
        _require_tool(tool),
        *target.auth_args(),
        "-t", str(target.timeout),
        "-r", str(target.retries),
        *extra_flags,
        target.endpoint(),
        oid,
    ]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=target.timeout * (target.retries + 2)
        )
    except subprocess.TimeoutExpired as exc:
        raise SnmpError(f"timeout talking to {target.endpoint()}") from exc
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).strip().splitlines()
        raise SnmpError(msg[0] if msg else f"{tool} exited with {proc.returncode}")
    return proc.stdout


def _clean(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == '"':
        value = value[1:-1]
    return value


def parse_number(value: str) -> float:
    """Turn an SNMP value into a number. Raises SnmpError for non-numeric text."""
    text = _clean(value)
    # net-snmp may print e.g. "(12345) 0:20:33.45" for TimeTicks; keep the number.
    if text.startswith("(") and ")" in text:
        text = text[1:text.index(")")]
    try:
        return float(text)
    except ValueError as exc:
        raise SnmpError(f"not a number: {value!r}") from exc


def get(target: SnmpTarget, oid: str) -> str:
    """Return the value of one OID as text (quotes removed)."""
    return _clean(_run("snmpget", target, oid, ["-Oqv"]))


def walk(target: SnmpTarget, oid: str) -> dict[str, str]:
    """Return {index suffix: value} for every OID under `oid`.

    Uses -Oqn so each line is "<full numeric OID> <value>" and the index can
    be read from the OID tail.
    """
    out = _run("snmpwalk", target, oid, ["-Oqn"])
    base = oid.strip(".")
    result: dict[str, str] = {}
    for line in out.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2:
            continue
        full_oid = parts[0].lstrip(".")
        if not full_oid.startswith(base + "."):
            continue
        result[full_oid[len(base) + 1:]] = _clean(parts[1])
    return result


def ping_ok() -> bool:
    """True if the net-snmp tools are installed (used by the CLI doctor check)."""
    return bool(shutil.which("snmpget")) and bool(shutil.which("snmpwalk"))


def tools_dir_from_env() -> str | None:
    return os.environ.get("SNMPEYE_TOOLS_DIR") or None
