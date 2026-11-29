"""KN-04: IndexSyncConsumer maps catalog events to SearchIndexService.sync."""

from __future__ import annotations

from typing import cast
from uuid import UUID

import pytest

from ai_service.core.redis import create_consumer_redis
from ai_service.domain.search import SourceType
from ai_service.services.search_index import SearchIndexService
from ai_service.workers.index_sync import IndexSyncConsumer
from tests.conftest import build_settings

PRODUCT_ID = "0b9a3c1e-1f2a-4c5d-8e7f-000000000001"
FAQ_ID = "1f0a7d2e-0000-4000-8000-00000000f001"


class RecordingService:
    def __init__(self) -> None:
        self.synced: list[tuple[SourceType, UUID]] = []

    async def sync(self, source_type: SourceType, id: UUID) -> None:
        self.synced.append((source_type, id))


@pytest.fixture
def service() -> RecordingService:
    return RecordingService()


@pytest.fixture
def consumer(service: RecordingService) -> IndexSyncConsumer:
    # handle() never touches Redis; the client does not connect until the first command.
    redis = create_consumer_redis(build_settings(), block_ms=5000)
    return IndexSyncConsumer(redis, "test-1", cast(SearchIndexService, service))


def test_stream_and_group_names(consumer: IndexSyncConsumer) -> None:
    assert consumer.stream == "mirra:events:catalog"
    assert consumer.group == "ai-index"


async def test_kn04_product_changed_syncs_the_product(consumer, service) -> None:
    await consumer.handle("product.changed", {"product_id": PRODUCT_ID, "change": "UPDATED"})
    assert service.synced == [(SourceType.PRODUCT, UUID(PRODUCT_ID))]


async def test_kn04_faq_changed_syncs_the_faq(consumer, service) -> None:
    await consumer.handle("faq.changed", {"faq_id": FAQ_ID})
    assert service.synced == [(SourceType.FAQ, UUID(FAQ_ID))]


async def test_kn04_other_event_types_are_ignored(consumer, service) -> None:
    await consumer.handle("order.created", {"order_id": PRODUCT_ID})
    assert service.synced == []


async def test_kn04_bad_uuid_raises(consumer, service) -> None:
    with pytest.raises(ValueError):
        await consumer.handle("product.changed", {"product_id": "not-a-uuid"})
    assert service.synced == []
