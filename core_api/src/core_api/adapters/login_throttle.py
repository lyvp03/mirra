"""LoginThrottle (B6 3-1; B1 UC02): 5 wrong passwords in 15 minutes lock signing in for 15
minutes. Counters live in Redis (B4 4.1).

Counted per e-mail, existing or not, so answers reveal no account (plan C1 2.1). Attempts still
being checked count too, so parallel requests cannot guess more than the limit.
"""

from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis

from core_api.core.errors import AppError

MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60
PENDING_SECONDS = 30  # an attempt that never reported back is forgotten after this


class LoginThrottle(ABC):
    @abstractmethod
    async def check(self, email: str, ip: str) -> None:
        """Start an attempt. AppError LOGIN_TEMPORARILY_LOCKED when none is left."""

    @abstractmethod
    async def record_failure(self, email: str, ip: str) -> None: ...

    @abstractmethod
    async def attempts_remaining(self, email: str) -> int: ...

    @abstractmethod
    async def reset(self, email: str) -> None: ...


class RedisLoginThrottle(LoginThrottle):
    def __init__(
        self, redis: Redis, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._redis = redis
        self._clock = clock

    async def check(self, email: str, ip: str) -> None:
        failures_key, pending_key = _keys(email)
        async with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.incr(pending_key)
            pipeline.expire(pending_key, PENDING_SECONDS)
            pipeline.get(failures_key)
            pipeline.ttl(failures_key)
            pending, _, failures, ttl = await pipeline.execute()
        if int(failures or 0) + pending <= MAX_FAILURES:
            return
        await self._redis.decr(pending_key)
        wait = ttl if int(failures or 0) >= MAX_FAILURES else PENDING_SECONDS
        until = self._clock() + timedelta(seconds=max(wait, 1))
        raise AppError(
            "LOGIN_TEMPORARILY_LOCKED",
            "Too many wrong passwords",
            headers={"Retry-After": str(max(wait, 1))},
            extensions={"locked_until": until.strftime("%Y-%m-%dT%H:%M:%SZ")},
        )

    async def record_failure(self, email: str, ip: str) -> None:
        failures_key, pending_key = _keys(email)
        async with self._redis.pipeline(transaction=True) as pipeline:
            pipeline.decr(pending_key)
            pipeline.incr(failures_key)
            _, failures = await pipeline.execute()
        # The window starts at the first failure; the fifth one starts the 15 minute lock.
        if failures == 1 or failures == MAX_FAILURES:
            await self._redis.expire(failures_key, WINDOW_SECONDS)

    async def attempts_remaining(self, email: str) -> int:
        failures = await self._redis.get(_keys(email)[0])
        return max(MAX_FAILURES - int(failures or 0), 0)

    async def reset(self, email: str) -> None:
        await self._redis.delete(*_keys(email))


def _keys(email: str) -> tuple[str, str]:
    digest = hashlib.sha256(email.encode()).hexdigest()  # no addresses in Redis keys
    return f"core:login:failures:{digest}", f"core:login:pending:{digest}"
