"""StreamConsumer (B6 2, Template Method): Redis Streams consumer-group loop (B5 6-2).

Subclasses set `stream` and `group` and implement `handle(type, data)`. The base class owns
the loop:
- creates the group at id 0 (re-reading old events is harmless: handlers are idempotent);
- reads new messages with XREADGROUP; `handle` ok -> XACK; exception -> logged, left pending;
- reclaims messages idle longer than `claim_idle_ms` with XAUTOCLAIM and retries them;
- a message delivered more than `max_deliveries` times, or one that cannot be parsed, goes to the
  dead stream and is acked.
Message fields: `type` (str) and `data` (JSON object).
"""

from __future__ import annotations

import asyncio
import json
import logging
from abc import ABC, abstractmethod
from typing import Any

from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from ai_service.core.telemetry import consumer_span

logger = logging.getLogger(__name__)

CLAIM_INTERVAL_SECONDS = 30.0  # B5 6-2: look for stuck messages every 30 s

MAX_REMEMBERED_ERRORS = 1000
# A lost or slow Redis is waited out, not fatal: the first retry comes after RECONNECT_SECONDS,
# then the wait doubles up to RECONNECT_MAX_SECONDS (seen 2026-12-03: a blocking read timed out
# under load and both workers exited).
RECONNECT_SECONDS = 1.0
RECONNECT_MAX_SECONDS = 30.0

Fields = dict[str, str]


