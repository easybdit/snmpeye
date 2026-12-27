"""Tests for the alert 'hold' option: fire only after N consecutive matches."""

import unittest

from snmpeye import alerts
from snmpeye.collector import Sample


class RecordingNotifier(alerts.Notifier):
    name = "recorder"

    def __init__(self):
        self.events = []

    def send(self, event):
        self.events.append(event)


def rule(**kw):
    base = dict(name="cpu-high", metric="host_load1", op=">", threshold=2.0, severity="warning")
    base.update(kw)
    return alerts.AlertRule(**base)


def agent(host, load):
    return Sample("host_load1", (("host", host),), load, "gauge")


class HoldTests(unittest.TestCase):
    def test_fires_only_on_third_consecutive_match(self):
        rec = RecordingNotifier()
        mgr = alerts.AlertManager([rule(hold=3)], [rec])
        mgr.evaluate([], [agent("web-1", 3.0)])
        mgr.evaluate([], [agent("web-1", 3.0)])
        self.assertEqual(rec.events, [])
        mgr.evaluate([], [agent("web-1", 3.0)])
        self.assertEqual([e.state for e in rec.events], ["firing"])

    def test_false_value_resets_count(self):
        rec = RecordingNotifier()
        mgr = alerts.AlertManager([rule(hold=3)], [rec])
        mgr.evaluate([], [agent("web-1", 3.0)])
        mgr.evaluate([], [agent("web-1", 3.0)])
        mgr.evaluate([], [agent("web-1", 0.5)])  # spike ends: count starts over
        mgr.evaluate([], [agent("web-1", 3.0)])
        mgr.evaluate([], [agent("web-1", 3.0)])
        self.assertEqual(rec.events, [])
        mgr.evaluate([], [agent("web-1", 3.0)])
        self.assertEqual([e.state for e in rec.events], ["firing"])

    def test_resolved_still_fires_after_recovery(self):
        rec = RecordingNotifier()
        mgr = alerts.AlertManager([rule(hold=2)], [rec])
        mgr.evaluate([], [agent("web-1", 3.0)])
        mgr.evaluate([], [agent("web-1", 3.0)])  # firing
        mgr.evaluate([], [agent("web-1", 0.5)])  # resolves immediately
        self.assertEqual([e.state for e in rec.events], ["firing", "resolved"])
        mgr.evaluate([], [agent("web-1", 3.0)])  # needs two matches again
        self.assertEqual([e.state for e in rec.events], ["firing", "resolved"])
        mgr.evaluate([], [agent("web-1", 3.0)])
        self.assertEqual([e.state for e in rec.events], ["firing", "resolved", "firing"])

    def test_hold_counts_each_label_set_separately(self):
        rec = RecordingNotifier()
        mgr = alerts.AlertManager([rule(hold=2)], [rec])
        mgr.evaluate([], [agent("web-1", 3.0), agent("web-2", 3.0)])
        mgr.evaluate([], [agent("web-1", 3.0), agent("web-2", 0.1)])
        self.assertEqual([(e.state, e.labels["host"]) for e in rec.events], [("firing", "web-1")])

    def test_default_hold_zero_fires_on_first_match(self):
        rec = RecordingNotifier()
        mgr = alerts.AlertManager([rule()], [rec])
        mgr.evaluate([], [agent("web-1", 3.0)])
        self.assertEqual([e.state for e in rec.events], ["firing"])

    def test_build_rules_rejects_negative_hold(self):
        with self.assertRaisesRegex(ValueError, "^hold:"):
            alerts.build_rules([{"name": "x", "metric": "m", "op": ">", "threshold": 1, "hold": -1}])

    def test_build_rules_accepts_hold(self):
        rules = alerts.build_rules([{"name": "x", "metric": "m", "op": ">", "threshold": 1, "hold": 2}])
        self.assertEqual(rules[0].hold, 2)
        default = alerts.build_rules([{"name": "x", "metric": "m", "op": ">", "threshold": 1}])
        self.assertEqual(default[0].hold, 0)


if __name__ == "__main__":
    unittest.main()
