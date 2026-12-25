"""KN-06..KN-09: table ai.search_documents (migration 0002) and SearchDocumentRepository."""

from __future__ import annotations

import math
import uuid

import pytest
from alembic import command
from pgvector.sqlalchemy import VECTOR
from sqlalchemy import cast, literal, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from ai_service.domain.search import SearchFilters, SourceType
from ai_service.models.search_document import EMBEDDING_DIMENSIONS, SearchDocument
from ai_service.repositories.search_document import SearchDocumentRepository
from tests.integration.conftest import alembic_config
from tests.integration.test_migrations import query

pytestmark = pytest.mark.integration


def axis(index: int, weight: float = 1.0) -> list[float]:
    """Unit vector mostly along one axis; cosine order is easy to predict."""
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[0] = math.sqrt(1 - weight**2)
    vector[index] = weight
    return vector


def doc(source_type: SourceType, embedding: list[float], *, visible: bool = True, content="c"):
    return SearchDocument(
        source_type=source_type,
        source_id=uuid.uuid4(),
        content=content,
        embedding=embedding,
        visible=visible,
    )


async def scalar(engine: AsyncEngine, sql: str) -> object:
    async with engine.connect() as connection:
        return (await connection.execute(text(sql))).scalar()


# --------------------------------------------------------------------------- KN-06, KN-07


async def test_kn06_table_columns_constraints_and_index(engine: AsyncEngine) -> None:
    pk = await scalar(
        engine,
        "SELECT string_agg(a.attname, ',' ORDER BY k.ord) FROM pg_constraint c "
        "CROSS JOIN unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord) "
        "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum "
        "WHERE c.conname = 'pk_search_documents' AND c.contype = 'p'",
    )
    assert pk == "source_type,source_id"

    check = await scalar(
        engine,
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conname = 'ck_search_documents_source_type'",
    )
    assert "PRODUCT" in str(check) and "FAQ" in str(check)

    index = await scalar(
        engine,
        "SELECT indexdef FROM pg_indexes "
        "WHERE schemaname = 'ai' AND indexname = 'ix_search_documents_embedding'",
    )
    assert "USING hnsw (embedding vector_cosine_ops)" in str(index)

    # The migration hardcodes the dimension; it must match the model constant.
    column_type = await scalar(
        engine,
        "SELECT format_type(atttypid, atttypmod) FROM pg_attribute "
        "WHERE attrelid = 'ai.search_documents'::regclass AND attname = 'embedding'",
    )
    assert column_type == f"vector({EMBEDDING_DIMENSIONS})"

    columns = await scalar(
        engine,
        "SELECT string_agg(column_name || ':' || is_nullable, ',' ORDER BY ordinal_position) "
        "FROM information_schema.columns "
        "WHERE table_schema = 'ai' AND table_name = 'search_documents'",
    )
    assert columns == (
        "source_type:NO,source_id:NO,content:NO,embedding:NO,visible:NO,updated_at:NO"
    )


def test_kn06_upgrade_downgrade_upgrade(migrated_db: None) -> None:
    # Sync test: Alembic's env calls asyncio.run(), which cannot nest inside a running loop.
    table = "SELECT to_regclass('ai.search_documents') IS NOT NULL"
    config = alembic_config()
    try:
        command.downgrade(config, "0001")
        assert query(table) == [(False,)]
    finally:
        command.upgrade(config, "head")
    assert query(table) == [(True,)]


