"""SettingsProvider backed by core's /internal/v1/settings, cached in Redis (B5 4-2).

The cache is dropped on `settings.updated` and expires on its own in case an event is lost: a
minute at most (plan c9 rule 1, ADR 0030 D22), so an admin's change shows within a minute even
when the worker that drops the cache is down.
If core cannot be reached, callers get their default and nothing is cached.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from redis.asyncio import Redis

from ai_service.adapters.core_api import CoreApiClient
from ai_service.core.errors import AppError
from ai_service.core.settings_provider import SettingsProvider

logger = logging.getLogger(__name__)

CACHE_KEY = "ai:settings"
CACHE_TTL_SECONDS = 60


class CoreSettingsProvider(SettingsProvider):
    def __init__(self, core: CoreApiClient, redis: Redis, ttl: int = CACHE_TTL_SECONDS) -> None:
        self._core = core
        self._redis = redis
        self._ttl = ttl

    async def get(self, key: str, default: Any = None) -> Any:
        return (await self._all()).get(key, default)

    async def invalidate(self) -> None:
        await self._redis.delete(CACHE_KEY)

    async def _all(self) -> dict[str, Any]:
        cached = await self._redis.get(CACHE_KEY)
        if cached is not None:
            return json.loads(cached)
        try:
            body = await self._core.internal("/internal/v1/settings", {})
        except AppError as exc:
            logger.warning("Settings unavailable, using defaults: %s", exc)
            return {}
        values = body["settings"]
        await self._redis.set(CACHE_KEY, json.dumps(values), ex=self._ttl)
        return values
