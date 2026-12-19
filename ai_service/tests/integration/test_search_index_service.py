"""KN-10..KN-13, KN-15..KN-17, KN-28: SearchIndexService with FakeCoreApiClient and
FakeEmbeddingProvider on the real Postgres."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_service.adapters.embedding import EmbeddingError, EmbeddingTask
from ai_service.core.uow import UnitOfWork
from ai_service.domain.search import SearchFilters, SourceType, build_content
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.models.search_document import EMBEDDING_DIMENSIONS, SearchDocument
from ai_service.repositories.search_document import SearchDocumentRepository
from ai_service.services.search_index import REINDEX_RETRY_DELAYS, SearchIndexService
from tests.catalog_data import FAQ_COUNT, PRODUCT_COUNT, faq_id, product_id

pytestmark = pytest.mark.integration

BASE = "/internal/v1/index-documents"
DRESS_ID = UUID(product_id("lily-mini-dress"))
PANTS_ID = UUID(product_id("aurelia-pants"))
BLAZER_ID = UUID(product_id("ingrid-blazer"))  # hidden in the fixture
RETURNS_FAQ_ID = UUID(faq_id(active=True, kind="POLICY"))  # the returns policy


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
    assert "Lily Mini Dress" in row.content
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


async def test_kn15_search_ranks_the_lexically_closest_product_first(service, core) -> None:
    await service.reindex_all()

    pants = core.store.products[str(PANTS_ID)]
    query = f"{pants['name']} {pants['name_vi']}"
    hits = await service.search(query, SearchFilters(), k=3)
    assert hits[0].source_id == PANTS_ID
    assert len(hits) == 3
    assert all(h.source_type is SourceType.PRODUCT for h in hits)
    assert hits[0].score > hits[1].score

    # ADR 0036: ranked among the given products only, and all of those come back.
    others = frozenset({DRESS_ID, hits[1].source_id})
    ranked = await service.search(query, SearchFilters(source_ids=others), k=8)
    assert {h.source_id for h in ranked} == others
    assert await service.search(query, SearchFilters(source_ids=frozenset()), k=8) == []

    policy = core.store.faqs[str(RETURNS_FAQ_ID)]["answer"][:300]
    faq_hits = await service.search(policy, SearchFilters(source_type=SourceType.FAQ), k=3)
    assert faq_hits[0].source_id == RETURNS_FAQ_ID
    assert all(h.source_type is SourceType.FAQ for h in faq_hits)


async def test_kn16_reindex_all_indexes_everything_and_drops_stale_rows(
    service, sessionmaker
) -> None:
    stale_product = await insert_stale(sessionmaker, SourceType.PRODUCT)
    stale_faq = await insert_stale(sessionmaker, SourceType.FAQ)

    count = await service.reindex_all()

    indexed = await rows(sessionmaker)
    total = PRODUCT_COUNT + FAQ_COUNT  # hidden ones included
    assert count == total
    assert len(indexed) == total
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


class FlakyEmbedder(FakeEmbeddingProvider):
    """Fails the first `failures` calls as a rate-limited provider does."""

    def __init__(self, failures: int) -> None:
        super().__init__(EMBEDDING_DIMENSIONS)
        self.failures = failures
        self.attempts = 0

    async def embed(self, texts: list[str], *, task: EmbeddingTask) -> list[list[float]]:
        self.attempts += 1
        if self.attempts <= self.failures:
            raise EmbeddingError("Gemini returned 429: quota exceeded")
        return await super().embed(texts, task=task)


class EveryOtherCall(FlakyEmbedder):
    async def embed(self, texts: list[str], *, task: EmbeddingTask) -> list[list[float]]:
        self.attempts += 1
        if self.attempts % 2:
            raise EmbeddingError("429")
        return await FakeEmbeddingProvider.embed(self, texts, task=task)


def retrying(core, embedder, uow_factory) -> tuple[SearchIndexService, list[float]]:
    waited: list[float] = []

    async def sleep(seconds: float) -> None:
        waited.append(seconds)

    service = SearchIndexService(core, embedder, uow_factory, EMBEDDING_DIMENSIONS, sleep=sleep)
    return service, waited


def test_aoc22_the_waits_are_bounded_and_outlast_a_per_minute_quota() -> None:
    assert list(REINDEX_RETRY_DELAYS) == sorted(REINDEX_RETRY_DELAYS)
    assert 60 <= sum(REINDEX_RETRY_DELAYS) <= 300


async def test_aoc22_reindex_waits_and_retries_an_embedding_error(
    core, uow_factory, sessionmaker
) -> None:
    service, waited = retrying(core, FlakyEmbedder(failures=2), uow_factory)

    assert await service.reindex_all() == PRODUCT_COUNT + FAQ_COUNT

    assert waited == list(REINDEX_RETRY_DELAYS[:2])
    assert len(await rows(sessionmaker)) == PRODUCT_COUNT + FAQ_COUNT


async def test_aoc22_every_document_gets_its_own_retries(core, uow_factory, sessionmaker) -> None:
    service, waited = retrying(core, EveryOtherCall(failures=0), uow_factory)

    total = PRODUCT_COUNT + FAQ_COUNT
    assert await service.reindex_all() == total
    assert waited == [REINDEX_RETRY_DELAYS[0]] * total


async def test_aoc22_reindex_fails_when_the_error_stays(core, uow_factory, sessionmaker) -> None:
    embedder = FlakyEmbedder(failures=10_000)
    service, waited = retrying(core, embedder, uow_factory)

    with pytest.raises(EmbeddingError, match="quota"):
        await service.reindex_all()

    assert waited == list(REINDEX_RETRY_DELAYS)
    assert embedder.attempts == len(REINDEX_RETRY_DELAYS) + 1  # one document, then give up
    assert await rows(sessionmaker) == []


async def test_aoc22_only_embedding_errors_are_retried(core, uow_factory, sessionmaker) -> None:
    service, waited = retrying(core, BrokenEmbedder(EMBEDDING_DIMENSIONS), uow_factory)

    with pytest.raises(RuntimeError, match="embedding provider down"):
        await service.reindex_all()

    assert waited == []


async def test_aoc22_one_sync_fails_at_once(core, uow_factory, sessionmaker) -> None:
    embedder = FlakyEmbedder(failures=1)
    service, waited = retrying(core, embedder, uow_factory)

    with pytest.raises(EmbeddingError):  # the stream message is retried instead (B5 6-2)
        await service.sync(SourceType.PRODUCT, DRESS_ID)

    assert (embedder.attempts, waited) == (1, [])
