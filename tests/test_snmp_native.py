"""The built-in SNMP client against a small agent that speaks real SNMP packets over UDP."""

import os
import socket
import threading
import unittest
from unittest import mock

from snmpeye import ber, snmp
from snmpeye.collector import poll_target
from snmpeye.config import MetricSpec, TargetSpec

DATA = {
    "1.3.6.1.2.1.1.2.0": ber.encode_oid("1.3.6.1.4.1.14988.1"),
    "1.3.6.1.2.1.1.3.0": ber.tlv(ber.TIME_TICKS, (123456).to_bytes(3, "big")),
    "1.3.6.1.2.1.1.5.0": ber.tlv(ber.OCTET_STRING, b"router-a"),
    "1.3.6.1.2.1.2.2.1.6.1": ber.tlv(ber.OCTET_STRING, bytes.fromhex("00c01dc0ffee")),
    "1.3.6.1.2.1.31.1.1.1.6.1": ber.tlv(ber.COUNTER64, b"\x00" + b"\xff" * 8),
    **{f"1.3.6.1.2.1.31.1.1.1.6.{i}": ber.tlv(ber.COUNTER64, bytes([i])) for i in range(2, 61)},
    "1.3.6.1.2.1.31.1.1.1.10.1": ber.encode_int(-5),
}
ORDER = sorted(DATA, key=lambda o: tuple(map(int, o.split("."))))


class Agent(threading.Thread):
    """Answers get, get-next and get-bulk. `drop` ignores the first N requests; `loop` never moves on."""

    def __init__(self, drop=0, loop=False):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        self.drop, self.loop = drop, loop
        self.start()

    def close(self):
        self.sock.sendto(b"stop", ("127.0.0.1", self.port))
        self.join(2)
        self.sock.close()

    def run(self):
        while True:
            packet, peer = self.sock.recvfrom(65535)
            if packet == b"stop":
                return
            if self.drop:
                self.drop -= 1
                continue
            msg, _ = ber.expect(packet, 0, ber.SEQUENCE)
            version, pos = ber.expect(msg, 0, ber.INTEGER)
            community, pos = ber.expect(msg, pos, ber.OCTET_STRING)
            if community != b"secret":
                continue
            kind, pdu, _ = ber.read(msg, pos)
            rid, pos = ber.expect(pdu, 0, ber.INTEGER)
            _, pos = ber.expect(pdu, pos, ber.INTEGER)
            repeat, pos = ber.expect(pdu, pos, ber.INTEGER)
            oid = ber.decode_varbinds(ber.expect(pdu, pos, ber.SEQUENCE)[0])[0][0]
            v1, status = version == b"\x00", 0
            if kind == ber.GET:
                pairs = [(oid, DATA.get(oid, ber.tlv(ber.NO_SUCH_OBJECT, b"")))]
                status = 2 if v1 and oid not in DATA else 0
            else:
                key = tuple(map(int, oid.split(".")))
                after = [o for o in ORDER if tuple(map(int, o.split("."))) > key]
                count = 1 if kind == ber.GET_NEXT else ber.decode_int(repeat)
                pairs = [(o, DATA[o]) for o in after[:count]]
                if self.loop:
                    pairs = [(oid + ".1", DATA[ORDER[0]]), (oid + ".1", DATA[ORDER[0]])]
                elif not pairs:
                    pairs, status = [(oid, ber.tlv(ber.END_OF_MIB_VIEW, b""))], 2 if v1 else 0
            binds = b"".join(ber.tlv(ber.SEQUENCE, ber.encode_oid(o) + v) for o, v in pairs)
            body = (ber.tlv(ber.INTEGER, rid) + ber.encode_int(status) + ber.encode_int(0)
                    + ber.tlv(ber.SEQUENCE, binds))
            stale = body.replace(ber.tlv(ber.INTEGER, rid), ber.encode_int(1), 1)
            head = ber.tlv(ber.INTEGER, version) + ber.tlv(ber.OCTET_STRING, community)
            self.sock.sendto(b"\x30\x05junk", peer)  # must be ignored
            for b in (stale, body):  # so must an answer to another request
                self.sock.sendto(ber.tlv(ber.SEQUENCE, head + ber.tlv(ber.RESPONSE, b)), peer)


