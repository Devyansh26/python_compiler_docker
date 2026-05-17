"""
rate_limiter.py — sliding-window rate limiter (in-memory).
For production, swap with Redis-backed implementation.
"""

import time
from collections import defaultdict, deque
from threading import Lock


class RateLimiter:
    """Allows *max_rpm* requests per minute per key (e.g. IP address)."""

    def __init__(self, max_rpm: int = 20):
        self.max_rpm  = max_rpm
        self.window   = 60.0          # 1 minute
        self._buckets: dict[str, deque] = defaultdict(deque)
        self._lock    = Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        cutoff = now - self.window

        with self._lock:
            dq = self._buckets[key]

            # Evict timestamps outside the window
            while dq and dq[0] < cutoff:
                dq.popleft()

            if len(dq) >= self.max_rpm:
                return False

            dq.append(now)
            return True
