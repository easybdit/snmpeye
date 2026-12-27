"""Threshold alerts and notifiers (webhook, Slack, Telegram, email).

A rule compares one metric with a threshold. The manager remembers which
alerts are firing and sends a notification only when the state changes:
"firing" once, and "resolved" once when it clears. This avoids a flood of
repeated messages.

A rule can have active hours, and a device can be in maintenance. An alert that
starts while it is quiet is shown but not sent. It is sent when the quiet time
ends, if it is still firing then.
"""

from __future__ import annotations

import json
import logging
import operator
import re
import smtplib
import ssl
import time
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email.message import EmailMessage
from typing import Callable
from zoneinfo import ZoneInfo

from .collector import Sample, TargetResult

log = logging.getLogger("snmpeye.alerts")

OPS: dict[str, Callable[[float, float], bool]] = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
}
SEVERITIES = ("info", "warning", "critical")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


@dataclass(frozen=True)
class Schedule:
    """When a rule may notify. Minutes from midnight; an end before the start passes midnight."""
    start: int = 0
    end: int = 1440
    days: tuple[int, ...] = (0, 1, 2, 3, 4, 5, 6)
    zone: str = "UTC"

    def open_at(self, timestamp: float) -> bool:
        local = datetime.fromtimestamp(timestamp, ZoneInfo(self.zone))
        minute = local.hour * 60 + local.minute
        if self.start < self.end:
            return local.weekday() in self.days and self.start <= minute < self.end
        # Overnight: the part after midnight belongs to the day before.
        if minute >= self.start:
            return local.weekday() in self.days
        return minute < self.end and (local - timedelta(days=1)).weekday() in self.days


@dataclass(frozen=True)
class AlertRule:
    name: str
    metric: str  # "up" for "target is reachable" (1 or 0), or any metric name
    op: str
    threshold: float
    target: str = ""  # optional: only this target / agent host
    severity: str = "warning"
    description: str = ""
    # Fire only after the condition held for this many consecutive evaluations
    # (per label set). 0 means fire on the first match, as before.
    hold: int = 0
    # Escalation: after the alert has been firing continuously for this many
    # seconds (0 = off), send one "escalated" event per firing episode, only to
    # the notifiers whose name is in escalate_to.
    escalate_after: int = 0
    escalate_to: list[str] = field(default_factory=list)
    # More than one step: (seconds, notifier names), in time order. Replaces the two fields above.
    escalation: tuple[tuple[int, tuple[str, ...]], ...] = ()
    schedule: Schedule | None = None  # None: always

    def steps(self) -> tuple[tuple[int, tuple[str, ...]], ...]:
        if self.escalation:
            return self.escalation
        if self.escalate_after > 0 and self.escalate_to:
            return ((self.escalate_after, tuple(self.escalate_to)),)
        return ()


@dataclass(frozen=True)
class AlertEvent:
    rule: str
    state: str  # "firing", "resolved", "escalated" or "trap"
    severity: str
    labels: dict[str, str]
    value: float
    description: str
    timestamp: float = field(default_factory=time.time)

    def title(self) -> str:
        where = ", ".join(f"{k}={v}" for k, v in sorted(self.labels.items())) or "global"
        if self.state == "trap":
            return f"[TRAP] {self.rule} from {self.labels.get('target', 'unknown')}"
        return f"[{self.state.upper()}] {self.rule} ({self.severity}) on {where}: value {self.value:g}"

    def as_dict(self) -> dict:
        return {
            "rule": self.rule,
            "state": self.state,
            "severity": self.severity,
            "labels": self.labels,
            "value": self.value,
            "description": self.description,
            "timestamp": int(self.timestamp),
            "title": self.title(),
        }


def _observations(results: list[TargetResult], agent_samples: list[Sample]):
    """Yield (metric, labels dict, value) for every value the rules can see."""
    for r in results:
        yield "up", {"target": r.name}, 1.0 if r.up else 0.0
        for s in r.samples:
            labels = {"target": r.name, **dict(s.labels)}
            yield s.metric, labels, s.value
    for s in agent_samples:
        yield s.metric, dict(s.labels), s.value


@dataclass
class _Episode:
    """One continuous firing period of a (rule, labels) pair."""
    rule: AlertRule
    labels: dict[str, str]
    since: float
    value: float
    escalated: int = 0  # escalation steps already sent
    held: AlertEvent | None = None  # the firing event, while quiet time keeps it back


