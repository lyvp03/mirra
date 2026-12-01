"""UnitOfWork (B6 2): one transaction per use case, with work deferred until after commit.

Leaving the `async with` block without `commit()` rolls back. `after_commit` callbacks (publishing
events, invalidating caches) run only after a successful commit, in registration order; a rollback
drops them. A callback that cannot reach Redis is logged and skipped: the data is committed, and
losing the event is accepted (B5 6-2).
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from types import TracebackType
from typing import Self

from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

AfterCommit = Callable[[], Awaitable[None]]

logger = logging.getLogger(__name__)


class UnitOfWork(ABC):
    session: AsyncSession

    def __init__(self) -> None:
        self._after_commit: list[AfterCommit] = []

    def after_commit(self, callback: AfterCommit) -> None:
        self._after_commit.append(callback)

    @abstractmethod
    async def commit(self) -> None: ...

    @abstractmethod
    async def rollback(self) -> None: ...

    @abstractmethod
    async def advisory_lock(self, key: int) -> None:
        """Block until this transaction holds the lock; it is released at commit or rollback."""

    @abstractmethod
    async def __aenter__(self) -> Self: ...

    @abstractmethod
    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    async def _run_after_commit(self) -> None:
        callbacks, self._after_commit = self._after_commit, []
        for callback in callbacks:
            try:
                await callback()
            except (RedisError, OSError) as exc:
                # Only the type: the text of the error could quote what was being sent.
                logger.error("Lost an event after commit: %s", type(exc).__name__)


class SqlAlchemyUnitOfWork(UnitOfWork):
    def __init__(self, sessionmaker: async_sessionmaker[AsyncSession]) -> None:
        super().__init__()
        self._sessionmaker = sessionmaker

    async def __aenter__(self) -> Self:
        self.session = self._sessionmaker()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        try:
            await self.rollback()  # no-op when everything was committed
        finally:
            await self.session.close()

    async def commit(self) -> None:
        await self.session.commit()
        await self._run_after_commit()

    async def rollback(self) -> None:
        self._after_commit.clear()
        await self.session.rollback()

    async def advisory_lock(self, key: int) -> None:
        await self.session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
