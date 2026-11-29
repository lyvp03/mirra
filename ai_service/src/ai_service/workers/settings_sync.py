"""SettingsConsumer: drop cached settings on `settings.updated` (B5 6-2).

ai-service and ai-worker use their own consumer group, so each of them receives every event.
"""

from __future__ import annotations

import logging
from typing import Any

from redis.asyncio import Redis

from ai_service.adapters.core_settings import CoreSettingsProvider
from ai_service.core.streams import StreamConsumer

logger = logging.getLogger(__name__)


class SettingsConsumer(StreamConsumer):
    stream = "mirra:events:settings"
    group = "ai-worker"

    def __init__(
        self,
        redis: Redis,
        consumer: str,
        provider: CoreSettingsProvider,
        *,
        group: str = "ai-worker",
        **kwargs: Any,
    ) -> None:
        super().__init__(redis, consumer, **kwargs)
        self.group = group
        self._provider = provider

    async def handle(self, type: str, data: dict[str, Any]) -> None:
        if type != "settings.updated":
            logger.debug("Ignoring %s on %s", type, self.stream)
            return
        await self._provider.invalidate()
        logger.info("Settings changed (%s): cache dropped", data.get("key"))
