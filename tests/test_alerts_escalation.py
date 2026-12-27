"""Tests for alert escalation: one extra 'escalated' event per firing episode."""

import unittest

from snmpeye import alerts
from snmpeye.collector import Sample


class RecordingNotifier(alerts.Notifier):
    def __init__(self, name):
        self.name = name
        self.events = []

    def send(self, event):
        self.events.append(event)


def rule(**kw):
    base = dict(name="cpu-high", metric="host_load1", op=">", threshold=2.0, severity="warning",
                escalate_after=60, escalate_to=["slack"])
    base.update(kw)
    return alerts.AlertRule(**base)


def agent(host, load):
    return Sample("host_load1", (("host", host),), load, "gauge")


class EscalationTests(unittest.TestCase):
    def setUp(self):
        self.slack = RecordingNotifier("slack")
        self.email = RecordingNotifier("email")
        self.mgr = alerts.AlertManager([rule()], [self.slack, self.email])

    def states(self, notifier):
        return [e.state for e in notifier.events]

    def test_no_escalation_before_escalate_after(self):
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=1000.0)
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=1059.0)
        self.assertEqual(self.states(self.slack), ["firing"])
        self.assertEqual(self.states(self.email), ["firing"])

    def test_one_escalation_after_threshold_only_to_named_notifier(self):
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=1000.0)
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=1060.0)
        self.assertEqual(self.states(self.slack), ["firing", "escalated"])
        self.assertEqual(self.states(self.email), ["firing"])
        self.assertEqual(self.slack.events[-1].labels, {"host": "web-1"})

    def test_escalation_sent_only_once_per_episode(self):
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=1000.0)
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=1060.0)
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=1120.0)
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=5000.0)
        self.assertEqual(self.states(self.slack), ["firing", "escalated"])
        self.assertEqual(self.states(self.email), ["firing"])

    def test_resolved_after_escalation_resolves_normally(self):
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=1000.0)
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=1060.0)
        self.mgr.evaluate([], [agent("web-1", 0.5)], now=1070.0)
        self.assertEqual(self.states(self.slack), ["firing", "escalated", "resolved"])
        self.assertEqual(self.states(self.email), ["firing", "resolved"])

    def test_new_episode_after_resolve_can_escalate_again(self):
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=1000.0)
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=1060.0)
        self.mgr.evaluate([], [agent("web-1", 0.5)], now=1070.0)
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=2000.0)
        self.mgr.evaluate([], [agent("web-1", 3.0)], now=2060.0)
        self.assertEqual(self.states(self.slack),
                         ["firing", "escalated", "resolved", "firing", "escalated"])

    def test_escalation_off_by_default(self):
        mgr = alerts.AlertManager([rule(escalate_after=0)], [self.slack])
        mgr.evaluate([], [agent("web-1", 3.0)], now=1000.0)
        mgr.evaluate([], [agent("web-1", 3.0)], now=9000.0)
        self.assertEqual(self.states(self.slack), ["firing"])

    def test_build_rules_escalation_fields(self):
        built = alerts.build_rules([{"name": "x", "metric": "m", "op": ">", "threshold": 1,
                                     "escalate_after": 120, "escalate_to": ["slack", "email"]}])
        self.assertEqual(built[0].escalate_after, 120)
        self.assertEqual(built[0].escalate_to, ["slack", "email"])
        default = alerts.build_rules([{"name": "x", "metric": "m", "op": ">", "threshold": 1}])
        self.assertEqual(default[0].escalate_after, 0)
        self.assertEqual(default[0].escalate_to, [])

    def test_build_rules_rejects_negative_escalate_after(self):
        with self.assertRaisesRegex(ValueError, "^escalate_after:"):
            alerts.build_rules([{"name": "x", "metric": "m", "op": ">", "threshold": 1, "escalate_after": -1}])

    def test_build_rules_rejects_too_many_escalate_to(self):
        names = [f"n{i}" for i in range(11)]
        with self.assertRaisesRegex(ValueError, "^escalate_to:"):
            alerts.build_rules([{"name": "x", "metric": "m", "op": ">", "threshold": 1, "escalate_to": names}])


if __name__ == "__main__":
    unittest.main()
