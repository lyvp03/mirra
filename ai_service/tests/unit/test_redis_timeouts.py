"""KN-29, KN-30: a consumer's Redis socket timeout must outlive its XREADGROUP block time.

Otherwise an idle stream (BLOCK waits the full block_ms) trips the socket timeout and the worker
crashes with TimeoutError instead of simply reading nothing.
"""

from __future__ import annotations

from typing import Any

import pytest
from redis.asyncio import Redis

from ai_service.core.redis import (
    SOCKET_TIMEOUT_MARGIN_SECONDS,
    create_consumer_redis,
    create_redis,
)
from ai_service.core.streams import StreamConsumer
from tests.conftest import build_settings


class IdleConsumer(StreamConsumer):
    stream = "test:unit"
    group = "test-group"

    async def handle(self, type: str, data: dict[str, Any]) -> None:
        raise AssertionError("never called")


def socket_timeout(client: Redis) -> float | None:
    return client.connection_pool.connection_kwargs.get("socket_timeout")


@pytest.mark.parametrize("block_ms", [50, 5000, 30_000])
def test_kn29_consumer_client_timeout_exceeds_block_time(block_ms: int) -> None:
    client = create_consumer_redis(build_settings(), block_ms=block_ms)
    assert socket_timeout(client) == block_ms / 1000 + SOCKET_TIMEOUT_MARGIN_SECONDS
    assert client.connection_pool.connection_kwargs["decode_responses"] is True


def test_kn29_request_path_client_keeps_its_short_timeout() -> None:
    # API requests must still fail fast (health check, rate limits).
    assert socket_timeout(create_redis(build_settings())) == 5


def test_kn29_consumer_client_from_factory_is_accepted_by_default_consumer() -> None:
    client = create_consumer_redis(build_settings(), block_ms=5000)
    IdleConsumer(client, "worker-1")  # default block_ms=5000: must not raise


@pytest.mark.parametrize("timeout", [1.0, 5.0])
def test_kn30_consumer_rejects_a_socket_timeout_not_above_block_time(timeout: float) -> None:
    client = Redis(socket_timeout=timeout)
    with pytest.raises(ValueError, match=r"socket_timeout .*5000 ms"):
        IdleConsumer(client, "worker-1", block_ms=5000)


@pytest.mark.parametrize("timeout", [None, 5.5])
def test_kn30_consumer_accepts_no_timeout_or_a_larger_one(timeout: float | None) -> None:
    IdleConsumer(Redis(socket_timeout=timeout), "worker-1", block_ms=5000)
