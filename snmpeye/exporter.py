"""Render samples in the Prometheus text exposition format (version 0.0.4)."""

from __future__ import annotations

import math
import re
import time

from .collector import Sample, TargetResult

_NAME_RE = re.compile(r"[^a-zA-Z0-9_]")
_LABEL_RE = re.compile(r"[^a-zA-Z0-9_]")


def metric_name(raw: str) -> str:
    """Make a safe Prometheus metric name under the snmpeye_ prefix."""
    cleaned = _NAME_RE.sub("_", raw).strip("_")
    return f"snmpeye_{cleaned}" if cleaned else "snmpeye_unnamed"


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def _labels(pairs: tuple[tuple[str, str], ...]) -> str:
    if not pairs:
        return ""
    parts = [f'{_LABEL_RE.sub("_", k)}="{_escape(v)}"' for k, v in pairs]
    return "{" + ",".join(parts) + "}"


def _format_value(value: float) -> str:
    if math.isnan(value) or math.isinf(value):
        return "NaN"
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    return repr(value)


def render(results: list[TargetResult], agent_samples: list[Sample] | None = None) -> str:
    """Build the full /metrics body from SNMP results and agent samples."""
    lines: list[str] = []
    now = time.time()

    lines.append("# HELP snmpeye_up 1 if the last SNMP poll of the target succeeded.")
    lines.append("# TYPE snmpeye_up gauge")
    for result in results:
        lines.append(f'snmpeye_up{{target="{_escape(result.name)}"}} {1 if result.up else 0}')

    lines.append("# HELP snmpeye_last_poll_age_seconds Seconds since the last SNMP poll.")
    lines.append("# TYPE snmpeye_last_poll_age_seconds gauge")
    for result in results:
        age = max(0.0, now - result.checked_at) if result.checked_at else -1
        lines.append(f'snmpeye_last_poll_age_seconds{{target="{_escape(result.name)}"}} {_format_value(age)}')

    # The usual Prometheus way to add names: join on (target, ifIndex).
    named = [(r.name, i, n) for r in results for i, n in r.if_names.items()]
    if named:
        lines.append("# HELP snmpeye_if_info Interface names. The value is always 1.")
        lines.append("# TYPE snmpeye_if_info gauge")
        for name, index, text in named:
            lines.append(f"snmpeye_if_info{_labels((('target', name), ('ifIndex', index), ('ifName', text)))} 1")

    # Group samples by metric so each metric has one TYPE line.
    grouped: dict[str, tuple[str, list[Sample]]] = {}
    for result in results:
        for sample in result.samples:
            name = metric_name(sample.metric)
            kind, bucket = grouped.setdefault(name, (sample.kind, []))
            bucket.append(Sample(sample.metric, (("target", result.name),) + sample.labels, sample.value, sample.kind))
    for sample in agent_samples or []:
        name = metric_name(sample.metric)
        kind, bucket = grouped.setdefault(name, (sample.kind, []))
        bucket.append(sample)

    for name in sorted(grouped):
        kind, samples = grouped[name]
        lines.append(f"# TYPE {name} {kind}")
        for sample in samples:
            lines.append(f"{name}{_labels(sample.labels)} {_format_value(sample.value)}")

    return "\n".join(lines) + "\n"
