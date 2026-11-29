"""KN-21: SqlAlchemyUnitOfWork commit / rollback / after_commit / advisory lock."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ai_service.core.uow import SqlAlchemyUnitOfWork
from ai_service.models.search_document import EMBEDDING_DIMENSIONS, SearchDocument

pytestmark = pytest.mark.integration


def new_doc() -> SearchDocument:
    return SearchDocument(
        source_type="FAQ",
        source_id=uuid.uuid4(),
        content="x",
        embedding=[1.0] + [0.0] * (EMBEDDING_DIMENSIONS - 1),
        visible=True,
    )


async def count(sessionmaker: async_sessionmaker[AsyncSession]) -> int:
    async with sessionmaker() as session:
        return await session.scalar(select(func.count()).select_from(SearchDocument)) or 0


async def test_kn21_after_commit_runs_only_after_a_successful_commit(sessionmaker) -> None:
    events: list[str] = []

    async def callback(name: str) -> None:
        # The row is already visible to another session when the callback runs.
        events.append(f"{name}:{await count(sessionmaker)}")

    async with SqlAlchemyUnitOfWork(sessionmaker) as uow:
        uow.session.add(new_doc())
        uow.after_commit(lambda: callback("first"))
        uow.after_commit(lambda: callback("second"))
        await uow.session.flush()
        assert events == []
        await uow.commit()
    assert events == ["first:1", "second:1"]


async def test_kn21_exit_without_commit_rolls_back_and_skips_callbacks(sessionmaker) -> None:
    events: list[str] = []

    async def callback() -> None:
        events.append("ran")

    async with SqlAlchemyUnitOfWork(sessionmaker) as uow:
        uow.session.add(new_doc())
        uow.after_commit(callback)
        await uow.session.flush()
    assert await count(sessionmaker) == 0
    assert events == []


async def test_kn21_exception_rolls_back(sessionmaker) -> None:
    with pytest.raises(RuntimeError):
        async with SqlAlchemyUnitOfWork(sessionmaker) as uow:
            uow.session.add(new_doc())
            await uow.session.flush()
            raise RuntimeError("boom")
    assert await count(sessionmaker) == 0


async def test_kn21_explicit_rollback_drops_pending_callbacks(sessionmaker) -> None:
    events: list[str] = []

    async def callback() -> None:
        events.append("ran")

    async with SqlAlchemyUnitOfWork(sessionmaker) as uow:
        uow.after_commit(callback)
        await uow.rollback()
        await uow.commit()
    assert events == []


async def test_advisory_lock_serialises_transactions_until_commit(sessionmaker) -> None:
    key = 424242
    order: list[str] = []

    async def holder(started: asyncio.Event, release: asyncio.Event) -> None:
        async with SqlAlchemyUnitOfWork(sessionmaker) as uow:
            await uow.advisory_lock(key)
            started.set()
            await release.wait()
            order.append("holder-commit")
            await uow.commit()

    async def waiter() -> None:
        async with SqlAlchemyUnitOfWork(sessionmaker) as uow:
            await uow.advisory_lock(key)
            order.append("waiter-locked")
            # pg_advisory_xact_lock is released at transaction end.
            assert (await uow.session.execute(text("SELECT 1"))).scalar() == 1

    started, release = asyncio.Event(), asyncio.Event()
    holding = asyncio.create_task(holder(started, release))
    await started.wait()
    waiting = asyncio.create_task(waiter())
    await asyncio.sleep(0.3)
    assert order == []  # waiter is blocked on the lock
    release.set()
    await asyncio.gather(holding, waiting)
    assert order == ["holder-commit", "waiter-locked"]
