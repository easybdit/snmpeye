"""Tests for threshold alerts: state changes, filters and notifier isolation."""

import unittest

from snmpeye import alerts
from snmpeye.collector import Sample, TargetResult


class RecordingNotifier(alerts.Notifier):
    name = "recorder"

    def __init__(self, fail=False):
        self.events = []
        self.fail = fail

    def send(self, event):
        if self.fail:
            raise RuntimeError("channel down")
        self.events.append(event)


def rule(**kw):
    base = dict(name="cpu-high", metric="host_load1", op=">", threshold=2.0, severity="warning")
    base.update(kw)
    return alerts.AlertRule(**base)


def agent(host, load):
    return Sample("host_load1", (("host", host),), load, "gauge")


class AlertTests(unittest.TestCase):
    def test_fires_once_then_resolves_once(self):
        rec = RecordingNotifier()
        mgr = alerts.AlertManager([rule()], [rec])
        mgr.evaluate([], [agent("web-1", 3.0)])
        mgr.evaluate([], [agent("web-1", 3.5)])  # still high: no new message
        mgr.evaluate([], [agent("web-1", 0.5)])  # back to normal
        mgr.evaluate([], [agent("web-1", 0.4)])  # still normal: no message
        self.assertEqual([e.state for e in rec.events], ["firing", "resolved"])
        self.assertEqual(rec.events[0].labels, {"host": "web-1"})

    def test_target_filter(self):
        rec = RecordingNotifier()
        mgr = alerts.AlertManager([rule(target="web-2")], [rec])
        mgr.evaluate([], [agent("web-1", 9.0), agent("web-2", 9.0)])
        self.assertEqual(len(rec.events), 1)
        self.assertEqual(rec.events[0].labels["host"], "web-2")

    def test_target_down_rule_uses_up_metric(self):
        rec = RecordingNotifier()
        down = TargetResult("core-router", up=False, error="timeout")
        up = TargetResult("edge", up=True)
        mgr = alerts.AlertManager([rule(name="device-down", metric="up", op="==", threshold=0)], [rec])
        mgr.evaluate([down, up], [])
        self.assertEqual(len(rec.events), 1)
        self.assertEqual(rec.events[0].labels, {"target": "core-router"})
        self.assertEqual(rec.events[0].severity, "warning")

    def test_missing_data_keeps_alert_firing(self):
        rec = RecordingNotifier()
        mgr = alerts.AlertManager([rule()], [rec])
        mgr.evaluate([], [agent("web-1", 3.0)])
        mgr.evaluate([], [])  # agent went silent: not a recovery
        self.assertEqual([e.state for e in rec.events], ["firing"])
        self.assertEqual(len(mgr.active()), 1)

    def test_broken_notifier_does_not_stop_others(self):
        good = RecordingNotifier()
        mgr = alerts.AlertManager([rule()], [RecordingNotifier(fail=True), good])
        mgr.evaluate([], [agent("web-1", 3.0)])
        self.assertEqual(len(good.events), 1)

    def test_history_is_newest_first(self):
        mgr = alerts.AlertManager([rule()], [])
        mgr.evaluate([], [agent("a", 3.0)])
        mgr.evaluate([], [agent("a", 0.0)])
        self.assertEqual(mgr.history()[0]["state"], "resolved")

    def test_build_rules_validates_op_and_severity(self):
        with self.assertRaises(ValueError):
            alerts.build_rules([{"name": "x", "metric": "m", "op": "~", "threshold": 1}])
        with self.assertRaises(ValueError):
            alerts.build_rules([{"name": "x", "metric": "m", "op": ">", "threshold": 1, "severity": "loud"}])
        built = alerts.build_rules([{"name": "x", "metric": "m", "op": ">=", "threshold": "2.5"}])
        self.assertEqual(built[0].threshold, 2.5)

    def test_build_notifier_reads_secrets_from_env(self):
        env = {"TG_TOKEN": "123:abc"}.get
        n = alerts.build_notifier({"type": "telegram", "token_env": "TG_TOKEN", "chat_id": 42}, env)
        self.assertEqual(n.chat_id, "42")
        with self.assertRaises(ValueError):
            alerts.build_notifier({"type": "telegram", "token_env": "MISSING", "chat_id": 1}, env)
        with self.assertRaises(ValueError):
            alerts.build_notifier({"type": "pigeon"}, env)

    def test_event_as_dict_has_title(self):
        ev = alerts.AlertEvent("cpu-high", "firing", "critical", {"host": "web-1"}, 3.0, "")
        d = ev.as_dict()
        self.assertIn("[FIRING] cpu-high (critical) on host=web-1: value 3", d["title"])


if __name__ == "__main__":
    unittest.main()