class AlertManager:
    def __init__(self, rules: list[AlertRule], notifiers: list["Notifier"], in_maintenance=None):
        self.rules = rules
        # in_maintenance(name, now) -> bool, for a device or host name
        self.in_maintenance = in_maintenance or (lambda name, now: False)
        self.notifiers = notifiers
        self._firing: set[tuple[str, tuple]] = set()
        self._history: list[dict] = []  # newest last, kept in memory
        self.history_limit = 200
        # Consecutive evaluations in which the condition was true, per (rule, labels).
        self._streak: dict[tuple[str, tuple], int] = {}
        # Firing episodes, per (rule, labels): when they started, for escalation.
        self._episodes: dict[tuple[str, tuple], _Episode] = {}

    def _quiet(self, rule: AlertRule, labels: dict[str, str], now: float) -> bool:
        if rule.schedule is not None and not rule.schedule.open_at(now):
            return True
        return self.in_maintenance(labels.get("target") or labels.get("host") or "", now)

    def evaluate(self, results: list[TargetResult], agent_samples: list[Sample],
                 now: float | None = None) -> list[AlertEvent]:
        now = time.time() if now is None else now
        now_firing: set[tuple[str, tuple]] = set()
        observed: set[tuple[str, tuple]] = set()
        new_streak: dict[tuple[str, tuple], int] = {}  # only keys true in this evaluation
        events: list[AlertEvent] = []
        started: dict[int, _Episode] = {}  # id(event) -> its episode
        ended: dict[int, _Episode | None] = {}
        observations = list(_observations(results, agent_samples))
        for rule in self.rules:
            compare = OPS[rule.op]
            needed = max(rule.hold, 1)
            for metric, labels, value in observations:
                if metric != rule.metric:
                    continue
                if rule.target and labels.get("target") != rule.target and labels.get("host") != rule.target:
                    continue
                key = (rule.name, tuple(sorted(labels.items())))
                observed.add(key)
                if compare(value, rule.threshold):
                    streak = self._streak.get(key, 0) + 1
                    new_streak[key] = streak
                    if streak >= needed:
                        now_firing.add(key)
                        if key not in self._firing:
                            events.append(AlertEvent(rule.name, "firing", rule.severity, labels, value,
                                                     rule.description, timestamp=now))
                            self._episodes[key] = _Episode(rule, dict(labels), now, value)
                            started[id(events[-1])] = self._episodes[key]
                        elif key in self._episodes:
                            self._episodes[key].value = value
                elif key in self._firing:
                    events.append(AlertEvent(rule.name, "resolved", rule.severity, labels, value,
                                             rule.description, timestamp=now))
                    ended[id(events[-1])] = self._episodes.pop(key, None)
        # A false evaluation resets the count; a key not seen this round drops
        # its count too, so only consecutive evaluations add up.
        self._streak = new_streak
        # A firing alert whose source stopped reporting stays firing: no data
        # is not the same as "recovered". It clears only when a value is seen again.
        self._firing = now_firing | {k for k in self._firing if k not in observed}
        self._episodes = {k: ep for k, ep in self._episodes.items() if k in self._firing}
        # Alerts kept back by quiet time are sent when it ends. Their escalation clock starts then.
        released: list[AlertEvent] = []
        for ep in self._episodes.values():
            if ep.held is not None and not self._quiet(ep.rule, ep.labels, now):
                released.append(ep.held)
                ep.held, ep.since = None, now
        # Escalation: each step once per firing episode, only to the notifiers it names.
        escalations: list[tuple[AlertEvent, set[str]]] = []
        for ep in self._episodes.values():
            rule, steps = ep.rule, ep.rule.steps()
            if ep.held is not None or ep.escalated >= len(steps) or self._quiet(rule, ep.labels, now):
                continue
            while ep.escalated < len(steps) and now - ep.since >= steps[ep.escalated][0]:
                escalations.append((
                    AlertEvent(rule.name, "escalated", rule.severity, ep.labels, ep.value,
                               rule.description, timestamp=now),
                    set(steps[ep.escalated][1]),
                ))
                ep.escalated += 1
        everyone = [n for n in self.notifiers if not n.escalation_only]
        for event in events:
            episode = started.get(id(event))
            if episode is not None and self._quiet(episode.rule, episode.labels, now):
                episode.held = event
                self._record(event)
                continue
            finished = ended.get(id(event))
            if finished is not None and finished.held is not None:
                self._record(event)  # nobody was told that it started
                continue
            # Channels that only get escalations also hear that an escalated alert is over.
            called = {name for _, names in finished.rule.steps()[:finished.escalated] for name in names} if finished else set()
            self._dispatch(event, everyone + [n for n in self.notifiers if n.escalation_only and n.name in called])
        for event in released:
            self._send(event, everyone)
        for event, names in escalations:
            self._dispatch(event, [n for n in self.notifiers if n.name in names])
            events.append(event)
        return events

    def notify_trap(self, source: str, name: str, detail: str) -> None:
        """Send one event for a received SNMP trap, unless its device is in maintenance."""
        event = AlertEvent(name, "trap", "warning", {"target": source}, 1.0, detail)
        if self.in_maintenance(source, event.timestamp):
            self._record(event)
        else:
            self._dispatch(event, [n for n in self.notifiers if not n.escalation_only])

    def _dispatch(self, event: AlertEvent, notifiers: list["Notifier"]) -> None:
        self._record(event)
        self._send(event, notifiers)

    def _send(self, event: AlertEvent, notifiers: list["Notifier"]) -> None:
        for notifier in notifiers:
            try:
                notifier.send(event)
            except Exception as exc:  # one broken channel must not stop the others
                log.warning("notifier %s failed: %s", notifier.name, exc)

    def _record(self, event: AlertEvent) -> None:
        self._history.append(event.as_dict())
        del self._history[: max(0, len(self._history) - self.history_limit)]

    def history(self) -> list[dict]:
        return list(reversed(self._history))

    def active(self) -> list[dict]:
        return [
            {"rule": name, "labels": dict(labels)}
            for name, labels in sorted(self._firing)
        ]


