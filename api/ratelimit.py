"""A small in-memory, per-visitor rate limit for the endpoints that call Claude.

The site is public, so this keeps one visitor from spending the API budget. It's per server process
and resets on restart, which is fine at pilot scale; the key's monthly spend limit is the backstop.
"""

import threading
import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, max_requests: int, window_seconds: float) -> None:
        self.max_requests = max_requests
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, visitor: str, now: float | None = None) -> bool:
        """Record a request from `visitor`; False if it's over the limit for the window."""
        now = time.monotonic() if now is None else now
        with self._lock:
            hits = self._hits[visitor]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.max_requests:
                return False
            hits.append(now)
            return True
