"""Redis-backed shared locking and request rate limiting."""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from services.common.config import get_settings


class RedisLock:
    """Distributed lock used to serialize idempotent and duplicate complaint processing."""

    def __init__(self, client: Any | None = None) -> None:
        if client is None:
            from redis import Redis

            client = Redis.from_url(get_settings().redis_url, decode_responses=True)
        self.client = client

    @contextmanager
    def hold(
        self, key: str, *, timeout_seconds: int = 60, blocking_timeout_seconds: int = 10
    ) -> Iterator[None]:
        lock = self.client.lock(
            key,
            timeout=timeout_seconds,
            blocking_timeout=blocking_timeout_seconds,
        )
        if not lock.acquire(blocking=True):
            raise TimeoutError(f"Could not acquire distributed lock {key!r}.")
        try:
            yield
        finally:
            if lock.owned():
                lock.release()


class RedisRateLimiter:
    """Atomic fixed-window limiter shared by API replicas."""

    _INCREMENT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return count
"""

    def __init__(self, client: Any | None = None) -> None:
        if client is None:
            from redis import Redis

            client = Redis.from_url(get_settings().redis_url, decode_responses=True)
        self.client = client

    def allow(self, identity: str, limit: int, window_seconds: int = 60) -> bool:
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("Rate-limit count and window must be positive.")
        key = f"cityops:rate:{identity}:{int(time.time()) // window_seconds}"
        count = int(self.client.eval(self._INCREMENT_SCRIPT, 1, key, window_seconds))
        return count <= limit
