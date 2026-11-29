"""KN-10..KN-13, KN-15..KN-17, KN-28: SearchIndexService with FakeCoreApiClient and
FakeEmbeddingProvider on the real Postgres."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_service.adapters.embedding import EmbeddingTask
from ai_service.core.uow import UnitOfWork
from ai_service.domain.search import SearchFilters, SourceType, build_content
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.models.search_document import EMBEDDING_DIMENSIONS, SearchDocument
from ai_service.repositories.search_document import SearchDocumentRepository
from ai_service.services.search_index import SearchIndexService

pytestmark = pytest.mark.integration

BASE = "/internal/v1/index-documents"
DRESS_ID = UUID("0b9a3c1e-1f2a-4c5d-8e7f-000000000001")
PANTS_ID = UUID("0b9a3c1e-1f2a-4c5d-8e7f-000000000003")
BLAZER_ID = UUID("0b9a3c1e-1f2a-4c5d-8e7f-000000000005")  # visible = false in the fixture
RETURNS_FAQ_ID = UUID("1f0a7d2e-0000-4000-8000-00000000f001")


class BrokenEmbedder(FakeEmbeddingProvider):
    async def embed(self, texts: list[str], *, task: EmbeddingTask) -> list[list[float]]:
        raise RuntimeError("embedding provider down")


@pytest.fixture
def core() -> FakeCoreApiClient:
    return FakeCoreApiClient()


@pytest.fixture
def embedder() -> FakeEmbeddingProvider:
    return FakeEmbeddingProvider(dimensions=EMBEDDING_DIMENSIONS)


@pytest.fixture
def service(
    core: FakeCoreApiClient,
    embedder: FakeEmbeddingProvider,
    uow_factory: Callable[[], UnitOfWork],
) -> SearchIndexService:
    return SearchIndexService(core, embedder, uow_factory, EMBEDDING_DIMENSIONS)


async def rows(sessionmaker: async_sessionmaker[AsyncSession]) -> list[SearchDocument]:
    async with sessionmaker() as session:
        result = await session.execute(
            select(SearchDocument).order_by(SearchDocument.source_type, SearchDocument.source_id)
        )
        return list(result.scalars().all())


async def insert_stale(
    sessionmaker: async_sessionmaker[AsyncSession], source_type: SourceType
) -> UUID:
    stale_id = uuid.uuid4()
    async with sessionmaker() as session:
        await SearchDocumentRepository(session).upsert(
            SearchDocument(
                source_type=source_type,
                source_id=stale_id,
                content="stale",
                embedding=[1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1),
                visible=True,
            )
        )
        await session.commit()
    return stale_id


async def test_kn10_sync_new_product(service, core, embedder, sessionmaker) -> None:
    await service.sync(SourceType.PRODUCT, DRESS_ID)

    [row] = await rows(sessionmaker)
    expected = build_content(
        SourceType.PRODUCT, await core.internal(f"{BASE}/PRODUCT/{DRESS_ID}", {})
    )
    assert (row.source_type, row.source_id, row.visible) == ("PRODUCT", DRESS_ID, True)
    assert row.content == expected
    assert "Đầm midi hoa nhí" in row.content
    assert row.embedding == pytest.approx(
        (await embedder.embed([expected], task=EmbeddingTask.DOCUMENT))[0], abs=1e-6
    )


async def test_kn11_sync_deleted_document_removes_the_row(service, sessionmaker) -> None:
    stale_id = await insert_stale(sessionmaker, SourceType.PRODUCT)
    await service.sync(SourceType.PRODUCT, stale_id)  # core answers 404
    assert await rows(sessionmaker) == []
    await service.sync(SourceType.FAQ, uuid.uuid4())  # nothing to remove: no-op
    assert await rows(sessionmaker) == []


async def test_kn12_sync_is_idempotent(service, sessionmaker) -> None:
    await service.sync(SourceType.FAQ, RETURNS_FAQ_ID)
    [first] = await rows(sessionmaker)
    await service.sync(SourceType.FAQ, RETURNS_FAQ_ID)
    [second] = await rows(sessionmaker)
    assert (second.source_id, second.content, second.visible) == (
        first.source_id,
        first.content,
        first.visible,
    )
    assert second.content.startswith("[POLICY] ")
    assert second.embedding == pytest.approx(first.embedding)


async def test_kn13_hidden_product_is_kept_but_never_found(service, sessionmaker) -> None:
    await service.sync(SourceType.PRODUCT, BLAZER_ID)
    await service.sync(SourceType.PRODUCT, PANTS_ID)

    [blazer] = [r for r in await rows(sessionmaker) if r.source_id == BLAZER_ID]
    assert blazer.visible is False
    hits = await service.search("áo khoác blazer dáng dài", SearchFilters(), k=10)
    assert BLAZER_ID not in {h.source_id for h in hits}
    assert [h.source_id for h in hits] == [PANTS_ID]


async def test_kn15_search_ranks_the_lexically_closest_product_first(service) -> None:
    await service.reindex_all()

    hits = await service.search("quần ống rộng cạp cao", SearchFilters(), k=3)
    assert hits[0].source_id == PANTS_ID
    assert len(hits) == 3
    assert all(h.source_type is SourceType.PRODUCT for h in hits)
    assert hits[0].score > hits[1].score

    faq_hits = await service.search("đổi trả hàng", SearchFilters(source_type=SourceType.FAQ), k=3)
    assert faq_hits[0].source_id == RETURNS_FAQ_ID
    assert all(h.source_type is SourceType.FAQ for h in faq_hits)


async def test_kn16_reindex_all_indexes_everything_and_drops_stale_rows(
    service, sessionmaker
) -> None:
    stale_product = await insert_stale(sessionmaker, SourceType.PRODUCT)
    stale_faq = await insert_stale(sessionmaker, SourceType.FAQ)

    count = await service.reindex_all()

    indexed = await rows(sessionmaker)
    assert count == 12  # 6 products + 6 FAQs, hidden ones included
    assert len(indexed) == 12
    assert {stale_product, stale_faq}.isdisjoint({r.source_id for r in indexed})
    assert sum(not r.visible for r in indexed) == 2  # hidden blazer + inactive FAQ


async def test_kn17_failure_writes_nothing(core, uow_factory, sessionmaker) -> None:
    await SearchIndexService(
        core, FakeEmbeddingProvider(EMBEDDING_DIMENSIONS), uow_factory, EMBEDDING_DIMENSIONS
    ).sync(SourceType.PRODUCT, DRESS_ID)
    [before] = await rows(sessionmaker)

    broken = SearchIndexService(
        core, BrokenEmbedder(EMBEDDING_DIMENSIONS), uow_factory, EMBEDDING_DIMENSIONS
    )
    with pytest.raises(RuntimeError, match="embedding provider down"):
        await broken.sync(SourceType.PRODUCT, DRESS_ID)
    with pytest.raises(RuntimeError):
        await broken.sync(SourceType.PRODUCT, PANTS_ID)

    [after] = await rows(sessionmaker)
    assert (after.source_id, after.content, after.updated_at) == (
        before.source_id,
        before.content,
        before.updated_at,
    )


async def test_kn28_documents_and_queries_are_embedded_with_their_task(
    service, embedder, sessionmaker
) -> None:
    await service.sync(SourceType.PRODUCT, DRESS_ID)
    await service.sync(SourceType.FAQ, RETURNS_FAQ_ID)
    await service.search("  đầm hoa  ", SearchFilters(), k=5)

    assert [task for _, task in embedder.calls] == [
        EmbeddingTask.DOCUMENT,
        EmbeddingTask.DOCUMENT,
        EmbeddingTask.QUERY,
    ]
    assert embedder.calls[-1][0] == ["đầm hoa"]  # the stripped query, alone
