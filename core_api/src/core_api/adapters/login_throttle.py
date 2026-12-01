"""LoginThrottle (B6 3-1; B1 UC02): 5 wrong passwords in 15 minutes lock signing in for 15
minutes. Counters live in Redis (B4 4.1).

Counted per e-mail, existing or not, so answers reveal no account (plan C1 2.1). Attempts still
being checked count too, so parallel requests cannot guess more than the limit. Each step is one
Redis script, so no counter is left without an expiry.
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
PENDING_SECONDS = 60  # an attempt that never reported back is forgotten after this

# KEYS: failures, pending. ARGV: MAX_FAILURES, PENDING_SECONDS.
# A refused attempt changes nothing, so asking again cannot extend a lock.
_START = """
local failures = tonumber(redis.call('GET', KEYS[1]) or '0')
local pending = tonumber(redis.call('GET', KEYS[2]) or '0')
if failures + pending >= tonumber(ARGV[1]) then
  return {0, failures, redis.call('TTL', KEYS[1])}
end
redis.call('INCR', KEYS[2])
redis.call('EXPIRE', KEYS[2], ARGV[2])
return {1, failures, 0}
"""

# KEYS: failures, pending. ARGV: MAX_FAILURES, WINDOW_SECONDS.
# The window starts at the first failure; the fifth one starts the 15 minute lock.
_FAIL = """
if redis.call('EXISTS', KEYS[2]) == 1 and redis.call('DECR', KEYS[2]) <= 0 then
  redis.call('DEL', KEYS[2])
end
local failures = redis.call('INCR', KEYS[1])
if failures == 1 or failures == tonumber(ARGV[1]) or redis.call('TTL', KEYS[1]) < 0 then
  redis.call('EXPIRE', KEYS[1], ARGV[2])
end
return failures
"""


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
        admitted, failures, ttl = await self._redis.eval(
            _START, 2, *_keys(email), MAX_FAILURES, PENDING_SECONDS
        )
        if admitted:
            return
        wait = ttl if failures >= MAX_FAILURES else PENDING_SECONDS
        until = self._clock() + timedelta(seconds=max(wait, 1))
        raise AppError(
            "LOGIN_TEMPORARILY_LOCKED",
            "Too many wrong passwords",
            headers={"Retry-After": str(max(wait, 1))},
            extensions={"locked_until": until.strftime("%Y-%m-%dT%H:%M:%SZ")},
        )

    async def record_failure(self, email: str, ip: str) -> None:
        await self._redis.eval(_FAIL, 2, *_keys(email), MAX_FAILURES, WINDOW_SECONDS)

    async def attempts_remaining(self, email: str) -> int:
        failures = await self._redis.get(_keys(email)[0])
        return max(MAX_FAILURES - int(failures or 0), 0)

    async def reset(self, email: str) -> None:
        await self._redis.delete(*_keys(email))


def _keys(email: str) -> tuple[str, str]:
    digest = hashlib.sha256(email.encode()).hexdigest()  # no addresses in Redis keys
    return f"core:login:failures:{digest}", f"core:login:pending:{digest}"