# ---------------------------------------------------------------- notifiers

class Notifier:
    name = "base"
    escalation_only = False  # True: gets only the escalations that name it

    def send(self, event: AlertEvent) -> None:  # pragma: no cover - overridden
        raise NotImplementedError


def _post_json(url: str, payload: dict, timeout: float = 10.0) -> None:
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "snmpeye"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (URL set by the admin)
        if resp.status >= 300:
            raise RuntimeError(f"HTTP {resp.status}")


class WebhookNotifier(Notifier):
    """Generic JSON webhook. Works with most automation tools."""

    name = "webhook"

    def __init__(self, url: str):
        self.url = url

    def send(self, event: AlertEvent) -> None:
        _post_json(self.url, event.as_dict())


class SlackNotifier(Notifier):
    """Slack-compatible incoming webhook (also works with Mattermost and Discord-style text)."""

    name = "slack"

    def __init__(self, url: str):
        self.url = url

    def send(self, event: AlertEvent) -> None:
        _post_json(self.url, {"text": event.title() + (f"\n{event.description}" if event.description else "")})


class TelegramNotifier(Notifier):
    name = "telegram"

    def __init__(self, token: str, chat_id: str):
        self.token = token
        self.chat_id = chat_id

    def send(self, event: AlertEvent) -> None:
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        text = event.title() + (f"\n{event.description}" if event.description else "")
        _post_json(url, {"chat_id": self.chat_id, "text": text, "disable_web_page_preview": True})


class EmailNotifier(Notifier):
    name = "email"

    def __init__(self, host: str, port: int, sender: str, recipients: list[str],
                 username: str = "", password: str = "", starttls: bool = True):
        self.host = host
        self.port = port
        self.sender = sender
        self.recipients = recipients
        self.username = username
        self.password = password
        self.starttls = starttls

    def send(self, event: AlertEvent) -> None:
        msg = EmailMessage()
        msg["Subject"] = event.title()
        msg["From"] = self.sender
        msg["To"] = ", ".join(self.recipients)
        msg.set_content(
            f"{event.title()}\n\n{event.description}\n\n"
            f"Time (UTC): {time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(event.timestamp))}\n"
        )
        with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
            if self.starttls:
                smtp.starttls(context=ssl.create_default_context())
            if self.username:
                smtp.login(self.username, self.password)
            smtp.send_message(msg)


def build_notifier(spec: dict, env: Callable[[str], str | None]) -> Notifier:
    """Create a notifier from a [[notifier]] table. Secrets come from env variables."""
    notifier = _build_notifier(spec, env)
    if spec.get("name"):
        notifier.name = str(spec["name"])
    notifier.escalation_only = bool(spec.get("escalation_only", False))
    return notifier


def _build_notifier(spec: dict, env: Callable[[str], str | None]) -> Notifier:
    kind = spec.get("type")

    def secret(key: str) -> str:
        env_name = spec.get(key + "_env", "")
        value = env(env_name) if env_name else None
        if not value:
            raise ValueError(f"notifier {kind}: environment variable {env_name or key} is not set")
        return value

    if kind == "webhook":
        return WebhookNotifier(secret("url"))
    if kind == "slack":
        return SlackNotifier(secret("url"))
    if kind == "telegram":
        return TelegramNotifier(secret("token"), str(spec["chat_id"]))
    if kind == "email":
        return EmailNotifier(
            host=str(spec["smtp_host"]),
            port=int(spec.get("smtp_port", 587)),
            sender=str(spec["from"]),
            recipients=[str(r) for r in spec["to"]],
            username=str(spec.get("username", "")),
            password=(env(spec["password_env"]) or "") if spec.get("password_env") else "",
            starttls=bool(spec.get("starttls", True)),
        )
    raise ValueError(f"unknown notifier type: {kind!r}")



