"""Active hours, maintenance and multi-step escalation."""

import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from snmpeye import alerts
from snmpeye.collector import TargetResult

DHAKA = ZoneInfo("Asia/Dhaka")


def at(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=DHAKA).timestamp()  # 2026-12-28 is a Monday


class Recorder(alerts.Notifier):
    def __init__(self, name, escalation_only=False):
        self.name, self.escalation_only, self.states = name, escalation_only, []

    def send(self, event):
        self.states.append(event.state)


def build(**extra):
    return alerts.build_rules([{"name": "down", "metric": "up", "op": "==", "threshold": 0, **extra}])


def run(manager, up, now):
    return manager.evaluate([TargetResult("r1", up)], [], now=now)


class ScheduleTests(unittest.TestCase):
    def test_windows(self):
        day = build(active_hours="08:00-20:00", active_days=["mon"], timezone="Asia/Dhaka")[0].schedule
        self.assertTrue(day.open_at(at(28, 8)))
        self.assertFalse(day.open_at(at(28, 7, 59)))
        self.assertFalse(day.open_at(at(28, 20)))
        self.assertFalse(day.open_at(at(29, 9)))
        night = build(active_hours="22:00-06:00", active_days=["mon"], timezone="Asia/Dhaka")[0].schedule
        self.assertTrue(night.open_at(at(28, 23)))
        self.assertTrue(night.open_at(at(29, 5)))  # still Monday's night
        self.assertFalse(night.open_at(at(28, 5)))  # that is Sunday's night
        self.assertFalse(night.open_at(at(29, 23)))

    def test_alert_is_sent_when_the_window_opens_if_still_firing(self):
        n = Recorder("slack")
        m = alerts.AlertManager(build(active_hours="08:00-20:00", timezone="Asia/Dhaka"), [n])
        run(m, False, at(28, 3))
        self.assertEqual(n.states, [])
        self.assertEqual(len(m.active()), 1)  # visible in the UI all the same
        run(m, False, at(28, 8))
        run(m, False, at(28, 9))
        run(m, True, at(28, 10))
        self.assertEqual(n.states, ["firing", "resolved"])
        self.assertEqual([e["state"] for e in m.history()], ["resolved", "firing"])

    def test_alert_that_ends_in_quiet_time_sends_nothing(self):
        n = Recorder("slack")
        m = alerts.AlertManager(build(active_hours="08:00-20:00", timezone="Asia/Dhaka"), [n])
        run(m, False, at(28, 3))
        run(m, True, at(28, 4))
        run(m, True, at(28, 9))
        self.assertEqual(n.states, [])
        self.assertEqual(len(m.history()), 2)

    def test_resolve_in_quiet_time_is_sent_when_the_start_was(self):
        n = Recorder("slack")
        m = alerts.AlertManager(build(active_hours="08:00-20:00", timezone="Asia/Dhaka"), [n])
        run(m, False, at(28, 19))
        run(m, True, at(28, 23))
        self.assertEqual(n.states, ["firing", "resolved"])

    def test_maintenance(self):
        n = Recorder("slack")
        m = alerts.AlertManager(build(), [n], in_maintenance=lambda name, now: name == "r1" and now < 100)
        run(m, False, 50)
        m.notify_trap("r1", "linkDown", "")  # uses the real clock, so it is outside the window
        self.assertEqual(n.states, ["trap"])
        run(m, False, 150)
        self.assertEqual(n.states, ["trap", "firing"])

    def test_escalation_steps(self):
        slack, boss, cto = Recorder("slack"), Recorder("boss", True), Recorder("cto", True)
        rules = build(escalation=[{"after": 600, "to": ["cto"]}, {"after": 300, "to": ["boss"]}])
        m = alerts.AlertManager(rules, [slack, boss, cto])
        for now in (0, 299, 300, 400):
            run(m, False, now)
        self.assertEqual((slack.states, boss.states, cto.states), (["firing"], ["escalated"], []))
        run(m, True, 500)  # only those who heard about it hear that it is over
        self.assertEqual((slack.states, boss.states, cto.states), (["firing", "resolved"], ["escalated", "resolved"], []))

    def test_escalation_waits_for_quiet_time(self):
        boss = Recorder("boss", True)
        m = alerts.AlertManager(build(escalation=[{"after": 300, "to": ["boss"]}]), [boss],
                                in_maintenance=lambda name, now: now < 1000)
        for now in (0, 500, 1000, 1200):
            run(m, False, now)
        self.assertEqual(boss.states, [])  # the clock starts when the alert is first sent
        run(m, False, 1300)
        self.assertEqual(boss.states, ["escalated"])

    def test_bad_settings_are_refused(self):
        for bad, field in (({"active_hours": "8-20"}, "active_hours"), ({"active_hours": "08:00-08:00"}, "active_hours"),
                           ({"active_days": ["monday"]}, "active_days"), ({"timezone": "Mars/Base"}, "timezone"),
                           ({"escalation": [{"after": 0, "to": ["x"]}]}, "escalation"),
                           ({"escalation": [{"after": 5, "to": []}]}, "escalation")):
            with self.assertRaisesRegex(ValueError, f"^{field}:"):
                build(**bad)

    def test_escalating_to_an_unknown_notifier_is_refused(self):
        rule = {"name": "down", "metric": "up", "op": "==", "threshold": 0, "escalate_after": 5, "escalate_to": ["boss"]}
        hook = {"type": "webhook", "url_env": "U"}
        with self.assertRaisesRegex(ValueError, "boss"):
            alerts.build_manager([rule], [hook], {"U": "http://x"}.get)
        manager = alerts.build_manager([rule], [{**hook, "name": "boss", "escalation_only": True}], {"U": "http://x"}.get)
        self.assertTrue(manager.notifiers[0].escalation_only)


if __name__ == "__main__":
    unittest.main()