class StreamConsumer(ABC):
    stream: str
    group: str

    def __init__(
        self,
        redis: Redis,
        consumer: str,
        *,
        block_ms: int = 5000,
        count: int = 10,
        claim_idle_ms: int = 300_000,
        max_deliveries: int = 5,
        dead_stream: str = "mirra:dead",
    ) -> None:
        _check_socket_timeout(redis, block_ms)
        self._redis = redis
        self.consumer = consumer
        self._block_ms = block_ms
        self._count = count
        self._claim_idle_ms = claim_idle_ms
        self._max_deliveries = max_deliveries
        self._dead_stream = dead_stream
        # Never claim more often than a message can become idle.
        self._claim_interval = min(CLAIM_INTERVAL_SECONDS, claim_idle_ms / 1000)
        self._stopping = False
        # Last handler error per pending message, so the dead letter names the real cause.
        # In memory only: after a restart or a claim by another consumer it is unknown.
        self._last_errors: dict[str, str] = {}

    @abstractmethod
    async def handle(self, type: str, data: dict[str, Any]) -> None:
        """Process one event. Raise to have it retried."""

    async def run(self) -> None:
        """Consume until `stop()`. A Redis connection error or timeout is logged and retried with
        a growing wait; any other error propagates, so the supervisor restarts the worker."""
        self._stopping = False
        next_claim = 0.0
        delay = RECONNECT_SECONDS
        loop_time = asyncio.get_running_loop().time
        while not self._stopping:
            try:
                await self._ensure_group()
                while not self._stopping:
                    if loop_time() >= next_claim:
                        await self._claim_stale()
                        next_claim = loop_time() + self._claim_interval
                    await self._read_new()
                    delay = RECONNECT_SECONDS  # a read that came back resets the wait
            except (RedisConnectionError, RedisTimeoutError) as exc:
                logger.warning(
                    "Redis unavailable for %s (%s: %s); retrying in %.0f s",
                    self.stream,
                    type(exc).__name__,
                    exc,
                    delay,
                )
                await asyncio.sleep(delay)
                delay = min(delay * 2, RECONNECT_MAX_SECONDS)

    def stop(self) -> None:
        """Ask `run()` to return after the current read (at most `block_ms`)."""
        self._stopping = True

    async def on_dead_letter(self, message_id: str, error: Exception) -> None:
        entries = await self._redis.xrange(self.stream, message_id, message_id)
        fields: Fields = entries[0][1] if entries else {}
        await self._redis.xadd(
            self._dead_stream,
            {
                "stream": self.stream,
                "group": self.group,
                "message_id": message_id,
                "type": fields.get("type", ""),
                "data": fields.get("data", ""),
                "error": f"{type(error).__name__}: {error}",
            },
        )
        logger.error("Dead-lettered %s %s: %r", self.stream, message_id, error)

    # ------------------------------------------------------------------------- internals

    async def _ensure_group(self) -> None:
        try:
            await self._redis.xgroup_create(self.stream, self.group, id="0", mkstream=True)
        except ResponseError as exc:
            if "BUSYGROUP" not in str(exc):
                raise

    async def _read_new(self) -> None:
        response = await self._redis.xreadgroup(
            self.group,
            self.consumer,
            {self.stream: ">"},
            count=self._count,
            block=self._block_ms,
        )
        for _stream, messages in response or []:
            for message_id, fields in messages:
                await self._process(message_id, fields)

    async def _claim_stale(self) -> None:
        _next, messages, *_deleted = await self._redis.xautoclaim(
            self.stream,
            self.group,
            self.consumer,
            min_idle_time=self._claim_idle_ms,
            start_id="0-0",
            count=self._count,
        )
        if not messages:
            return
        for message_id, fields in messages:
            if await self._delivery_count(message_id) > self._max_deliveries:
                last = self._last_errors.get(message_id, "unknown (not seen by this consumer)")
                error = RuntimeError(
                    f"delivered more than {self._max_deliveries} times; last error: {last}"
                )
                await self._dead_letter(message_id, error)
            else:
                await self._process(message_id, fields)

    async def _delivery_count(self, message_id: str) -> int:
        # XAUTOCLAIM has already counted this delivery.
        entries = await self._redis.xpending_range(
            self.stream, self.group, min=message_id, max=message_id, count=1
        )
        return entries[0]["times_delivered"] if entries else 0

    async def _process(self, message_id: str, fields: Fields) -> None:
        try:
            type_, data = _parse(fields)
        except ValueError as exc:
            await self._dead_letter(message_id, exc)  # never retryable
            return
        try:
            with consumer_span(self.stream, type_, data):
                await self.handle(type_, data)
        except Exception as exc:
            # Not swallowed: the message stays pending and is retried after claim_idle_ms.
            logger.exception("Handling %s %s (%s) failed", self.stream, message_id, type_)
            self._remember_error(message_id, exc)
            return
        await self._ack(message_id)

    async def _dead_letter(self, message_id: str, error: Exception) -> None:
        await self.on_dead_letter(message_id, error)
        await self._ack(message_id)

    async def _ack(self, message_id: str) -> None:
        await self._redis.xack(self.stream, self.group, message_id)
        self._last_errors.pop(message_id, None)

    def _remember_error(self, message_id: str, error: Exception) -> None:
        self._last_errors.pop(message_id, None)  # re-insert: dicts keep insertion order
        self._last_errors[message_id] = f"{type(error).__name__}: {error}"
        if len(self._last_errors) > MAX_REMEMBERED_ERRORS:
            del self._last_errors[next(iter(self._last_errors))]  # drop the oldest


def _check_socket_timeout(redis: Redis, block_ms: int) -> None:
    """Fail at startup instead of crashing on the first idle read (see core.redis)."""
    timeout = redis.connection_pool.connection_kwargs.get("socket_timeout")
    if timeout is not None and timeout <= block_ms / 1000:
        raise ValueError(
            f"Redis socket_timeout {timeout} s must be longer than block_ms {block_ms} ms; "
            "build the client with core.redis.create_consumer_redis"
        )


def _parse(fields: Fields) -> tuple[str, dict[str, Any]]:
    type_ = fields.get("type")
    if not type_:
        raise ValueError("message has no 'type'")
    try:
        data = json.loads(fields.get("data", ""))
    except json.JSONDecodeError as exc:
        raise ValueError(f"'data' is not JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("'data' is not a JSON object")
    return type_, data
