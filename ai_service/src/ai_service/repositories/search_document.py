"""SearchDocumentRepository (B6 4-4): upsert / remove / nearest-neighbour search.

It does not extend B6 `Repository~T~`: that base is keyed by a single `id: UUID`, this table has a
composite key (docs/plans/knowledge.md section 4).
"""

from __future__ import annotations

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ai_service.domain.search import SearchFilters, SearchHit, SourceType
from ai_service.models.search_document import SearchDocument


class SearchDocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert(self, doc: SearchDocument) -> None:
        stmt = insert(SearchDocument).values(
            source_type=doc.source_type,
            source_id=doc.source_id,
            content=doc.content,
            embedding=doc.embedding,
            visible=doc.visible,
            updated_at=func.now(),
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[SearchDocument.source_type, SearchDocument.source_id],
            set_={
                "content": stmt.excluded.content,
                "embedding": stmt.excluded.embedding,
                "visible": stmt.excluded.visible,
                "updated_at": func.now(),
            },
        )
        await self._session.execute(stmt)

    async def remove(self, source_type: SourceType, id: UUID) -> None:
        await self._session.execute(
            delete(SearchDocument).where(
                SearchDocument.source_type == source_type, SearchDocument.source_id == id
            )
        )

    async def nearest(self, vector: list[float], k: int, filters: SearchFilters) -> list[SearchHit]:
        """The k visible documents the filters allow, closest to `vector` by cosine similarity."""
        # pgvector >= 0.8: keep scanning the HNSW graph until k rows pass the WHERE filter, in exact
        # distance order. Without it, a filter can return fewer than k rows. SET LOCAL = this
        # transaction only.
        await self._session.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
        distance = SearchDocument.embedding.cosine_distance(vector)
        wanted = [
            SearchDocument.source_type == filters.source_type,
            SearchDocument.visible.is_(True),
        ]
        if filters.source_ids is not None:
            wanted.append(SearchDocument.source_id.in_(filters.source_ids))
        rows = await self._session.execute(
            select(
                SearchDocument.source_type,
                SearchDocument.source_id,
                SearchDocument.content,
                (1 - distance).label("score"),
            )
            .where(*wanted)
            .order_by(distance)
            .limit(k)
        )
        return [
            SearchHit(SourceType(row.source_type), row.source_id, row.content, float(row.score))
            for row in rows
        ]

    async def ids(self, source_type: SourceType) -> set[UUID]:
        result = await self._session.scalars(
            select(SearchDocument.source_id).where(SearchDocument.source_type == source_type)
        )
        return set(result)

    async def contents(self, source_type: SourceType, ids: Sequence[UUID]) -> dict[UUID, str]:
        """The text of each of these documents, by id; one that is not indexed is left out."""
        rows = await self._session.execute(
            select(SearchDocument.source_id, SearchDocument.content).where(
                SearchDocument.source_type == source_type, SearchDocument.source_id.in_(ids)
            )
        )
        return {row.source_id: row.content for row in rows}
