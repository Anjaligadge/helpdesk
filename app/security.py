"""Passwords, rate limiting and the session secret.

Everything here uses the Python standard library, so there is nothing extra to install.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import secrets
import time
from collections import defaultdict, deque
from pathlib import Path

# ----- passwords --------------------------------------------------------------------------------

# scrypt parameters (memory about 16 MB, about 50 ms per check on a normal computer).
_N, _R, _P = 2**14, 8, 1
MIN_PASSWORD_LENGTH = 10
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,49}$")


def hash_password(password: str) -> str:
    """Return 'scrypt$N$r$p$salt$hash' with a fresh random salt."""
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    b64 = lambda raw: base64.b64encode(raw).decode()  # noqa: E731
    return f"scrypt${_N}${_R}${_P}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt),
                                n=int(n), r=int(r), p=int(p), dklen=len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# Checked against when a username does not exist, so a wrong username and a wrong password take
# about the same time and an attacker cannot tell which usernames are real.
DUMMY_HASH = hash_password("not-a-real-password")


def password_problem(password: str) -> str | None:
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Use a password of at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > 200:
        return "Use a password of 200 characters or fewer."
    return None


def generate_password() -> str:
    """Random password for demo and reset: 14 characters, easy to read out (no 0/O or 1/l)."""
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(14))


# ----- rate limiting ----------------------------------------------------------------------------

class RateLimiter:
    """Allow at most ``limit`` events per ``window`` seconds for each key (for example a client address).

    Counts are kept in memory, so they reset when the app restarts and are not shared between
    several server processes. That is fine for one small helpdesk process.
    """

    def __init__(self, limit: int, window: float, clock=time.monotonic, sweep_at: int = 1000):
        self.limit, self.window, self.clock, self.sweep_at = limit, window, clock, sweep_at
        self._events: dict[str, deque[float]] = defaultdict(deque)

    def _sweep(self) -> None:
        """Forget keys whose events have all expired, so many one-off visitors cannot fill memory."""
        cutoff = self.clock() - self.window
        for key in [k for k, events in self._events.items() if not events or events[-1] <= cutoff]:
            del self._events[key]

    def _trim(self, key: str) -> deque[float]:
        events, cutoff = self._events[key], self.clock() - self.window
        while events and events[0] <= cutoff:
            events.popleft()
        if not events:
            self._events.pop(key, None)
            return self._events[key]   # a fresh, empty deque
        return events

    def retry_after(self, key: str) -> int | None:
        """Seconds to wait if the key is over the limit, otherwise None."""
        events = self._trim(key)
        if len(events) < self.limit:
            return None
        return max(1, int(events[0] + self.window - self.clock()) + 1)

    def hit(self, key: str) -> None:
        if len(self._events) > self.sweep_at:
            self._sweep()
        self._trim(key).append(self.clock())

    def attempt(self, key: str) -> int | None:
        """Check, and record the event if it is allowed. Returns seconds to wait when refused."""
        wait = self.retry_after(key)
        if wait is None:
            self.hit(key)
        return wait

    def reset(self, key: str) -> None:
        self._events.pop(key, None)


# ----- session secret ---------------------------------------------------------------------------

def load_or_create_secret(path: Path) -> str:
    """The key that signs login cookies. Created once, kept in a private file next to the database.

    HELPDESK_SECRET_KEY overrides it (useful when several copies of the app must share logins).
    """
    from_env = os.environ.get("HELPDESK_SECRET_KEY")
    if from_env:
        return from_env
    if path.exists():
        return path.read_text().strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    secret = secrets.token_hex(32)
    # 0o600: only the owner can read it (ignored on Windows, which has its own file permissions)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write(secret)
    return secret
