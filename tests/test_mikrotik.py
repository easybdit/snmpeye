"""Interface names and the mikrotik profile, with values read from an RB3011UiAS (names changed)."""

import os
import tempfile
import unittest
from unittest import mock

from snmpeye import snmp
from snmpeye.collector import TargetResult, poll_target
from snmpeye.exporter import render
from snmpeye.store import DeviceStore

G = "1.3.6.1.4.1.14988.1.1.3.100.1"
WALKS = {
    "1.3.6.1.2.1.31.1.1.1.1": {"1": "ether1", "12": "bridge", "15728640": '<pppoe-a"b>'},
    "1.3.6.1.2.1.31.1.1.1.6": {"1": "100", "12": "200", "15728640": "300"},
    "1.3.6.1.2.1.25.3.3.1.2": {"1": "0", "2": "1"},
    G + ".2": {"13": "voltage", "14": "temperature"},
    G + ".3": {"13": "245", "14": "28"},
    G + ".4": {"13": "3", "14": "1"},
}
GETS = {"1.3.6.1.2.1.1.3.0": "736700", "1.3.6.1.2.1.25.2.3.1.5.65536": "1048576", "1.3.6.1.2.1.25.2.3.1.6.65536": "98168"}


def new_store():
    return DeviceStore(os.path.join(tempfile.mkdtemp(), "t.db"))


def poll(profile="mikrotik", walks=None, gets=None, broken=()):
    walks, gets, calls = {**WALKS, **(walks or {})}, {**GETS, **(gets or {})}, []

    def walk(_target, oid):
        calls.append(oid)
        if oid in broken:
            raise snmp.SnmpError("timeout")
        return walks.get(oid, {})

    store = new_store()
    store.create({"name": "r1", "host": "192.0.2.1", "community": "c", "profile": profile})
    with mock.patch.object(snmp, "walk", walk), mock.patch.object(snmp, "get", lambda _t, oid: gets.get(oid, "No Such Object")):
        result = poll_target(store.device_target("r1"))
    store.close()
    return result, calls


def values(result, metric):
    return {dict(s.labels).get("sensor", ""): s.value for s in result.samples if s.metric == metric}


class MikrotikTests(unittest.TestCase):
    def test_cpu_memory_and_temperature(self):
        r, calls = poll()
        self.assertTrue(r.up)
        self.assertEqual(values(r, "cpu_percent"), {"": 0.5})
        self.assertEqual(values(r, "memory_total_bytes"), {"": 1024 ** 3})
        self.assertEqual(values(r, "memory_used_percent"), {"": 9.36})
        self.assertEqual(values(r, "temperature_celsius"), {"temperature": 28.0})  # the voltage row is not a temperature
        self.assertEqual(len(calls), len(set(calls)), "a column was read twice")

    def test_router_without_sensors_is_up(self):
        r, _ = poll(walks={G + ".2": {}, G + ".3": {}, G + ".4": {}})
        self.assertTrue(r.up)
        self.assertEqual(values(r, "temperature_celsius"), {})

    def test_two_sensors_with_one_name_stay_apart(self):
        r, _ = poll(walks={G + ".2": {"1": "temp", "2": "temp"}, G + ".3": {"1": "30", "2": "40"}, G + ".4": {"1": "1", "2": "1"}})
        self.assertEqual(values(r, "temperature_celsius"), {"temp 1": 30.0, "temp 2": 40.0})

    def test_no_memory_total_gives_no_percent(self):
        r, _ = poll(gets={"1.3.6.1.2.1.25.2.3.1.5.65536": "0"})
        self.assertEqual(values(r, "memory_used_percent"), {})


class NameTests(unittest.TestCase):
    def test_names_and_series_labels_stay_the_same(self):
        r, _ = poll("standard-router")
        self.assertEqual(r.if_names["1"], "ether1")
        self.assertIn((("ifIndex", "1"),), [s.labels for s in r.samples])

    def test_old_device_uses_the_description(self):
        r, _ = poll("standard-router", walks={"1.3.6.1.2.1.31.1.1.1.1": {}, "1.3.6.1.2.1.2.2.1.2": {"1": "FastEthernet0/1"}})
        self.assertEqual(r.if_names, {"1": "FastEthernet0/1"})

    def test_name_error_does_not_mark_the_device_down(self):
        r, _ = poll("standard-router", broken=("1.3.6.1.2.1.31.1.1.1.1",))
        self.assertTrue(r.up)
        self.assertEqual(r.if_names, {})

    def test_prometheus_names_are_escaped(self):
        text = render([TargetResult("r1", True, if_names={"7": '<pppoe-a"b>'})])
        self.assertIn('snmpeye_if_info{target="r1",ifIndex="7",ifName="<pppoe-a\\"b>"} 1', text)

    def test_template_keeps_the_new_options(self):
        store = new_store()
        self.addCleanup(store.close)
        store.create_template({"name": "t1", "metrics": [
            {"name": "temp", "oid": G + ".3", "walk": True, "label_oid": G + ".2", "where_oid": G + ".4", "where": 1}]})
        m = store.template_metrics()["t1"][0]
        self.assertEqual((m["label_oid"], m["where_oid"], m["where"]), (G + ".2", G + ".4", "1"))


if __name__ == "__main__":
    unittest.main()
