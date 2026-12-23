"""Rate limiting and spam detection guardrails for CityOps API."""

from collections import deque
import hashlib
import time


class SlidingWindowRateLimiter:
    """Bounded per-client sliding-window rate limiter."""

    def __init__(
        self,
        max_requests: int = 120,
        window_seconds: int = 60,
        max_keys: int = 10_000,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._hits: dict[str, deque[float]] = {}

    def _evict_expired(self, cutoff: float) -> None:
        expired = [k for k, q in self._hits.items() if not q or q[-1] < cutoff]
        for k in expired:
            self._hits.pop(k, None)
        while len(self._hits) >= self.max_keys:
            oldest_key = next(iter(self._hits))
            self._hits.pop(oldest_key, None)

    def allow(self, client_key: str, now: float | None = None) -> bool:
        t = now if now is not None else time.monotonic()
        cutoff = t - self.window_seconds
        if client_key not in self._hits and len(self._hits) >= self.max_keys:
            self._evict_expired(cutoff)
        q = self._hits.setdefault(client_key, deque())
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= self.max_requests:
            return False
        q.append(t)
        return True


class SpamDetector:
    """Bounded detector for identical/repetitive spam bursts within a short window."""

    def __init__(
        self,
        max_identical: int = 5,
        window_seconds: int = 60,
        max_keys: int = 10_000,
    ) -> None:
        self.max_identical = max_identical
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._recent: dict[str, deque[float]] = {}

    def _evict_expired(self, cutoff: float) -> None:
        expired = [k for k, q in self._recent.items() if not q or q[-1] < cutoff]
        for k in expired:
            self._recent.pop(k, None)
        while len(self._recent) >= self.max_keys:
            oldest_key = next(iter(self._recent))
            self._recent.pop(oldest_key, None)

    def is_spam(self, text: str, client_key: str = "global", now: float | None = None) -> bool:
        t = now if now is not None else time.monotonic()
        cutoff = t - self.window_seconds
        digest = hashlib.sha256(f"{client_key}:{text.strip().lower()}".encode("utf-8")).hexdigest()
        if digest not in self._recent and len(self._recent) >= self.max_keys:
            self._evict_expired(cutoff)
        q = self._recent.setdefault(digest, deque())
        while q and q[0] < cutoff:
            q.popleft()
        q.append(t)
        return len(q) > self.max_identical
