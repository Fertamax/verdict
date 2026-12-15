"""Thread-safe per-upstream rate limiting (stdlib only).

One shared limiter per upstream name bounds the total request
start rate across every client instance and thread, so parallel
branches cannot burst a provider into a 429. Slots are reserved
under a lock and the wait happens outside it, so callers sleep
concurrently while their start times stay spaced.
"""

from __future__ import annotations

import threading
import time


class RateLimiter:
    """Spaces call starts at least `interval` seconds apart."""

    def __init__(self, interval: float = 0.0, sleep_fn=time.sleep,
                 clock=time.monotonic):
        self.interval = max(0.0, float(interval or 0.0))
        self._sleep = sleep_fn
        self._clock = clock
        self._lock = threading.Lock()
        self._next_slot = 0.0

    def wait(self) -> None:
        if self.interval <= 0:
            return
        with self._lock:
            now = self._clock()
            slot = max(now, self._next_slot)
            self._next_slot = slot + self.interval
            delay = slot - now
        if delay > 0:
            self._sleep(delay)


_registry: dict[tuple[str, float], RateLimiter] = {}
_registry_lock = threading.Lock()


def shared_limiter(name: str, interval: float) -> RateLimiter:
    """The process-wide limiter for one upstream.

    Keyed by name and interval, so a zero interval in tests
    never inherits production spacing and production clients,
    which all pass the same interval per upstream, share one
    limiter.
    """
    interval = max(0.0, float(interval or 0.0))
    key = (name, interval)
    with _registry_lock:
        limiter = _registry.get(key)
        if limiter is None:
            limiter = RateLimiter(interval)
            _registry[key] = limiter
        return limiter
