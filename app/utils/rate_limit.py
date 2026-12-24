"""Thread-safe sliding-window in-memory rate limiter for auth sensitivity endpoints."""
from collections import defaultdict, deque
import threading
import time

from app.exceptions.errors import TooManyRequestsError


class SlidingWindowRateLimiter:
    def __init__(self) -> None:
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._cooldowns: dict[str, float] = {}
        self._lock = threading.Lock()

    def check(self, key: str, max_requests: int, window_seconds: int, message: str) -> None:
        now = time.monotonic()
        cutoff = now - window_seconds
        with self._lock:
            bucket = self._buckets[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= max_requests:
                raise TooManyRequestsError(message)
            bucket.append(now)

    def check_and_mark_cooldown(self, key: str, cooldown_seconds: int, message: str) -> None:
        if cooldown_seconds <= 0:
            return
        now = time.monotonic()
        with self._lock:
            last = self._cooldowns.get(key)
            if last is not None and (now - last) < cooldown_seconds:
                remaining = max(1, int(cooldown_seconds - (now - last)))
                raise TooManyRequestsError(f"{message} ({remaining}s remaining)")
            self._cooldowns[key] = now

    def mark_cooldown(self, key: str) -> None:
        with self._lock:
            self._cooldowns[key] = time.monotonic()

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
            self._cooldowns.clear()


otp_rate_limiter = SlidingWindowRateLimiter()
