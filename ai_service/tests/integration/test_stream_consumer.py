"""KN-18..KN-20, KN-31: StreamConsumer on the real Redis (consumer group, retry, dead letter)."""

from __future__ import annotations

import asyncio
import inspect
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import pytest
from redis.asyncio import Redis
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from ai_service.core.redis import create_consumer_redis
from ai_service.core.streams import StreamConsumer
from tests.conftest import TEST_REDIS_URL, build_settings

pytestmark = pytest.mark.integration

GROUP = "test-group"


class ScriptedConsumer(StreamConsumer):
    group = GROUP

    def __init__(self, redis: Redis, stream: str, fail_types: set[str], **kwargs: Any) -> None:
        super().__init__(redis, "worker-1", **kwargs)
        self.stream = stream
        self.fail_types = fail_types
        self.handled: list[tuple[str, dict[str, Any]]] = []

    async def handle(self, type: str, data: dict[str, Any]) -> None:
        self.handled.append((type, data))
        if type in self.fail_types:
            raise RuntimeError(f"cannot handle {type}")


async def wait_until(condition: Callable[[], object], within: float = 10.0) -> None:
    """Poll a sync or async condition until it is true; fail after `within` seconds."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + within
    while True:
        result = condition()
        if inspect.isawaitable(result):
            result = await result
        if result:
            return
        if loop.time() > deadline:
            raise AssertionError("condition not met in time")
        await asyncio.sleep(0.05)


@pytest.fixture
async def running(
    redis: Redis, stream_names: tuple[str, str]
) -> AsyncIterator[Callable[..., Awaitable[ScriptedConsumer]]]:
    stream, dead = stream_names
    tasks: list[tuple[ScriptedConsumer, asyncio.Task[None]]] = []

    async def start(fail_types: set[str] = frozenset(), **kwargs: Any) -> ScriptedConsumer:
        consumer = ScriptedConsumer(
            redis, stream, set(fail_types), block_ms=50, dead_stream=dead, **kwargs
        )
        tasks.append((consumer, asyncio.create_task(consumer.run())))
        await wait_until(lambda: group_exists(redis, stream))
        return consumer

    try:
        yield start
    finally:
        for consumer, task in tasks:
            consumer.stop()
            await asyncio.wait_for(task, timeout=5)  # run() must return after stop()
        await redis.delete(stream, dead)


async def group_exists(redis: Redis, stream: str) -> bool:
    try:
        return any(g["name"] == GROUP for g in await redis.xinfo_groups(stream))
    except ResponseError:  # stream not created yet
        return False


async def pending(redis: Redis, stream: str) -> int:
    return (await redis.xpending(stream, GROUP))["pending"]


async def no_pending(redis: Redis, stream: str) -> bool:
    return await pending(redis, stream) == 0


async def has_entries(redis: Redis, stream: str) -> bool:
    return await redis.xlen(stream) > 0


async def publish(redis: Redis, stream: str, type: str, data: dict[str, Any]) -> str:
    return await redis.xadd(stream, {"type": type, "data": json.dumps(data)})


async def test_kn18_handled_message_is_acked(redis, stream_names, running) -> None:
    stream, _ = stream_names
    consumer = await running()
    await publish(redis, stream, "product.changed", {"product_id": "p1"})

    await wait_until(lambda: bool(consumer.handled))
    await wait_until(lambda: no_pending(redis, stream))
    assert consumer.handled == [("product.changed", {"product_id": "p1"})]


async def test_kn18_failing_message_stays_pending(redis, stream_names, running) -> None:
    stream, dead = stream_names
    # Long idle time: the failed message is never reclaimed during this test.
    consumer = await running({"faq.changed"}, claim_idle_ms=60_000)
    await publish(redis, stream, "faq.changed", {"faq_id": "f1"})
    await publish(redis, stream, "product.changed", {"product_id": "p1"})

    await wait_until(lambda: len(consumer.handled) == 2)
    await asyncio.sleep(0.2)
    assert await pending(redis, stream) == 1
    [entry] = await redis.xpending_range(stream, GROUP, "-", "+", 10)
    assert entry["times_delivered"] == 1
    assert await redis.xlen(dead) == 0


async def test_kn19_message_failing_too_often_goes_to_the_dead_stream(
    redis, stream_names, running
) -> None:
    stream, dead = stream_names
    consumer = await running({"product.changed"}, claim_idle_ms=50, max_deliveries=5)
    message_id = await publish(redis, stream, "product.changed", {"product_id": "p1"})

    await wait_until(lambda: has_entries(redis, dead), within=15)
    await wait_until(lambda: no_pending(redis, stream))

    assert len(consumer.handled) == 5  # 5 attempts, the 6th delivery is dead-lettered
    [(_, fields)] = await redis.xrange(dead)
    assert fields["stream"] == stream
    assert fields["group"] == GROUP
    assert fields["message_id"] == message_id
    assert fields["type"] == "product.changed"
    assert json.loads(fields["data"]) == {"product_id": "p1"}
    assert "cannot handle product.changed" in fields["error"]


@pytest.mark.parametrize(
    "fields",
    [
        {"type": "product.changed", "data": "{not json"},
        {"type": "product.changed", "data": "[1, 2]"},  # JSON but not an object
        {"data": "{}"},  # no type
    ],
)
async def test_kn20_unparseable_message_is_dead_lettered_at_once(
    redis, stream_names, running, fields
) -> None:
    stream, dead = stream_names
    consumer = await running(claim_idle_ms=60_000)
    message_id = await redis.xadd(stream, fields)

    await wait_until(lambda: has_entries(redis, dead))
    await wait_until(lambda: no_pending(redis, stream))
    assert consumer.handled == []
    [(_, dead_fields)] = await redis.xrange(dead)
    assert dead_fields["message_id"] == message_id
    assert dead_fields["data"] == fields["data"]
    assert dead_fields["error"]


async def test_kn31_short_socket_timeout_breaks_a_blocking_read(redis, stream_names) -> None:
    """Why the guard exists: BLOCK longer than socket_timeout fails on an idle stream."""
    stream, _ = stream_names
    await redis.xgroup_create(stream, GROUP, id="0", mkstream=True)
    short = Redis.from_url(TEST_REDIS_URL, decode_responses=True, socket_timeout=0.3)
    try:
        with pytest.raises(RedisTimeoutError):
            await short.xreadgroup(GROUP, "w", {stream: ">"}, count=1, block=1000)
    finally:
        await short.aclose()
        await redis.delete(stream)


async def test_kn31_consumer_client_survives_idle_blocks(redis, stream_names) -> None:
    stream, dead = stream_names
    block_ms = 1200
    client = create_consumer_redis(build_settings(redis_url=TEST_REDIS_URL), block_ms=block_ms)
    consumer = ScriptedConsumer(
        client, stream, set(), block_ms=block_ms, dead_stream=dead, claim_idle_ms=60_000
    )
    task = asyncio.create_task(consumer.run())
    try:
        await wait_until(lambda: group_exists(redis, stream))
        await asyncio.sleep(2 * block_ms / 1000 + 0.3)  # two full idle BLOCKs
        assert not task.done(), task.exception() if task.done() else None
        await publish(redis, stream, "product.changed", {"product_id": "p1"})
        await wait_until(lambda: len(consumer.handled) == 1)
    finally:
        consumer.stop()
        await asyncio.wait_for(task, timeout=block_ms / 1000 + 2)  # returns cleanly
        await client.aclose()
        await redis.delete(stream, dead)


async def test_kn32_a_redis_timeout_is_waited_out_not_fatal(
    redis, stream_names, running, monkeypatch
) -> None:
    """A blocking read that times out (a slow or restarting Redis) must not end the worker: the
    loop logs, waits and reads again, and the next message is still handled."""
    from ai_service.core import streams

    monkeypatch.setattr(streams, "RECONNECT_SECONDS", 0.05)
    stream, _dead = stream_names
    consumer = await running()
    original = consumer._read_new
    failures = {"left": 2}

    async def flaky_read() -> None:
        if failures["left"]:
            failures["left"] -= 1
            raise RedisTimeoutError("Timeout reading from 127.0.0.1:6379")
        await original()

    monkeypatch.setattr(consumer, "_read_new", flaky_read)
    await asyncio.sleep(0.3)  # both failures happen while the stream is idle
    await redis.xadd(stream, {"type": "ping", "data": json.dumps({"n": 1})})

    await wait_until(lambda: consumer.handled == [("ping", {"n": 1})])
    assert failures["left"] == 0
