"""Redis clients, created in the lifespan / worker (streams, pub/sub, cache, rate limits; B3 5-2).

Two timeouts on purpose:
- `create_redis`: request path, short socket timeout so API calls fail fast;
- `create_consumer_redis`: stream consumers. XREADGROUP BLOCK waits up to block_ms on an idle
  stream, so the socket timeout must be longer, or every idle read raises TimeoutError.
"""

from __future__ import annotations

from redis.asyncio import Redis

from ai_service.core.config import Settings

REQUEST_SOCKET_TIMEOUT_SECONDS = 5.0
SOCKET_TIMEOUT_MARGIN_SECONDS = 5.0  # room for the network round trip after a full BLOCK


def create_redis(settings: Settings) -> Redis:
    # from_url does not connect; the first command does.
    return Redis.from_url(
        settings.redis_url, decode_responses=True, socket_timeout=REQUEST_SOCKET_TIMEOUT_SECONDS
    )


def create_consumer_redis(settings: Settings, *, block_ms: int) -> Redis:
    """Client for a StreamConsumer that blocks up to `block_ms` per read."""
    return Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_timeout=block_ms / 1000 + SOCKET_TIMEOUT_MARGIN_SECONDS,
    )
