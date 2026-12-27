"""Admin sign-in: password hashing (PBKDF2, standard library), sessions and login rate limiting.

The admin password is chosen by the person who sets up SNMPeye, in the setup
wizard, and is stored only as a salted PBKDF2-SHA256 hash. It is never sent back.
Sessions live in memory: after a restart everyone signs in again.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time

ITERATIONS = 390_000
MIN_PASSWORD = 12
SESSION_SECONDS = 12 * 3600
LOGIN_WINDOW = 300  # seconds
LOGIN_MAX_FAILURES = 5


def hash_password(password: str, iterations: int = ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, iterations, salt_hex, digest_hex = stored.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


def check_new_password(password: str, confirm: str) -> str:
    """Return an error message, or an empty string when the new password is acceptable."""
    if password != confirm:
        return "The two passwords do not match."
    if len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters."
    if len(password) > 256:
        return "Use at most 256 characters."
    if password.strip() != password:
        return "The password must not start or end with a space."
    return ""


RECOVERY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0, O, 1, I, L


def generate_recovery_code() -> str:
    """A 20-character code shown once, in four groups: XXXXX-XXXXX-XXXXX-XXXXX."""
    raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(20))
    return "-".join(raw[i:i + 5] for i in range(0, 20, 5))


def normalize_recovery_code(code: str) -> str:
    """Accept the code with or without dashes, spaces or lower case."""
    return "".join(ch for ch in code.upper() if ch in RECOVERY_ALPHABET)


class Sessions:
    """In-memory session table. Only a hash of each session id is kept.

    Each session remembers when it was created, so a password reset can end every
    session that started before it (see valid(..., not_before=...)).
    """

    def __init__(self, lifetime: float = SESSION_SECONDS):
        self._lifetime = lifetime
        self._lock = threading.Lock()
        self._sessions: dict[str, tuple[float, float, str, str]] = {}  # sha256(id) -> (created, expiry, role, user)

    @staticmethod
    def _key(session_id: str) -> str:
        return hashlib.sha256(session_id.encode("utf-8")).hexdigest()

    def create(self, role: str = "admin", user: str = "admin") -> str:
        session_id = secrets.token_urlsafe(32)
        with self._lock:
            self._prune()
            now = time.time()
            self._sessions[self._key(session_id)] = (now, now + self._lifetime, role, user)
        return session_id

    def info(self, session_id: str, not_before: float = 0.0) -> tuple[str, str] | None:
        """(role, user) for a valid session, otherwise None."""
        if not session_id:
            return None
        with self._lock:
            entry = self._sessions.get(self._key(session_id))
            if entry is None:
                return None
            created, expiry, role, user = entry
            if expiry < time.time() or created < not_before:
                return None
            return role, user

    def valid(self, session_id: str, not_before: float = 0.0) -> bool:
        if not session_id:
            return False
        with self._lock:
            entry = self._sessions.get(self._key(session_id))
            if entry is None:
                return False
            created, expiry, _role, _user = entry
            return expiry >= time.time() and created >= not_before

    def revoke_all(self) -> None:
        with self._lock:
            self._sessions.clear()

    def revoke(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(self._key(session_id), None)

    def _prune(self) -> None:
        now = time.time()
        for key in [k for k, (_, exp, _r, _u) in self._sessions.items() if exp < now]:
            del self._sessions[key]


class LoginLimiter:
    """Blocks an address after too many failed sign-ins within a short window."""

    def __init__(self, max_failures: int = LOGIN_MAX_FAILURES, window: float = LOGIN_WINDOW):
        self._max = max_failures
        self._window = window
        self._lock = threading.Lock()
        self._failures: dict[str, list[float]] = {}

    def blocked(self, address: str) -> bool:
        with self._lock:
            return len(self._recent(address)) >= self._max

    def failed(self, address: str) -> None:
        with self._lock:
            self._failures[address] = self._recent(address) + [time.time()]

    def succeeded(self, address: str) -> None:
        with self._lock:
            self._failures.pop(address, None)

    def _recent(self, address: str) -> list[float]:
        cutoff = time.time() - self._window
        return [t for t in self._failures.get(address, []) if t >= cutoff]
