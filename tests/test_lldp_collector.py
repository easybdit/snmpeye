"""collect_lldp: SNMP walk to neighbour rows, feeding topology edges."""

import unittest
from unittest import mock

from snmpeye import snmp
from snmpeye.lldp_collector import collect_lldp
from snmpeye.topology import neighbours_by_port, topology_edges

TARGET = snmp.SnmpTarget(host="192.0.2.10", community="secret-community")
WALK = "snmpeye.lldp_collector.snmp.walk"


class CollectLldpTests(unittest.TestCase):
    def test_two_neighbours_on_different_ports(self):
        data = {
            "5.0.169.1": "00:11:22:33:44:55",
            "7.0.169.1": "Gi0/1",
            "8.0.169.1": "uplink to core",
            "9.0.169.1": "edge-sw-2",
            "5.0.170.1": "00 1A 2B 3C 4D 5E",
            "7.0.170.1": "ge-0/0/3",
            "9.0.170.1": "edge-sw-3",
        }
        with mock.patch(WALK, return_value=data) as walk:
            rows = collect_lldp(TARGET)
        walk.assert_called_once_with(TARGET, "1.0.8802.1.1.2.1.4.1.1")
        by_port = {r["local_port"]: r for r in rows}
        self.assertEqual(len(rows), 2)
        self.assertEqual(by_port["169"], {
            "local_port": "169",
            "remote_sys_name": "edge-sw-2",
            "remote_port": "Gi0/1",
            "remote_chassis": "00:11:22:33:44:55",
            "remote_port_desc": "uplink to core",
        })
        self.assertEqual(by_port["170"]["remote_sys_name"], "edge-sw-3")
        self.assertEqual(by_port["170"]["remote_chassis"], "00 1A 2B 3C 4D 5E")
        self.assertEqual(by_port["170"]["remote_port_desc"], "")

    def test_row_with_only_chassis_id_is_kept(self):
        data = {"5.0.7.1": "00:aa:bb:cc:dd:ee", "7.0.7.1": "eth1"}
        with mock.patch(WALK, return_value=data):
            rows = collect_lldp(TARGET)
        self.assertEqual(rows, [{
            "local_port": "7",
            "remote_sys_name": "",
            "remote_port": "eth1",
            "remote_chassis": "00:aa:bb:cc:dd:ee",
            "remote_port_desc": "",
        }])

    def test_row_without_name_or_chassis_is_dropped(self):
        data = {"8.0.7.1": "desc only", "7.0.7.1": "eth9"}
        with mock.patch(WALK, return_value=data):
            self.assertEqual(collect_lldp(TARGET), [])

    def test_snmp_error_propagates(self):
        with mock.patch(WALK, side_effect=snmp.SnmpError("timeout talking to 192.0.2.10:161")):
            with self.assertRaises(snmp.SnmpError):
                collect_lldp(TARGET)

    def test_empty_walk_returns_empty_list(self):
        with mock.patch(WALK, return_value={}):
            self.assertEqual(collect_lldp(TARGET), [])

    def test_quotes_are_stripped(self):
        data = {"9.0.3.1": '"quoted-name"', "7.0.3.1": '"Gi0/2"'}
        with mock.patch(WALK, return_value=data):
            rows = collect_lldp(TARGET)
        self.assertEqual(rows[0]["remote_sys_name"], "quoted-name")
        self.assertEqual(rows[0]["remote_port"], "Gi0/2")

    def test_output_feeds_topology_edges(self):
        data = {
            "9.0.169.1": "edge-sw-2",
            "7.0.169.1": "Gi0/1",
            "9.0.170.1": "edge-sw-3",
            "7.0.170.1": "ge-0/0/3",
            "5.0.171.1": "00:bb:cc",
        }
        with mock.patch(WALK, return_value=data):
            rows = collect_lldp(TARGET)
        edges = topology_edges({"core-sw": rows})
        self.assertEqual(edges, [
            {"from": "core-sw", "from_port": "169", "to": "edge-sw-2", "to_port": "Gi0/1"},
            {"from": "core-sw", "from_port": "170", "to": "edge-sw-3", "to_port": "ge-0/0/3"},
            {"from": "core-sw", "from_port": "171", "to": "00:bb:cc", "to_port": ""},
        ])
        grouped = neighbours_by_port(rows)
        self.assertEqual(sorted(grouped), ["169", "170", "171"])


if __name__ == "__main__":
    unittest.main()
