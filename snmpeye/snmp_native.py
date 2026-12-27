"""SNMP v1 and v2c over UDP in pure Python, so no external program is needed.

Only reading is implemented (get, get-next, get-bulk). SNMPv3 still goes
through the net-snmp tools, because its encryption is not in the standard library.
"""

from __future__ import annotations

import random
import socket
import time

from . import ber

BULK_ROWS = 25
MAX_ROWS = 100_000  # a walk never returns more, whatever the device answers
MAX_PACKET = 65535
ERROR_NAMES = {1: "tooBig", 2: "noSuchName", 3: "badValue", 4: "readOnly", 5: "genErr", 6: "noAccess",
               16: "authorizationError"}


class NativeError(Exception):
    """No answer, or an answer that cannot be used."""


class NoSuchName(NativeError):
    """SNMP v1 says this way that an OID does not exist."""


def _request(pdu: int, version: str, community: str, request_id: int, oid: str, second: int, third: int) -> bytes:
    varbind = ber.tlv(ber.SEQUENCE, ber.encode_oid(oid) + ber.tlv(ber.NULL, b""))
    body = (ber.encode_int(request_id) + ber.encode_int(second) + ber.encode_int(third)
            + ber.tlv(ber.SEQUENCE, varbind))
    return ber.tlv(ber.SEQUENCE, ber.encode_int(0 if version == "1" else 1)
                   + ber.tlv(ber.OCTET_STRING, community.encode("utf-8")) + ber.tlv(pdu, body))


def _parse(packet: bytes) -> tuple[int, int, list[tuple[str, int, bytes]]]:
    """Returns (request id, error status, variables) of a response packet."""
    message, _ = ber.expect(packet, 0, ber.SEQUENCE)
    _, pos = ber.expect(message, 0, ber.INTEGER)
    _, pos = ber.expect(message, pos, ber.OCTET_STRING)
    pdu, _ = ber.expect(message, pos, ber.RESPONSE)
    request_id, pos = ber.expect(pdu, 0, ber.INTEGER)
    status, pos = ber.expect(pdu, pos, ber.INTEGER)
    _, pos = ber.expect(pdu, pos, ber.INTEGER)
    variables, _ = ber.expect(pdu, pos, ber.SEQUENCE)
    return ber.decode_int(request_id), ber.decode_int(status), ber.decode_varbinds(variables)


class Session:
    """One UDP socket to one device. Use it in a `with` block."""

    def __init__(self, host: str, port: int, version: str, community: str, timeout: float, retries: int):
        self.version, self.community = version, community
        self.timeout, self.retries = timeout, retries
        self.where = f"{host}:{port}"
        try:
            family, kind, proto, _, address = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)[0]
            self.sock = socket.socket(family, kind, proto)
        except OSError as exc:
            raise NativeError(f"cannot reach {self.where}: {exc}") from exc
        try:
            self.sock.settimeout(timeout)
            self.sock.connect(address)  # the kernel then drops packets from any other address
        except OSError as exc:
            self.sock.close()
            raise NativeError(f"cannot reach {self.where}: {exc}") from exc

    def __enter__(self) -> "Session":
        return self

    def __exit__(self, *_exc) -> None:
        self.sock.close()

    def ask(self, pdu: int, oid: str, second: int = 0, third: int = 0) -> list[tuple[str, int, bytes]]:
        request_id = random.randint(1, 0x7FFFFFFF)
        try:
            packet = _request(pdu, self.version, self.community, request_id, oid, second, third)
        except ber.BerError as exc:
            raise NativeError(str(exc)) from exc
        for _ in range(self.retries + 1):
            deadline = time.monotonic() + self.timeout
            try:
                self.sock.send(packet)
                while (left := deadline - time.monotonic()) > 0:
                    self.sock.settimeout(left)
                    answer = self.sock.recv(MAX_PACKET)
                    try:
                        got_id, status, variables = _parse(answer)
                    except ber.BerError:
                        continue  # not an SNMP answer; keep waiting
                    if got_id != request_id:
                        continue  # a late answer to an earlier request
                    if status == 2:
                        raise NoSuchName("noSuchName")
                    if status:
                        raise NativeError(f"{self.where} answered with error {ERROR_NAMES.get(status, status)}")
                    return variables
            except TimeoutError:
                continue
            except OSError as exc:
                raise NativeError(f"cannot reach {self.where}: {exc}") from exc
        raise NativeError(f"Timeout: No Response from {self.where}")

    def get(self, oid: str) -> str:
        try:
            variables = self.ask(ber.GET, oid)
        except NoSuchName:
            return ber.MISSING[ber.NO_SUCH_OBJECT]
        if not variables:
            raise NativeError(f"{self.where} sent an empty answer")
        return ber.value_text(variables[0][1], variables[0][2])

    def walk(self, oid: str) -> dict[str, str]:
        base = oid.strip(".")
        prefix = base + "."
        rows: dict[str, str] = {}
        current = base
        last = _key(base)
        while len(rows) < MAX_ROWS:
            try:
                if self.version == "1":
                    variables = self.ask(ber.GET_NEXT, current)
                else:
                    variables = self.ask(ber.GET_BULK, current, 0, BULK_ROWS)
            except NoSuchName:
                return rows  # v1: end of the device's data
            if not variables:
                return rows
            for name, tag, body in variables:
                if tag == ber.END_OF_MIB_VIEW or not name.startswith(prefix):
                    return rows
                key = _key(name)
                if key <= last:
                    raise NativeError(f"{self.where}: OID not increasing at {name}")
                last, current = key, name
                rows[name[len(prefix):]] = ber.value_text(tag, body)
        return rows


def _key(oid: str) -> tuple[int, ...]:
    return tuple(int(x) for x in oid.split("."))
