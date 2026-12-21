"""Rate limiting and spam detection guardrails for CityOps API."""

from collections import deque
import hashlib
import time


class SlidingWindowRateLimiter:
    """Per-client sliding-window rate limiter."""

    def __init__(self, max_requests: int = 120, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = {}

    def allow(self, client_key: str, now: float | None = None) -> bool:
        t = now if now is not None else time.monotonic()
        q = self._hits.setdefault(client_key, deque())
        cutoff = t - self.window_seconds
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= self.max_requests:
            return False
        q.append(t)
        return True


class SpamDetector:
    """Detects identical/repetitive spam bursts from the same source within a short window."""

    def __init__(self, max_identical: int = 5, window_seconds: int = 60) -> None:
        self.max_identical = max_identical
        self.window_seconds = window_seconds
        self._recent: dict[str, deque[float]] = {}

    def is_spam(self, text: str, client_key: str = "global", now: float | None = None) -> bool:
        t = now if now is not None else time.monotonic()
        digest = hashlib.sha256(f"{client_key}:{text.strip().lower()}".encode("utf-8")).hexdigest()
        q = self._recent.setdefault(digest, deque())
        cutoff = t - self.window_seconds
        while q and q[0] < cutoff:
            q.popleft()
        q.append(t)
        return len(q) > self.max_identical
