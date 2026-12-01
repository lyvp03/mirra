"""SearchIndexService (B6 4-4): keeps ai.search_documents in sync with core and answers searches.

Events carry only IDs (B5 6-2), so `sync` always re-reads the document from core: it is idempotent
and the order of events does not matter. A 404 from core means the document was deleted.
A failed `sync` of an event is retried by its stream; `reindex_all` has no stream behind it and
waits and retries by itself.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import Awaitable, Callable
from math import ceil
from uuid import UUID

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.embedding import EmbeddingError, EmbeddingProvider, EmbeddingTask
from ai_service.core.cost import CostRecorder, Feature
from ai_service.core.errors import AppError
from ai_service.core.uow import UnitOfWork
from ai_service.domain.search import SearchFilters, SearchHit, SourceType, build_content
from ai_service.models.search_document import SearchDocument
from ai_service.repositories.search_document import SearchDocumentRepository

logger = logging.getLogger(__name__)

INDEX_DOCUMENTS_PATH = "/internal/v1/index-documents"  # B5 4-2, ADR 0004
MAX_K = 50
# Waits of `reindex_all` between tries of one document, in seconds: together longer than the
# one-minute window of a provider's rate limit.
REINDEX_RETRY_DELAYS = (5.0, 15.0, 30.0, 60.0)


class SearchIndexService:
    def __init__(
        self,
        core: CoreApiClient,
        embedder: EmbeddingProvider,
        uow_factory: Callable[[], UnitOfWork],
        dimensions: int,
        costs: CostRecorder | None = None,
        sleep: Callable[[float], Awaitable[object]] = asyncio.sleep,
    ) -> None:
        if embedder.dimensions != dimensions:
            raise ValueError(
                f"Embedding provider returns {embedder.dimensions} dimensions, "
                f"the index column has {dimensions}"
            )
        self._core = core
        self._embedder = embedder
        self._uow_factory = uow_factory
        self._costs = costs
        self._sleep = sleep

    async def sync(self, source_type: SourceType, id: UUID) -> None:
        async with self._uow_factory() as uow:
            # Two workers syncing the same document wait for each other, so a stale read can
            # never overwrite a newer one. Held until commit or rollback.
            await uow.advisory_lock(_lock_key(source_type, id))
            repo = SearchDocumentRepository(uow.session)
            try:
                doc = await self._core.internal(f"{INDEX_DOCUMENTS_PATH}/{source_type}/{id}", {})
            except AppError as exc:
                if exc.code != "NOT_FOUND":
                    raise
                await repo.remove(source_type, id)
            else:
                content = build_content(source_type, doc)
                [vector] = await self._embed(content, EmbeddingTask.DOCUMENT)
                await repo.upsert(
                    SearchDocument(
                        source_type=source_type,
                        source_id=id,
                        content=content,
                        embedding=vector,
                        visible=bool(doc["visible"]),
                    )
                )
            await uow.commit()

    async def _embed(self, text: str, task: EmbeddingTask) -> list[list[float]]:
        vectors = await self._embedder.embed([text], task=task)
        if self._costs is not None:
            # The provider returns no token count: estimate 4 characters per token (D11).
            tokens = max(1, ceil(len(text) / 4))
            await self._costs.record_units(Feature.EMBEDDING, self._embedder.model_id, tokens)
        return vectors

    async def reindex_all(self) -> int:
        """Re-sync everything core lists (recovers lost events, B5 6-2). Returns the number synced.

        Indexed documents core no longer lists are re-synced too, not deleted blindly: core then
        answers 404 and `sync` removes them, while one created after the listing is kept.

        An EmbeddingError (typically a rate limit) is retried after the REINDEX_RETRY_DELAYS;
        when it stays, the rebuild fails and what was synced so far is kept.
        """
        synced = 0
        for source_type in SourceType:
            listed = await self._core.internal(f"{INDEX_DOCUMENTS_PATH}/{source_type}", {})
            ids = {UUID(raw) for raw in listed["ids"]}
            for id in sorted(ids):
                await self._sync_with_retry(source_type, id)
            synced += len(ids)
            async with self._uow_factory() as uow:
                stale = await SearchDocumentRepository(uow.session).ids(source_type) - ids
            for id in sorted(stale):
                await self._sync_with_retry(source_type, id)
            logger.info("Reindexed %d %s documents, %d stale", len(ids), source_type, len(stale))
        return synced

    async def _sync_with_retry(self, source_type: SourceType, id: UUID) -> None:
        for delay in REINDEX_RETRY_DELAYS:
            try:
                await self.sync(source_type, id)
                return
            except EmbeddingError as exc:
                logger.warning(
                    "Embedding %s %s failed, next try in %.0f s: %s", source_type, id, delay, exc
                )
                await self._sleep(delay)
        await self.sync(source_type, id)  # the last try: its error ends the rebuild

    async def search(self, query: str, filters: SearchFilters, k: int) -> list[SearchHit]:
        if not 1 <= k <= MAX_K:
            raise ValueError(f"k must be between 1 and {MAX_K}, got {k}")
        query = query.strip()
        if not query:
            return []  # B7: without a query the tool skips the vector step
        [vector] = await self._embed(query, EmbeddingTask.QUERY)
        async with self._uow_factory() as uow:
            return await SearchDocumentRepository(uow.session).nearest(
                vector, k, filters.source_type
            )


def _lock_key(source_type: SourceType, id: UUID) -> int:
    """Stable signed 64-bit key for pg_advisory_xact_lock.

    Not hash(): Python salts str hashes per process, so two workers would get different keys.
    """
    digest = hashlib.blake2b(f"search_documents:{source_type}:{id}".encode(), digest_size=8)
    return int.from_bytes(digest.digest(), "big", signed=True)