# ------------------------------------------------------------ building

def _build_escalation(raw: object, where: str) -> tuple[tuple[int, tuple[str, ...]], ...]:
    if not isinstance(raw, list) or len(raw) > 10:
        raise ValueError(f"escalation: must be a list of at most 10 steps ({where})")
    steps = []
    for step in raw:
        after = step.get("after") if isinstance(step, dict) else None
        to = step.get("to") if isinstance(step, dict) else None
        if isinstance(after, bool) or not isinstance(after, int) or not 1 <= after <= 604800:
            raise ValueError(f"escalation: 'after' must be from 1 to 604800 seconds ({where})")
        if not isinstance(to, list) or not 1 <= len(to) <= 10 or not all(isinstance(n, str) for n in to):
            raise ValueError(f"escalation: 'to' must be a list of 1-10 notifier names ({where})")
        steps.append((after, tuple(to)))
    return tuple(sorted(steps, key=lambda s: s[0]))


def _build_schedule(raw: dict, where: str) -> Schedule | None:
    if not any(k in raw for k in ("active_hours", "active_days", "timezone")):
        return None
    start, end = 0, 1440
    if "active_hours" in raw:
        match = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)-(?:([01]\d|2[0-3]):([0-5]\d)|24:00)", str(raw["active_hours"]))
        if not match:
            raise ValueError(f'active_hours: must look like "08:00-20:00" ({where})')
        start = int(match[1]) * 60 + int(match[2])
        end = int(match[3]) * 60 + int(match[4]) if match[3] else 1440
        if start == end:
            raise ValueError(f"active_hours: start and end are the same ({where})")
    days = raw.get("active_days", list(DAYS))
    if not isinstance(days, list) or not days or any(d not in DAYS for d in days):
        raise ValueError(f"active_days: must be a list of {', '.join(DAYS)} ({where})")
    zone = str(raw.get("timezone", "UTC"))
    try:
        ZoneInfo(zone)
    except Exception:
        raise ValueError(f"timezone: unknown name {zone!r}, use one like Asia/Dhaka ({where})") from None
    return Schedule(start, end, tuple(sorted(DAYS.index(d) for d in days)), zone)


def build_rules(raw: list[dict]) -> list[AlertRule]:
    rules = []
    for i, r in enumerate(raw):
        where = f"alert {r.get('name', i + 1)!r}"
        op = str(r["op"])
        if op not in OPS:
            raise ValueError(f"{where}: op must be one of {', '.join(OPS)}")
        severity = str(r.get("severity", "warning"))
        if severity not in SEVERITIES:
            raise ValueError(f"{where}: severity must be one of {', '.join(SEVERITIES)}")
        try:
            hold = int(r.get("hold", 0))
        except (TypeError, ValueError):
            raise ValueError(f"hold: must be an integer from 0 to 1000 ({where})") from None
        if not 0 <= hold <= 1000:
            raise ValueError(f"hold: must be from 0 to 1000 ({where}), got {hold}")
        try:
            escalate_after = int(r.get("escalate_after", 0))
        except (TypeError, ValueError):
            raise ValueError(f"escalate_after: must be an integer from 0 to 604800 ({where})") from None
        if not 0 <= escalate_after <= 604800:
            raise ValueError(f"escalate_after: must be from 0 to 604800 ({where}), got {escalate_after}")
        escalate_to = r.get("escalate_to", [])
        if not isinstance(escalate_to, list) or not all(isinstance(n, str) for n in escalate_to):
            raise ValueError(f"escalate_to: must be a list of notifier names ({where})")
        if len(escalate_to) > 10:
            raise ValueError(f"escalate_to: at most 10 notifier names ({where}), got {len(escalate_to)}")
        rules.append(AlertRule(
            name=str(r["name"]),
            metric=str(r["metric"]),
            op=op,
            threshold=float(r["threshold"]),
            target=str(r.get("target", "")),
            severity=severity,
            description=str(r.get("description", "")),
            hold=hold,
            escalate_after=escalate_after,
            escalate_to=list(escalate_to),
            escalation=_build_escalation(r["escalation"], where) if "escalation" in r else (),
            schedule=_build_schedule(r, where),
        ))
    return rules


def build_manager(raw_rules: list[dict], raw_notifiers: list[dict],
                  env: Callable[[str], str | None]) -> AlertManager:
    notifiers = [build_notifier(n, env) for n in raw_notifiers]
    rules = build_rules(raw_rules)
    known = {n.name for n in notifiers}
    for rule in rules:
        for _, names in rule.steps():
            for name in names:
                if name not in known:
                    raise ValueError(f"alert {rule.name!r}: escalates to {name!r}, but no [[notifier]] has that name")
    return AlertManager(rules, notifiers)
