from collections import deque
from math import ceil
from time import monotonic


class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int, window_seconds: int) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str) -> int | None:
        """Return None if allowed, or retry-after seconds if rate-limited."""
        now = monotonic()
        cutoff = now - self.window_seconds
        bucket = self._hits.setdefault(key, deque())
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

        if len(bucket) >= self.max_requests:
            return max(1, ceil(bucket[0] + self.window_seconds - now))

        bucket.append(now)
        return None

    def reset(self) -> None:
        self._hits.clear()
