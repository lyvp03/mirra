"""A table that exists only in tests, to exercise the unit of work and the repository."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from datetime import datetime

import pytest
from sqlalchemy import DateTime, String, func
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from core_api.models.base import SCHEMA


class TestBase(DeclarativeBase):  # not core's metadata: migrations never see this table
    pass


class Gadget(TestBase):
    __tablename__ = "test_gadgets"
    __table_args__ = {"schema": SCHEMA}  # noqa: RUF012

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(50), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


@pytest.fixture
async def gadgets(engine: AsyncEngine) -> AsyncIterator[None]:
    async with engine.begin() as connection:
        await connection.run_sync(TestBase.metadata.drop_all)
        await connection.run_sync(TestBase.metadata.create_all)
    yield
    async with engine.begin() as connection:
        await connection.run_sync(TestBase.metadata.drop_all)
