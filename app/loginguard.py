"""Slows down password guessing: too many failed logins in a short time lock further tries for a while.

Two limits, both over a sliding window of WINDOW_SECONDS:
  - the same username from the same client address: MAX_PER_USER_AND_IP failures;
  - the same client address, whatever username: MAX_PER_IP failures (one machine trying many accounts).

There is deliberately no lock on a username alone: anyone who knows a username could then keep its owner
locked out just by typing wrong passwords. Keyed with the address, a stranger can only lock themself out.

Kept in memory: the app runs as one process, and a restart (which forgets the counts) takes longer
than the few guesses it would give back. A successful login clears that username's count for the address.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from . import config

WINDOW_SECONDS = 15 * 60
MAX_PER_USER_AND_IP = 5
MAX_PER_IP = 20
MAX_KEYS = 10_000  # bounded memory, whatever the traffic

_failures: dict[tuple, deque] = {}
_lock = threading.Lock()


def client_address(scope) -> str:
    """The visitor's address. On Render the app sees Render's proxy, which passes the visitor on in
    X-Forwarded-For; the last entry is the one the proxy added, so a visitor cannot choose it by sending
    their own header (earlier entries can be anything). Elsewhere it is the direct connection."""
    if config.BEHIND_PROXY:
        forwarded = dict(scope.get("headers") or []).get(b"x-forwarded-for", b"").decode("latin-1")
        last = forwarded.split(",")[-1].strip()
        if last:
            return last[:64]
    client = scope.get("client")
    return client[0] if client else "unknown"


def _keys(username: str, address: str) -> list[tuple[tuple, int]]:
    return [(("user", username.strip().lower(), address), MAX_PER_USER_AND_IP), (("ip", address), MAX_PER_IP)]


def _recent(key: tuple, now: float) -> deque:
    times = _failures.get(key)
    if times is None:
        return deque()
    while times and now - times[0] >= WINDOW_SECONDS:
        times.popleft()
    if not times:
        del _failures[key]
    return times


def retry_after(username: str, address: str) -> int:
    """Seconds until this login may be tried again; 0 when it is allowed now."""
    now = time.monotonic()
    wait = 0.0
    with _lock:
        for key, limit in _keys(username, address):
            times = _recent(key, now)
            if len(times) >= limit:
                wait = max(wait, times[-limit] + WINDOW_SECONDS - now)
    return int(wait) + 1 if wait > 0 else 0


def record_failure(username: str, address: str) -> None:
    now = time.monotonic()
    with _lock:
        if len(_failures) >= MAX_KEYS:  # drop expired entries first, then the oldest ones
            for key in list(_failures):
                _recent(key, now)
            while len(_failures) >= MAX_KEYS:
                _failures.pop(next(iter(_failures)))
        for key, _limit in _keys(username, address):
            _failures.setdefault(key, deque()).append(now)


def record_success(username: str, address: str) -> None:
    with _lock:
        _failures.pop(_keys(username, address)[0][0], None)


def reset() -> None:
    with _lock:
        _failures.clear()
