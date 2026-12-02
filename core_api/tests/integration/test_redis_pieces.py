"""CF-05, CF-06: publishing, notifications and idempotency on the real Redis."""

from __future__ import annotations

import asyncio
import json
import uuid

import pytest

from core_api.adapters.login_throttle import MAX_FAILURES, RedisLoginThrottle
from core_api.core.errors import AppError
from core_api.core.jobs import RedisIdempotencyStore, RedisPubSubNotifier, RedisStreamPublisher

pytestmark = pytest.mark.integration


async def test_cf05_an_event_is_a_typed_envelope(redis, stream_names) -> None:
    stream, _ = stream_names
    publisher = RedisStreamPublisher(redis)

    await publisher.publish(stream, "product.changed", {"product_id": "p1", "change": "UPDATED"})
    await publisher.enqueue(stream, "email.send", {"to": "a@example.com"})

    [(_, first), (_, second)] = await redis.xrange(stream)
    data = json.loads(first["data"])
    assert first["type"] == "product.changed"
    assert (data["product_id"], data["change"], data["version"]) == ("p1", "UPDATED", 1)
    assert uuid.UUID(data["event_id"]) and data["occurred_at"].endswith("Z")
    assert second["type"] == "email.send"
    await redis.delete(stream)


async def test_cf05_a_subscriber_gets_messages_and_ticks_while_idle(redis) -> None:
    channel = f"test:payment:{uuid.uuid4().hex}"
    notifier = RedisPubSubNotifier(redis, tick_seconds=0.2)
    updates = notifier.subscribe(channel)

    async with asyncio.timeout(5):
        assert await anext(updates) == {}  # subscribed
        await notifier.notify(channel, {"status": "PAID"})
        assert await anext(updates) == {"status": "PAID"}
        assert await anext(updates) == {}  # idle: time to re-read the state
    await updates.aclose()


async def test_cf06_the_first_response_is_kept_per_key_and_scope(redis) -> None:
    store = RedisIdempotencyStore(redis)
    key = uuid.uuid4().hex
    assert await store.get(key, "orders") is None

    await store.save(key, "orders", {"code": "1"}, 60)
    await store.save(key, "orders", {"code": "2"}, 60)

    assert await store.get(key, "orders") == {"code": "1"}
    assert await store.get(key, "other") is None
    assert 0 < await redis.ttl(f"core:idem:orders:{key}") <= 60


async def test_cf06_a_forgotten_key_takes_a_new_response(redis) -> None:
    store = RedisIdempotencyStore(redis)
    key = uuid.uuid4().hex
    await store.save(key, "orders", {"code": "1"}, 60)

    await store.forget(key, "orders")
    await store.save(key, "orders", {"code": "2"}, 60)

    assert await store.get(key, "orders") == {"code": "2"}


async def test_cf05_the_first_idle_tick_waits_its_full_time(redis) -> None:
    updates = RedisPubSubNotifier(redis, tick_seconds=0.4).subscribe(f"test:{uuid.uuid4().hex}")
    loop = asyncio.get_running_loop()
    async with asyncio.timeout(5):
        await anext(updates)  # subscribed
        started = loop.time()
        assert await anext(updates) == {}
    assert loop.time() - started >= 0.35
    await updates.aclose()


# --------------------------------------------------------------------------- ID-04 throttle


@pytest.fixture
async def throttle(redis):
    async def clear() -> None:
        async for key in redis.scan_iter("core:login:*"):
            await redis.delete(key)

    await clear()
    yield RedisLoginThrottle(redis)
    await clear()


async def only_key(redis, kind: str) -> str:
    [key] = [key async for key in redis.scan_iter(f"core:login:{kind}:*")]
    return key


async def test_id04_a_refused_attempt_does_not_keep_the_address_locked(redis, throttle) -> None:
    for _ in range(MAX_FAILURES):  # attempts that never report back
        await throttle.check("lan@x.vn", "ip")
    pending = await only_key(redis, "pending")
    await redis.pexpire(pending, 5000)

    with pytest.raises(AppError):
        await throttle.check("lan@x.vn", "ip")

    assert 0 < await redis.pttl(pending) <= 5000


async def test_id04_a_late_failure_leaves_no_negative_count(redis, throttle) -> None:
    await throttle.check("lan@x.vn", "ip")
    await redis.delete(await only_key(redis, "pending"))  # forgotten while still hashing

    await throttle.record_failure("lan@x.vn", "ip")

    assert [key async for key in redis.scan_iter("core:login:pending:*")] == []
    assert await redis.ttl(await only_key(redis, "failures")) > 0


async def test_id04_a_count_without_an_expiry_gets_one(redis, throttle) -> None:
    await throttle.record_failure("lan@x.vn", "ip")
    failures = await only_key(redis, "failures")
    await redis.persist(failures)

    await throttle.record_failure("lan@x.vn", "ip")

    assert 0 < await redis.ttl(failures) <= 900
