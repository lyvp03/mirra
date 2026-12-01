"""RedisPubSubNotifier: idle ticks keep to their time."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from ai_service.core.jobs import RedisPubSubNotifier

pytestmark = pytest.mark.integration


async def test_a_message_arrives_before_any_idle_tick(redis) -> None:
    channel = f"test:job:{uuid.uuid4().hex}"
    notifier = RedisPubSubNotifier(redis, tick_seconds=0.4)
    updates = notifier.subscribe(channel)
    loop = asyncio.get_running_loop()
    async with asyncio.timeout(5):
        assert await anext(updates) == {}  # subscribed
        await notifier.notify(channel, {"status": "COMPLETED"})
        assert await anext(updates) == {"status": "COMPLETED"}
        started = loop.time()
        assert await anext(updates) == {}  # idle
    assert loop.time() - started >= 0.35
    await updates.aclose()
