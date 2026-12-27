"""Tests for the per-device inventory summary."""

import unittest

from snmpeye.collector import Sample, TargetResult
from snmpeye.inventory import build_inventory, inventory_summary


class FakeHistory:
    def __init__(self, series=None, error=None):
        self._series = series or []
        self._error = error
        self.calls = []

    def query(self, metric, filters=None, since=0.0):
        self.calls.append((metric, filters, since))
        if self._error is not None:
            raise self._error
        return self._series


DEVICES = [
    {"name": "core", "host": "10.0.0.1", "profile": "router", "enabled": True,
     "port": 161, "version": "2c", "created_at": 1.0},
    {"name": "edge", "host": "10.0.0.2", "profile": "switch", "enabled": True,
     "port": 161, "version": "2c", "created_at": 1.0},
    {"name": "idle", "host": "10.0.0.3", "profile": "router", "enabled": False,
     "port": 161, "version": "2c", "created_at": 1.0},
    {"name": "hist", "host": "10.0.0.4", "profile": "router", "enabled": True,
     "port": 161, "version": "2c", "created_at": 1.0},
]

NOW = 1_000_000.0


class BuildInventoryTests(unittest.TestCase):
    def setUp(self):
        self.results = [
            TargetResult("core", up=True, checked_at=999_990.7, samples=[
                Sample("if_in_octets", (("ifIndex", "1"),), 10.0, "counter"),
                Sample("if_in_octets", (("ifIndex", "2"),), 20.0, "counter"),
                Sample("if_in_octets", (("ifIndex", "2"),), 30.0, "counter"),
                Sample("cpu_load_percent", (), 40.0, "gauge"),
                Sample("cpu_load_percent", (), 60.0, "gauge"),
                Sample("sys_uptime_seconds", (), 3600.0, "gauge"),
            ]),
            TargetResult("edge", up=False, error="timeout", checked_at=999_900.0),
        ]

    def test_polled_up_device_with_interfaces_and_cpu(self):
        history = FakeHistory()
        rows = build_inventory(DEVICES, self.results, history, NOW)
        core = rows[0]
        self.assertEqual(core["name"], "core")
        self.assertEqual(core["host"], "10.0.0.1")
        self.assertEqual(core["profile"], "router")
        self.assertIs(core["enabled"], True)
        self.assertTrue(core["polled"])
        self.assertIs(core["up"], True)
        self.assertEqual(core["last_poll"], 999_990)
        self.assertEqual(core["error"], "")
        self.assertEqual(core["interfaces"], 2)
        self.assertEqual(core["cpu_percent"], 50.0)
        self.assertEqual(core["uptime_seconds"], 3600.0)
        self.assertEqual(
            set(core),
            {"name", "host", "profile", "enabled", "polled", "up", "last_poll", "error",
             "interfaces", "cpu_percent", "uptime_seconds", "availability_percent"},
        )

    def test_down_device_with_error(self):
        rows = build_inventory(DEVICES, self.results, FakeHistory(), NOW)
        edge = rows[1]
        self.assertTrue(edge["polled"])
        self.assertIs(edge["up"], False)
        self.assertEqual(edge["error"], "timeout")
        self.assertEqual(edge["last_poll"], 999_900)
        self.assertEqual(edge["interfaces"], 0)
        self.assertIsNone(edge["cpu_percent"])
        self.assertIsNone(edge["uptime_seconds"])

    def test_device_never_polled(self):
        rows = build_inventory(DEVICES, self.results, FakeHistory(), NOW)
        idle = rows[2]
        self.assertFalse(idle["polled"])
        self.assertIsNone(idle["up"])
        self.assertEqual(idle["last_poll"], 0)
        self.assertEqual(idle["error"], "")
        self.assertEqual(idle["interfaces"], 0)
        self.assertIsNone(idle["cpu_percent"])
        self.assertIsNone(idle["uptime_seconds"])
        self.assertIs(idle["enabled"], False)

    def test_device_with_no_history(self):
        rows = build_inventory(DEVICES, self.results, None, NOW)
        self.assertTrue(all(r["availability_percent"] is None for r in rows))

    def test_history_that_raises_does_not_crash(self):
        history = FakeHistory(error=RuntimeError("boom"))
        rows = build_inventory(DEVICES, self.results, history, NOW)
        self.assertEqual(len(rows), len(DEVICES))
        self.assertIsNone(rows[0]["availability_percent"])

    def test_availability_percentage_from_fake_history(self):
        history = FakeHistory(series=[
            {"labels": {"target": "core"}, "points": [[1, 1.0], [2, 1.0], [3, 0.0], [4, 1.0]]},
            {"labels": {"target": "core", "x": "y"}, "points": [[5, 0.0], [6, 1.0]]},
        ])
        rows = build_inventory(DEVICES, self.results, history, NOW, window=600.0)
        self.assertAlmostEqual(rows[0]["availability_percent"], 4 / 6 * 100)
        self.assertIn(("up", {"target": "core"}, NOW - 600.0), history.calls)

    def test_availability_none_when_no_points(self):
        history = FakeHistory(series=[{"labels": {"target": "hist"}, "points": []}])
        rows = build_inventory(DEVICES, self.results, history, NOW)
        self.assertIsNone(rows[3]["availability_percent"])

    def test_order_follows_input(self):
        rows = build_inventory(list(reversed(DEVICES)), self.results, None, NOW)
        self.assertEqual([r["name"] for r in rows], ["hist", "idle", "edge", "core"])


class InventorySummaryTests(unittest.TestCase):
    def test_counts(self):
        rows = build_inventory(DEVICES, [
            TargetResult("core", up=True, checked_at=1.0),
            TargetResult("edge", up=False, error="timeout", checked_at=1.0),
        ], None, NOW)
        self.assertEqual(inventory_summary(rows), {
            "total": 4, "polled": 2, "up": 1, "down": 1, "not_polled": 2, "enabled": 3,
        })

    def test_empty(self):
        self.assertEqual(inventory_summary([]), {
            "total": 0, "polled": 0, "up": 0, "down": 0, "not_polled": 0, "enabled": 0,
        })


if __name__ == "__main__":
    unittest.main()
