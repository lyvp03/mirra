"""EventPublisher, JobQueue, Notifier and IdempotencyStore (B6 2), on Redis.

B6 draws plain methods; core is async end to end (as ADR 0002 records for ai_service).

- Events and jobs are Redis stream messages `{type, data}` (B5 6-2); `data` carries `event_id`,
  `occurred_at`, `version` and `traceparent`. Publish after the commit (`UnitOfWork.after_commit`).
- Notifications are pub/sub (B5 6-3). Pub/sub keeps nothing, so `subscribe` also ticks: the
  listener re-reads its state from the database and a lost message cannot leave it waiting.
- An idempotency key keeps the first response saved for it (B5 1-5).
"""

from __future__ import annotations

import asyncio
import json
import uuid
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from redis.asyncio import Redis

from core_api.core.telemetry import inject_trace_context

STREAM_MAX_LENGTH = 10_000  # B5 6-2
TICK_SECONDS = 5.0
POLL_SECONDS = 1.0  # below the client's socket timeout


class EventPublisher(ABC):
    @abstractmethod
    async def publish(self, stream: str, type: str, data: dict[str, Any]) -> None: ...


class JobQueue(ABC):
    @abstractmethod
    async def enqueue(self, stream: str, type: str, data: dict[str, Any]) -> None: ...


class Notifier(ABC):
    @abstractmethod
    async def notify(self, channel: str, data: dict[str, Any]) -> None: ...

    @abstractmethod
    def subscribe(self, channel: str) -> AsyncIterator[dict[str, Any]]:
        """Yields `{}` once subscribed, then every message, and `{}` again while idle."""


class IdempotencyStore(ABC):
    @abstractmethod
    async def get(self, key: str, scope: str) -> dict[str, Any] | None: ...

    @abstractmethod
    async def save(self, key: str, scope: str, response: dict[str, Any], ttl: int) -> None: ...

    @abstractmethod
    async def replace(self, key: str, scope: str, response: dict[str, Any], ttl: int) -> None:
        """Overwrite what is saved: the answer that takes the place of a placeholder (ADR 0025
        D6)."""

    @abstractmethod
    async def forget(self, key: str, scope: str) -> None:
        """Drop a saved response whose work was not committed after all."""


class RedisStreamPublisher(EventPublisher, JobQueue):
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def publish(self, stream: str, type: str, data: dict[str, Any]) -> None:
        envelope = {
            "event_id": str(uuid.uuid4()),
            "occurred_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "version": 1,
            **data,
        }
        inject_trace_context(envelope)  # the consumer continues this trace (B5 6-4)
        await self._redis.xadd(
            stream,
            {"type": type, "data": json.dumps(envelope)},
            maxlen=STREAM_MAX_LENGTH,
            approximate=True,
        )

    async def enqueue(self, stream: str, type: str, data: dict[str, Any]) -> None:
        await self.publish(stream, type, data)


class RedisPubSubNotifier(Notifier):
    def __init__(self, redis: Redis, tick_seconds: float = TICK_SECONDS) -> None:
        self._redis = redis
        self._tick = tick_seconds

    async def notify(self, channel: str, data: dict[str, Any]) -> None:
        await self._redis.publish(channel, json.dumps(data))

    async def subscribe(self, channel: str) -> AsyncIterator[dict[str, Any]]:
        pubsub = self._redis.pubsub()
        try:
            await pubsub.subscribe(channel)
            yield {}
            loop = asyncio.get_running_loop()
            quiet_since = loop.time()
            while True:
                # Idleness is measured on the clock: get_message also answers None at once, for
                # the subscribe confirmation.
                remaining = quiet_since + self._tick - loop.time()
                if remaining <= 0:
                    yield {}
                    quiet_since = loop.time()
                    continue
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=min(POLL_SECONDS, remaining)
                )
                if message is not None:
                    yield json.loads(message["data"])
                    quiet_since = loop.time()
        finally:
            await pubsub.aclose()


class RedisIdempotencyStore(IdempotencyStore):
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def get(self, key: str, scope: str) -> dict[str, Any] | None:
        stored = await self._redis.get(_idempotency_key(key, scope))
        return None if stored is None else json.loads(stored)

    async def save(self, key: str, scope: str, response: dict[str, Any], ttl: int) -> None:
        # NX: a second save of the same key never replaces the first response.
        await self._redis.set(_idempotency_key(key, scope), json.dumps(response), ex=ttl, nx=True)

    async def replace(self, key: str, scope: str, response: dict[str, Any], ttl: int) -> None:
        await self._redis.set(_idempotency_key(key, scope), json.dumps(response), ex=ttl)

    async def forget(self, key: str, scope: str) -> None:
        await self._redis.delete(_idempotency_key(key, scope))


def _idempotency_key(key: str, scope: str) -> str:
    return f"core:idem:{scope}:{key}"
