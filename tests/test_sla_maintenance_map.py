"""SLA report, maintenance windows, the map layout and preset editing, over HTTP."""

import os
import time
import unittest
from unittest import mock

from snmpeye import sla
from snmpeye.maintenance import Maintenance
from test_presets_api import PresetApiTests


class ApiTests(PresetApiTests):
    # Same server and helpers as the preset tests; only the tests below are new.
    def test_sla_report(self):
        today = sla.day_of(time.time())
        for up in (True, True, True, False):
            self.store.record_availability(today, {"r1": up, "gone": True})
        with mock.patch("snmpeye.collector.Collector.target_names", return_value=["r1", "new"]):
            status, body = self.call("GET", "/api/v1/sla?days=7&goal=99")
        self.assertEqual(status, 200)
        r1, new = body["devices"]  # a deleted device is not listed; a device without data comes last
        self.assertEqual((r1["target"], r1["percent"], r1["samples"], r1["meets_goal"]), ("r1", 75.0, 4, False))
        self.assertEqual((r1["downtime_minutes"], r1["worst_day"]), (1.0, today))
        self.assertEqual((new["target"], new["percent"], new["meets_goal"]), ("new", None, None))
        for bad in ("days=0", "days=x", "goal=101", "days=9999", "goal=nan"):
            self.assertEqual(self.call("GET", "/api/v1/sla?" + bad)[0], 400, bad)

    def test_sla_csv_is_formula_safe(self):
        text = sla.sla_csv(sla.build_sla([{"target": "=1+1", "day": "2026-12-28", "samples": 2, "up": 2}], ["=1+1"], 99, 60))
        self.assertIn("'=1+1,100.0,99,yes,0.0", text)

    def test_old_days_are_removed(self):
        self.store.record_availability("2020-01-01", {"old": True})
        self.store.record_availability("2026-12-28", {"old": True}, oldest_day="2025-01-01")
        self.assertEqual([r["day"] for r in self.store.list_availability("2000-01-01") if r["target"] == "old"], ["2026-12-28"])

    def test_maintenance(self):
        now = int(time.time())
        window = {"target": "r1", "start": now - 10, "end": now + 600, "reason": "fibre work"}
        self.assertEqual(self.call("POST", "/api/v1/maintenance", window)[0], 401)
        status, made = self.call("POST", "/api/v1/maintenance", window, self.admin)
        self.assertEqual(status, 201)
        self.assertTrue(self.call("GET", "/api/v1/maintenance")[1][0]["active"])
        fresh = Maintenance(self.store)  # read back from the database
        self.assertTrue(fresh.active("r1", now))
        self.assertFalse(fresh.active("r2", now))
        self.assertFalse(fresh.active("r1", now + 600))
        for change in ({"end": now - 20}, {"end": now - 5}, {"end": now + 40 * 86400}, {"target": ""}, {"start": "x"}, {"start": True}):
            self.assertEqual(self.call("POST", "/api/v1/maintenance", {**window, **change}, self.admin)[0], 422, change)
        self.assertEqual(self.call("DELETE", "/api/v1/maintenance/" + made["id"], cookie=self.admin)[0], 204)
        self.assertEqual(self.call("DELETE", "/api/v1/maintenance/" + made["id"], cookie=self.admin)[0], 404)

    def test_map_layout(self):
        layout = {"positions": {"r1": [10, 20.55]}, "links": [{"from": "r1", "to": "isp", "label": "fibre"}]}
        self.assertEqual(self.call("PUT", "/api/v1/map-layout", layout)[0], 401)
        self.assertEqual(self.call("PUT", "/api/v1/map-layout", layout, self.admin)[0], 200)
        self.assertEqual(self.call("GET", "/api/v1/map-layout")[1]["links"], layout["links"])
        graph = self.call("GET", "/api/v1/topology")[1]
        self.assertIn("isp", [n["name"] for n in graph["nodes"]])
        self.assertTrue(graph["edges"][-1]["manual"])
        for bad in ({"positions": {"r1": [1]}}, {"positions": {"r1": [-1, 0]}}, {"positions": []},
                    {"links": [{"from": "a", "to": "a"}]}, {"links": [{"from": "a"}]}):
            self.assertEqual(self.call("PUT", "/api/v1/map-layout", bad, self.admin)[0], 422, bad)

    def test_edit_a_preset(self):
        body = {"name": "edit-me", "title": "One", "description": "", "metrics": ["a", "b"], "unit": "", "rate": False}
        self.assertEqual(self.call("POST", "/api/v1/presets", body, self.admin)[0], 201)
        change = {**body, "title": "Two", "layout": "combined", "kind": "area",
                  "styles": {"a": {"label": "A", "color": "#112233", "factor": 8}}}
        status, saved = self.call("PUT", "/api/v1/presets/edit-me", change, self.admin)
        self.assertEqual((status, saved["title"], saved["layout"], saved["styles"]["a"]["factor"]), (200, "Two", "combined", 8))
        self.assertEqual(self.call("PUT", "/api/v1/presets/edit-me", change)[0], 401)
        self.assertEqual(self.call("PUT", "/api/v1/presets/interface-traffic", change, self.admin)[0], 404)
        for bad in ({"layout": "x"}, {"kind": "pie"}, {"styles": {"c": {}}}, {"styles": {"a": {"color": "red"}}},
                    {"styles": {"a": {"factor": 0}}}, {"styles": {"a": {"factor": True}}}):
            self.assertEqual(self.call("PUT", "/api/v1/presets/edit-me", {**change, **bad}, self.admin)[0], 422, bad)

    def test_traps_are_listed(self):
        self.store.record_trap("192.0.2.1", "r1", "linkDown", "1.3.6.1.6.3.1.1.5.3", "x=1")
        body = self.call("GET", "/api/v1/traps?device=r1")[1]
        self.assertFalse(body["listening"])
        self.assertEqual(body["traps"][0]["name"], "linkDown")


del PresetApiTests  # do not run the imported tests a second time

if __name__ == "__main__":
    unittest.main()
