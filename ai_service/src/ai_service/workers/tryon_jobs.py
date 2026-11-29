"""TryOnJobConsumer (B6 4-2): runs the jobs of `mirra:jobs:tryon` (B5 6-2)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any
from uuid import UUID

from redis.asyncio import Redis

from ai_service.core.streams import StreamConsumer
from ai_service.core.uow import UnitOfWork
from ai_service.services.tryon_runners import TryOnRunners

logger = logging.getLogger(__name__)


class TryOnJobConsumer(StreamConsumer):
    stream = "mirra:jobs:tryon"
    group = "ai-worker"

    def __init__(
        self,
        redis: Redis,
        consumer: str,
        runners: TryOnRunners,
        uow_factory: Callable[[], UnitOfWork],
        **kwargs: Any,
    ) -> None:
        super().__init__(redis, consumer, **kwargs)
        self._runners = runners
        self._uow_factory = uow_factory

    async def handle(self, type: str, data: dict[str, Any]) -> None:
        if type != "tryon.run":
            logger.debug("Ignoring %s on %s", type, self.stream)
            return
        await self._runners.run(self._uow_factory, UUID(data["job_id"]))
