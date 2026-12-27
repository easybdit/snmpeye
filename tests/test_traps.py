"""The trap receiver, with real packets over UDP."""

import os
import socket
import tempfile
import time
import unittest

from snmpeye import ber
from snmpeye import config as cfg
from snmpeye.store import DeviceStore
from snmpeye.traps import RATE_PER_SECOND, TRAP_OID, TrapReceiver, parse

LINK_DOWN = "1.3.6.1.6.3.1.1.5.3"


def bind(oid, value):
    return ber.tlv(ber.SEQUENCE, ber.encode_oid(oid) + value)


def v2(kind=ber.TRAP_V2, community=b"public", trap=LINK_DOWN):
    binds = ber.tlv(ber.SEQUENCE, bind("1.3.6.1.2.1.1.3.0", ber.tlv(ber.TIME_TICKS, b"\x05"))
                    + bind(TRAP_OID, ber.encode_oid(trap)) + bind("1.3.6.1.2.1.2.2.1.1.7", ber.encode_int(7)))
    pdu = ber.tlv(kind, ber.encode_int(4242) + ber.encode_int(0) + ber.encode_int(0) + binds)
    return ber.tlv(ber.SEQUENCE, ber.encode_int(1) + ber.tlv(ber.OCTET_STRING, community) + pdu)


def v1(generic, specific=0):
    pdu = ber.tlv(ber.TRAP_V1, ber.encode_oid("1.3.6.1.4.1.14988") + ber.tlv(ber.IP_ADDRESS, b"\x7f\0\0\1")
                  + ber.encode_int(generic) + ber.encode_int(specific) + ber.tlv(ber.TIME_TICKS, b"\1")
                  + ber.tlv(ber.SEQUENCE, b""))
    return ber.tlv(ber.SEQUENCE, ber.encode_int(0) + ber.tlv(ber.OCTET_STRING, b"public") + pdu)


class ParseTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(parse(v2()).name, "linkDown")
        self.assertEqual(parse(v2()).detail(), "1.3.6.1.2.1.2.2.1.1.7=7")
        self.assertEqual(parse(v1(3)).name, "linkUp")
        self.assertEqual(parse(v1(6, 12)).oid, "1.3.6.1.4.1.14988.0.12")

    def test_damaged_packets_only_raise_bererror(self):
        for good in (v2(), v1(2), v2(ber.INFORM)):
            for i in range(len(good)):
                for damaged in (good[:i], good[:i] + b"\xff" + good[i + 1:], good[:i] + b"\0" + good[i + 1:]):
                    try:
                        parse(damaged)
                    except ber.BerError:
                        pass


class ReceiverTests(unittest.TestCase):
    def receiver(self, **kw):
        store = DeviceStore(os.path.join(tempfile.mkdtemp(), "t.db"))
        self.addCleanup(store.close)
        kw.setdefault("devices", lambda: {"r1": "127.0.0.1"})
        r = TrapReceiver("127.0.0.1", 0, store, **kw)
        self.addCleanup(r.stop)
        r.start()
        return r, store

    def send(self, receiver, *packets):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(sock.close)
        sock.settimeout(2)
        for p in packets:
            sock.sendto(p, ("127.0.0.1", receiver.port))
        end = time.monotonic() + 5
        while sum(receiver.counts.values()) < len(packets) and time.monotonic() < end:
            time.sleep(0.01)
        return sock

    def test_trap_is_stored_with_the_device_name(self):
        sent = []
        r, store = self.receiver(notify=lambda source, trap: sent.append((source, trap.name)), notify_names=("linkDown",))
        self.send(r, v2(), v1(3), b"garbage")
        self.assertEqual([(t["device"], t["name"]) for t in store.list_traps()], [("r1", "linkUp"), ("r1", "linkDown")])
        self.assertEqual(store.list_traps(device="other"), [])
        self.assertEqual(r.counts["malformed"], 1)
        end = time.monotonic() + 3
        while not sent and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(sent, [("r1", "linkDown")])

    def test_inform_is_answered(self):
        r, _ = self.receiver()
        answer = self.send(r, v2(ber.INFORM)).recv(65535)
        body, _ = ber.expect(answer, 0, ber.SEQUENCE)
        _, pos = ber.expect(body, 0, ber.INTEGER)
        _, pos = ber.expect(body, pos, ber.OCTET_STRING)
        pdu, _ = ber.expect(body, pos, ber.RESPONSE)
        self.assertEqual(ber.decode_int(ber.expect(pdu, 0, ber.INTEGER)[0]), 4242)

    def test_unknown_address_and_wrong_community_are_dropped(self):
        r, store = self.receiver(devices=lambda: {"r1": "192.0.2.1"})
        self.send(r, v2())
        self.assertEqual(r.counts["unknown_source"], 1)
        r2, store2 = self.receiver(community="private")
        self.send(r2, v2(), v2(community=b"private"))
        self.assertEqual((r2.counts["wrong_community"], r2.counts["accepted"]), (1, 1))
        self.assertEqual((len(store.list_traps()), len(store2.list_traps())), (0, 1))

    def test_flood_is_limited(self):
        r, store = self.receiver()
        for _ in range(RATE_PER_SECOND * 3):
            r.handle(v2(), ("127.0.0.1", 9))
        self.assertGreater(r.counts["over_limit"], 0)
        self.assertLessEqual(len(store.list_traps(500)), RATE_PER_SECOND * 2)

    def test_listen_address(self):
        self.assertEqual(cfg.parse_listen("0.0.0.0:1162"), ("0.0.0.0", 1162))
        self.assertEqual(cfg.parse_listen("[::]:162"), ("::", 162))
        for bad in ("1162", "host:", "host:99999"):
            with self.assertRaises(cfg.ConfigError):
                cfg.parse_listen(bad)


if __name__ == "__main__":
    unittest.main()
