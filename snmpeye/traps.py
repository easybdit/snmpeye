"""Receive SNMP v1 and v2c traps and informs over UDP.

A trap can be forged easily (UDP, and the community travels in clear text), so
the receiver is off by default, accepts only the addresses of known devices
unless told otherwise, and drops packets above a fixed rate.
"""

from __future__ import annotations

import hmac
import logging
import queue
import socket
import threading
import time
from dataclasses import dataclass

from . import ber

log = logging.getLogger("snmpeye.traps")

TRAP_OID = "1.3.6.1.6.3.1.1.4.1.0"
UPTIME_OID = "1.3.6.1.2.1.1.3.0"
STANDARD = "1.3.6.1.6.3.1.1.5"
NAMES = {f"{STANDARD}.{i}": n for i, n in enumerate(
    ("coldStart", "warmStart", "linkDown", "linkUp", "authenticationFailure", "egpNeighborLoss"), start=1)}
MAX_VARIABLES = 40
MAX_VALUE = 200
RATE_PER_SECOND = 50
RESOLVE_EVERY = 60.0


@dataclass(frozen=True)
class Trap:
    oid: str
    variables: list[tuple[str, str]]
    community: bytes
    answer: bytes = b""  # what to send back (informs only)

    @property
    def name(self) -> str:
        return NAMES.get(self.oid, self.oid)

    def detail(self) -> str:
        return "; ".join(f"{oid}={value}" for oid, value in self.variables)


def parse(packet: bytes) -> Trap:
    """Decode one trap packet. Raises BerError for anything else."""
    message, _ = ber.expect(packet, 0, ber.SEQUENCE)
    version, pos = ber.expect(message, 0, ber.INTEGER)
    community, pos = ber.expect(message, pos, ber.OCTET_STRING)
    kind, pdu, _ = ber.read(message, pos)
    number = ber.decode_int(version)
    if number == 0 and kind == ber.TRAP_V1:
        enterprise, pos = ber.expect(pdu, 0, ber.OID)
        _, pos = ber.expect(pdu, pos, ber.IP_ADDRESS)
        generic, pos = ber.expect(pdu, pos, ber.INTEGER)
        specific, pos = ber.expect(pdu, pos, ber.INTEGER)
        _, pos = ber.expect(pdu, pos, ber.TIME_TICKS)
        binds, _ = ber.expect(pdu, pos, ber.SEQUENCE)
        # RFC 3584 section 3.1: the v2 name of a v1 trap.
        code = ber.decode_int(generic)
        oid = (f"{STANDARD}.{code + 1}" if 0 <= code <= 5
               else f"{ber.decode_oid(enterprise)}.0.{ber.decode_int(specific)}")
        return Trap(oid, _values(ber.decode_varbinds(binds)), community)
    if number == 1 and kind in (ber.TRAP_V2, ber.INFORM):
        request_id, pos = ber.expect(pdu, 0, ber.INTEGER)
        _, pos = ber.expect(pdu, pos, ber.INTEGER)
        _, pos = ber.expect(pdu, pos, ber.INTEGER)
        binds, _ = ber.expect(pdu, pos, ber.SEQUENCE)
        variables = ber.decode_varbinds(binds)
        oid = next((ber.decode_oid(body) for name, tag, body in variables
                    if name == TRAP_OID and tag == ber.OID), "")
        if not oid:
            raise ber.BerError("trap without snmpTrapOID")
        answer = b""
        if kind == ber.INFORM:
            body = (ber.tlv(ber.INTEGER, request_id) + ber.encode_int(0) + ber.encode_int(0)
                    + ber.tlv(ber.SEQUENCE, binds))
            answer = ber.tlv(ber.SEQUENCE, ber.encode_int(1) + ber.tlv(ber.OCTET_STRING, community)
                             + ber.tlv(ber.RESPONSE, body))
        rest = [v for v in variables if v[0] not in (TRAP_OID, UPTIME_OID)]
        return Trap(oid, _values(rest), community, answer)
    raise ber.BerError("not a v1 or v2c trap")


def _values(variables: list[tuple[str, int, bytes]]) -> list[tuple[str, str]]:
    return [(oid, " ".join(ber.value_text(tag, body).split())[:MAX_VALUE])
            for oid, tag, body in variables[:MAX_VARIABLES]]


class TrapReceiver:
    """Listens on one UDP address. `devices()` returns {device name: host}."""

    def __init__(self, host: str, port: int, store, devices, community: str = "",
                 accept_unknown: bool = False, notify=None, notify_names: tuple[str, ...] = ()):
        family = socket.AF_INET6 if ":" in host else socket.AF_INET
        self.sock = socket.socket(family, socket.SOCK_DGRAM)
        self.sock.bind((host, port))
        self.port = self.sock.getsockname()[1]
        self._store, self._devices = store, devices
        self._community = community.encode("utf-8")
        self._accept_unknown = accept_unknown
        self._notify, self._notify_names = notify, set(notify_names)
        self._by_address: dict[str, str] = {}
        self._resolved_at = float("-inf")
        self._second, self._count = 0, 0
        self.counts = {"accepted": 0, "unknown_source": 0, "wrong_community": 0, "malformed": 0, "over_limit": 0}
        self._outbox: queue.Queue = queue.Queue(maxsize=100)
        self._stop = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._loop, name="snmpeye-traps", daemon=True).start()
        threading.Thread(target=self._send_loop, name="snmpeye-trap-notify", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()
        self.sock.close()

    def _device_for(self, address: str) -> str:
        now = time.monotonic()
        if now - self._resolved_at > RESOLVE_EVERY:
            found: dict[str, str] = {}
            for name, host in self._devices().items():
                try:
                    for info in socket.getaddrinfo(host, None, type=socket.SOCK_DGRAM):
                        found.setdefault(info[4][0], name)
                except OSError:
                    continue
            self._by_address, self._resolved_at = found, now
        return self._by_address.get(address.removeprefix("::ffff:"), "")

    def _loop(self) -> None:
        self.sock.settimeout(0.5)
        while not self._stop.is_set():
            try:
                packet, peer = self.sock.recvfrom(65535)
            except TimeoutError:
                continue
            except OSError:
                if self._stop.is_set():
                    return
                continue
            try:
                self.handle(packet, peer)
            except Exception:  # one packet must never stop the receiver
                log.exception("trap handling failed")

    def handle(self, packet: bytes, peer: tuple) -> None:
        second = int(time.monotonic())
        if second != self._second:
            self._second, self._count = second, 0
        self._count += 1
        if self._count > RATE_PER_SECOND:
            self.counts["over_limit"] += 1
            return
        address = peer[0]
        device = self._device_for(address)
        if not device and not self._accept_unknown:
            self.counts["unknown_source"] += 1
            return
        try:
            trap = parse(packet)
        except ber.BerError:
            self.counts["malformed"] += 1
            return
        if self._community and not hmac.compare_digest(trap.community, self._community):
            self.counts["wrong_community"] += 1
            return
        self.counts["accepted"] += 1
        self._store.record_trap(address, device, trap.name, trap.oid, trap.detail())
        if trap.answer:
            self.sock.sendto(trap.answer, peer)
        if self._notify and (trap.name in self._notify_names or trap.oid in self._notify_names):
            try:
                self._outbox.put_nowait((device or address, trap))
            except queue.Full:
                log.warning("trap notification dropped: too many are waiting")

    def _send_loop(self) -> None:
        while not self._stop.is_set():
            try:
                source, trap = self._outbox.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self._notify(source, trap)
            except Exception:
                log.exception("trap notification failed")
