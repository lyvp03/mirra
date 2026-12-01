"""CF-03: SqlAlchemyUnitOfWork commit / rollback / after_commit / advisory lock."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.integration.accounts import AUTH, Shop
from tests.integration.gadgets import Gadget, gadgets  # noqa: F401 - fixture

from core_api.core.uow import SqlAlchemyUnitOfWork

pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("gadgets")]


def new_doc() -> Gadget:
    return Gadget(name=uuid.uuid4().hex)


async def count(sessionmaker: async_sessionmaker[AsyncSession]) -> int:
    async with sessionmaker() as session:
        return await session.scalar(select(func.count()).select_from(Gadget)) or 0


async def test_cf03_after_commit_runs_only_after_a_successful_commit(sessionmaker) -> None:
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


async def test_cf03_a_lost_event_does_not_fail_the_commit(sessionmaker, caplog) -> None:
    events: list[str] = []

    async def unreachable() -> None:
        raise RedisConnectionError("token=SECRET")

    async def callback() -> None:
        events.append("ran")

    async with SqlAlchemyUnitOfWork(sessionmaker) as uow:
        uow.session.add(new_doc())
        uow.after_commit(unreachable)
        uow.after_commit(callback)
        await uow.commit()

    assert (await count(sessionmaker), events) == (1, ["ran"])
    assert "ConnectionError" in caplog.text and "SECRET" not in caplog.text


async def test_cf03_a_bug_in_a_callback_still_fails(sessionmaker) -> None:
    async def broken() -> None:
        raise ValueError("bug")

    with pytest.raises(ValueError):
        async with SqlAlchemyUnitOfWork(sessionmaker) as uow:
            uow.after_commit(broken)
            await uow.commit()


async def test_cf03_exit_without_commit_rolls_back_and_skips_callbacks(sessionmaker) -> None:
    events: list[str] = []

    async def callback() -> None:
        events.append("ran")

    async with SqlAlchemyUnitOfWork(sessionmaker) as uow:
        uow.session.add(new_doc())
        uow.after_commit(callback)
        await uow.session.flush()
    assert await count(sessionmaker) == 0
    assert events == []


async def test_cf03_exception_rolls_back(sessionmaker) -> None:
    with pytest.raises(RuntimeError):
        async with SqlAlchemyUnitOfWork(sessionmaker) as uow:
            uow.session.add(new_doc())
            await uow.session.flush()
            raise RuntimeError("boom")
    assert await count(sessionmaker) == 0


async def test_cf03_explicit_rollback_drops_pending_callbacks(sessionmaker) -> None:
    events: list[str] = []

    async def callback() -> None:
        events.append("ran")

    async with SqlAlchemyUnitOfWork(sessionmaker) as uow:
        uow.after_commit(callback)
        await uow.rollback()
        await uow.commit()
    assert events == []


async def test_cf03_advisory_lock_serialises_transactions_until_commit(sessionmaker) -> None:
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


async def test_cf03_a_lost_mail_does_not_fail_the_request(shop: Shop, monkeypatch) -> None:
    async def lost(*_args, **_kwargs):
        raise RedisConnectionError("redis is away")

    monkeypatch.setattr(shop.app.state.auth_service._deps.emails, "enqueue", lost)

    registered = await shop.register()
    known = await shop.client.post(f"{AUTH}/password/forgot", json={"email": "lan@example.com"})
    unknown = await shop.client.post(f"{AUTH}/password/forgot", json={"email": "x@example.com"})

    assert registered.status_code == 201, registered.text
    assert (known.status_code, unknown.status_code) == (202, 202)  # B5 3-1
