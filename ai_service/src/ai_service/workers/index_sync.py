"""IndexSyncConsumer (B6 4-4): catalog events -> SearchIndexService.sync (B5 6-2)."""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from redis.asyncio import Redis

from ai_service.core.streams import StreamConsumer
from ai_service.domain.search import SourceType
from ai_service.services.search_index import SearchIndexService

logger = logging.getLogger(__name__)


class IndexSyncConsumer(StreamConsumer):
    stream = "mirra:events:catalog"
    group = "ai-index"

    def __init__(
        self, redis: Redis, consumer: str, service: SearchIndexService, **kwargs: Any
    ) -> None:
        super().__init__(redis, consumer, **kwargs)
        self._service = service

    async def handle(self, type: str, data: dict[str, Any]) -> None:
        if type == "product.changed":
            await self._service.sync(SourceType.PRODUCT, UUID(data["product_id"]))
        elif type == "faq.changed":
            await self._service.sync(SourceType.FAQ, UUID(data["faq_id"]))
        else:
            logger.debug("Ignoring %s event on %s", type, self.stream)