async def test_kn07_check_rejects_unknown_source_type(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    async with sessionmaker() as session:
        with pytest.raises(IntegrityError, match="ck_search_documents_source_type"):
            await session.execute(
                text(
                    "INSERT INTO ai.search_documents (source_type, source_id, content, embedding, "
                    "visible) VALUES ('OTHER', gen_random_uuid(), 'x', CAST(:v AS vector), true)"
                ).bindparams(v=str(axis(1))),
            )


# --------------------------------------------------------------------------- KN-08, KN-09


async def test_kn08_upsert_twice_keeps_one_row_with_new_values(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    first = doc(SourceType.PRODUCT, axis(1), content="old")
    async with sessionmaker() as session:
        await SearchDocumentRepository(session).upsert(first)
        await session.commit()
        old_updated_at = await session.scalar(select(SearchDocument.updated_at))

    second = SearchDocument(
        source_type=first.source_type,
        source_id=first.source_id,
        content="new",
        embedding=axis(2),
        visible=False,
    )
    async with sessionmaker() as session:
        await SearchDocumentRepository(session).upsert(second)
        await session.commit()

    async with sessionmaker() as session:
        [row] = (await session.execute(select(SearchDocument))).scalars().all()
    assert (row.content, row.visible) == ("new", False)
    assert row.embedding[2] == pytest.approx(1.0)
    assert row.updated_at > old_updated_at


async def test_kn09_nearest_orders_by_cosine_and_filters(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    best = doc(SourceType.PRODUCT, axis(1, 0.99), content="best")
    good = doc(SourceType.PRODUCT, axis(1, 0.7), content="good")
    weak = doc(SourceType.PRODUCT, axis(2, 0.99), content="weak")
    hidden = doc(SourceType.PRODUCT, axis(1, 1.0), visible=False, content="hidden")
    faq = doc(SourceType.FAQ, axis(1, 1.0), content="faq")
    async with sessionmaker() as session:
        repo = SearchDocumentRepository(session)
        for item in (weak, hidden, faq, good, best):
            await repo.upsert(item)
        await session.commit()

    async with sessionmaker() as session:
        repo = SearchDocumentRepository(session)
        hits = await repo.nearest(axis(1, 1.0), k=10, filters=SearchFilters(SourceType.PRODUCT))
        top_two = await repo.nearest(axis(1, 1.0), k=2, filters=SearchFilters(SourceType.PRODUCT))
        faq_hits = await repo.nearest(axis(1, 1.0), k=10, filters=SearchFilters(SourceType.FAQ))

    assert [h.content for h in hits] == ["best", "good", "weak"]
    assert hits[0].source_id == best.source_id
    assert hits[0].source_type is SourceType.PRODUCT
    assert hits[0].score == pytest.approx(0.99, abs=1e-4)  # cosine similarity, not distance
    assert hits[0].score > hits[1].score > hits[2].score
    assert [h.content for h in top_two] == ["best", "good"]
    assert [h.content for h in faq_hits] == ["faq"]


async def test_remove_and_ids(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    keep = doc(SourceType.PRODUCT, axis(1))
    gone = doc(SourceType.PRODUCT, axis(2))
    faq = doc(SourceType.FAQ, axis(3))
    async with sessionmaker() as session:
        repo = SearchDocumentRepository(session)
        for item in (keep, gone, faq):
            await repo.upsert(item)
        await repo.remove(SourceType.PRODUCT, gone.source_id)
        await repo.remove(SourceType.PRODUCT, uuid.uuid4())  # absent: no-op
        await session.commit()
        assert await repo.ids(SourceType.PRODUCT) == {keep.source_id}
        assert await repo.ids(SourceType.FAQ) == {faq.source_id}


async def test_contents_answers_the_text_of_the_indexed_ones(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> None:
    top = doc(SourceType.PRODUCT, axis(1), content="top")
    hidden = doc(SourceType.PRODUCT, axis(2), visible=False, content="hidden")
    faq = doc(SourceType.FAQ, axis(3), content="faq")
    async with sessionmaker() as session:
        repo = SearchDocumentRepository(session)
        for item in (top, hidden, doc(SourceType.PRODUCT, axis(4), content="not asked"), faq):
            await repo.upsert(item)
        await session.commit()
        asked = [top.source_id, hidden.source_id, faq.source_id, uuid.uuid4()]
        found = await repo.contents(SourceType.PRODUCT, asked)
    assert found == {top.source_id: "top", hidden.source_id: "hidden"}


async def test_engine_round_trips_vectors_without_an_asyncpg_codec(engine: AsyncEngine) -> None:
    # pgvector's SQLAlchemy type binds and parses text. Registering pgvector.asyncpg's binary
    # codec on top breaks every bind ("expected list or ndarray"), so core/db.py must not do it.
    vector = cast(literal([1.0, 2.0, 2.0], VECTOR(3)), VECTOR(3))
    async with engine.connect() as connection:
        value, distance = (
            await connection.execute(select(vector, vector.cosine_distance([2.0, 4.0, 4.0])))
        ).one()
    assert value == [1.0, 2.0, 2.0]
    assert distance == pytest.approx(0.0, abs=1e-6)
