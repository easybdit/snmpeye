"""LLDP walk parsing, port grouping and topology edges."""

import unittest

from snmpeye.topology import neighbours_by_port, parse_lldp_walk, topology_edges

SAMPLE = """\
.1.0.8802.1.1.2.1.4.1.1.5.0.169.1.1 = STRING: "00:11:22:33:44:55"
.1.0.8802.1.1.2.1.4.1.1.7.0.169.1.1 = STRING: "Gi0/1"
.1.0.8802.1.1.2.1.4.1.1.8.0.169.1.1 = STRING: "uplink to core"
.1.0.8802.1.1.2.1.4.1.1.9.0.169.1.1 = STRING: "edge-sw-2"
.1.0.8802.1.1.2.1.4.1.1.5.0.170.1.1 = Hex-STRING: 00 1A 2B 3C 4D 5E
.1.0.8802.1.1.2.1.4.1.1.7.0.170.1.1 = STRING: "ge-0/0/3"
.1.3.6.1.2.1.1.1.0 = STRING: "not an lldp line"
garbage line without equals
"""


class ParseWalkTests(unittest.TestCase):
    def test_two_neighbours_and_non_matching_line_ignored(self):
        rows = parse_lldp_walk(SAMPLE)
        self.assertEqual(len(rows), 2)
        by_port = {r["local_port"]: r for r in rows}
        self.assertEqual(by_port["169"], {
            "local_port": "169",
            "remote_sys_name": "edge-sw-2",
            "remote_port": "Gi0/1",
            "remote_chassis": "00:11:22:33:44:55",
            "remote_port_desc": "uplink to core",
        })
        self.assertEqual(by_port["170"]["remote_sys_name"], "")
        self.assertEqual(by_port["170"]["remote_port"], "ge-0/0/3")

    def test_hex_chassis_keeps_hex_text_without_prefix(self):
        rows = parse_lldp_walk(SAMPLE)
        by_port = {r["local_port"]: r for r in rows}
        self.assertEqual(by_port["170"]["remote_chassis"], "00 1A 2B 3C 4D 5E")

    def test_hex_port_id(self):
        text = ".1.0.8802.1.1.2.1.4.1.1.7.0.5.1.1 = Hex-STRING: 01 02\n" \
               ".1.0.8802.1.1.2.1.4.1.1.9.0.5.1.1 = STRING: \"sw-a\"\n"
        rows = parse_lldp_walk(text)
        self.assertEqual(rows[0]["remote_port"], "01 02")

    def test_missing_fields_become_empty_strings(self):
        text = ".1.0.8802.1.1.2.1.4.1.1.9.0.7.1.1 = STRING: \"only-name\"\n"
        rows = parse_lldp_walk(text)
        self.assertEqual(rows, [{
            "local_port": "7",
            "remote_sys_name": "only-name",
            "remote_port": "",
            "remote_chassis": "",
            "remote_port_desc": "",
        }])

    def test_row_without_name_or_chassis_dropped(self):
        text = ".1.0.8802.1.1.2.1.4.1.1.8.0.7.1.1 = STRING: \"desc only\"\n"
        self.assertEqual(parse_lldp_walk(text), [])


class GroupingTests(unittest.TestCase):
    def test_group_by_local_port(self):
        rows = [
            {"local_port": "1", "remote_sys_name": "a"},
            {"local_port": "2", "remote_sys_name": "b"},
            {"local_port": "1", "remote_sys_name": "c"},
        ]
        grouped = neighbours_by_port(rows)
        self.assertEqual(sorted(grouped), ["1", "2"])
        self.assertEqual([r["remote_sys_name"] for r in grouped["1"]], ["a", "c"])
        self.assertEqual(len(grouped["2"]), 1)


class TopologyEdgeTests(unittest.TestCase):
    def test_edges_from_two_devices_matching_names(self):
        devices = {
            "core-sw": [
                {"local_port": "1", "remote_sys_name": "edge-sw", "remote_port": "Gi0/1",
                 "remote_chassis": "aa"},
            ],
            "edge-sw": [
                {"local_port": "Gi0/1", "remote_sys_name": "core-sw", "remote_port": "1",
                 "remote_chassis": "bb"},
            ],
        }
        edges = topology_edges(devices)
        self.assertEqual(edges, [
            {"from": "core-sw", "from_port": "1", "to": "edge-sw", "to_port": "Gi0/1"},
            {"from": "edge-sw", "from_port": "Gi0/1", "to": "core-sw", "to_port": "1"},
        ])

    def test_falls_back_to_chassis_and_skips_nameless_rows(self):
        devices = {
            "core-sw": [
                {"local_port": "3", "remote_sys_name": "", "remote_chassis": "00 1A",
                 "remote_port": "eth1"},
                {"local_port": "4", "remote_sys_name": "", "remote_chassis": "",
                 "remote_port": "eth2"},
            ],
        }
        self.assertEqual(topology_edges(devices), [
            {"from": "core-sw", "from_port": "3", "to": "00 1A", "to_port": "eth1"},
        ])


if __name__ == "__main__":
    unittest.main()