class NativeTests(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {"SNMPEYE_SNMP_BACKEND": "", "PATH": "/nonexistent"})
        env.start()
        self.addCleanup(env.stop)

    def target(self, version="2c", community="secret", retries=0, timeout=2.0, **kw):
        agent = Agent(**kw)
        self.addCleanup(agent.close)
        return snmp.SnmpTarget("127.0.0.1", version, community, agent.port, timeout, retries)

    def test_get_values(self):
        for version in ("1", "2c"):
            t = self.target(version)
            self.assertEqual(snmp.get(t, "1.3.6.1.2.1.1.5.0"), "router-a")
            self.assertEqual(snmp.get(t, "1.3.6.1.2.1.1.3.0"), "123456")
            self.assertEqual(snmp.get(t, "1.3.6.1.2.1.1.2.0"), ".1.3.6.1.4.1.14988.1")
            self.assertEqual(snmp.get(t, "1.3.6.1.2.1.2.2.1.6.1"), "00 C0 1D C0 FF EE")
            self.assertTrue(snmp.is_missing(snmp.get(t, "1.3.6.1.9.9.0")))

    def test_walk_stops_at_the_end_of_the_column(self):
        for version in ("1", "2c"):
            rows = snmp.walk(self.target(version), "1.3.6.1.2.1.31.1.1.1.6")
            self.assertEqual(len(rows), 60)
            self.assertEqual(rows["1"], str(2**64 - 1))
            self.assertEqual(rows["60"], "60")

    def test_walk_reaches_the_end_of_the_device(self):
        for version in ("1", "2c"):
            self.assertEqual(snmp.walk(self.target(version), "1.3.6.1.2.1.31.1.1.1.10"), {"1": "-5"})

    def test_a_device_that_repeats_itself_does_not_loop_forever(self):
        with self.assertRaisesRegex(snmp.SnmpError, "not increasing"):
            snmp.walk(self.target(loop=True), "1.3.6.1.2.1.1")

    def test_retry_and_timeout(self):
        self.assertEqual(snmp.get(self.target(drop=1, retries=1, timeout=0.3), "1.3.6.1.2.1.1.5.0"), "router-a")
        with self.assertRaisesRegex(snmp.SnmpError, "Timeout"):
            snmp.get(self.target(community="wrong", timeout=0.2), "1.3.6.1.2.1.1.5.0")

    def test_a_missing_value_does_not_mark_the_device_down(self):
        metrics = [MetricSpec("absent", "1.3.6.1.9.9.0"), MetricSpec("uptime", "1.3.6.1.2.1.1.3.0", scale=0.01)]
        result = poll_target(TargetSpec("r", self.target(), metrics))
        self.assertTrue(result.up)
        self.assertEqual([(s.metric, s.value) for s in result.samples], [("uptime", 1234.56)])

    def test_only_v3_needs_the_tools(self):
        self.assertFalse(snmp.tools_missing([snmp.SnmpTarget("h")]))
        self.assertTrue(snmp.tools_missing([snmp.SnmpTarget("h", version="3", user="u")]))


class BerTests(unittest.TestCase):
    def test_round_trips(self):
        for oid in ("1.3.6.1.4.1.14988", "2.999.3", "1.0.8802.1.1.2", "0.0"):
            self.assertEqual(ber.decode_oid(ber.read(ber.encode_oid(oid))[1]), oid)
        for n in (0, 127, 128, -1, -128, -129, 2**31 - 1):
            self.assertEqual(ber.decode_int(ber.read(ber.encode_int(n))[1]), n)

    def test_damaged_packets_only_raise_bererror(self):
        good = ber.tlv(ber.SEQUENCE, ber.tlv(ber.SEQUENCE, ber.encode_oid("1.3.6.1.2") + ber.encode_int(300)))
        for i in range(len(good)):
            for byte in (0, 0x7F, 0x80, 0xFF):
                damaged = good[:i] + bytes([byte]) + good[i + 1:]
                for data in (damaged, good[:i]):
                    try:
                        body, _ = ber.expect(data, 0, ber.SEQUENCE)
                        for _oid, tag, value in ber.decode_varbinds(body):
                            ber.value_text(tag, value)
                    except ber.BerError:
                        pass


if __name__ == "__main__":
    unittest.main()
