"""Maintenance windows: planned work during which alerts stay quiet and SLA samples are not counted."""

from __future__ import annotations

import json
import secrets
import threading
import time

KEY = "maintenance"
MAX_WINDOWS = 200
MAX_SECONDS = 30 * 86400
KEEP_FINISHED = 30 * 86400


class Maintenance:
    """The list of windows, stored as one setting in the database."""

    def __init__(self, store):
        self._store = store
        self._lock = threading.Lock()
        self._cache: list[dict] | None = None

    def list(self) -> list[dict]:
        with self._lock:
            return [dict(w) for w in self._load()]

    def _load(self) -> list[dict]:
        if self._cache is None:
            raw = self._store.get_setting(KEY)
            try:
                self._cache = json.loads(raw) if raw else []
            except ValueError:
                self._cache = []
        return self._cache

    def _save(self, windows: list[dict]) -> None:
        self._store.set_setting(KEY, json.dumps(windows))
        self._cache = windows

    def add(self, data: object, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        if not isinstance(data, dict):
            raise ValueError("request: send target, start, end and reason")
        target = str(data.get("target", "")).strip()
        if not target or len(target) > 128:
            raise ValueError("target: a device or host name, or * for everything")
        times = {}
        for field in ("start", "end"):
            value = data.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < 1e11:
                raise ValueError(f"{field}: must be a time in Unix seconds")
            times[field] = int(value)
        if times["end"] <= times["start"]:
            raise ValueError("end: must be after the start")
        if times["end"] <= now:
            raise ValueError("end: is already in the past")
        if times["end"] - times["start"] > MAX_SECONDS:
            raise ValueError("end: a window can be at most 30 days long")
        window = {"id": secrets.token_hex(6), "target": target, **times,
                  "reason": " ".join(str(data.get("reason", "")).split())[:200]}
        with self._lock:
            kept = [w for w in self._load() if w["end"] > now - KEEP_FINISHED]
            if len(kept) >= MAX_WINDOWS:
                raise ValueError(f"at most {MAX_WINDOWS} windows; delete an old one first")
            self._save(sorted([*kept, window], key=lambda w: w["start"]))
        return window

    def delete(self, window_id: str) -> dict | None:
        with self._lock:
            windows = self._load()
            gone = next((w for w in windows if w["id"] == window_id), None)
            if gone is not None:
                self._save([w for w in windows if w["id"] != window_id])
            return gone

    def active(self, name: str, now: float) -> bool:
        with self._lock:
            return any(w["start"] <= now < w["end"] and w["target"] in ("*", name) for w in self._load())
