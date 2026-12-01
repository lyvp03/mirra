"""CF-04: Repository get, add, delete and page (B6 2, B5 1-3)."""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select
from tests.integration.gadgets import Gadget, gadgets  # noqa: F401 - fixture

from core_api.core.repository import Repository
from core_api.core.uow import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration


class GadgetRepository(Repository[Gadget]):
    model = Gadget


@pytest.fixture
async def uow(sessionmaker, gadgets):  # noqa: F811
    async with SqlAlchemyUnitOfWork(sessionmaker) as unit:
        yield unit


async def test_cf04_add_get_delete(uow) -> None:
    repo = GadgetRepository(uow.session)
    gadget = Gadget(name="lamp")

    await repo.add(gadget)

    assert gadget.id is not None and gadget.created_at is not None
    assert await repo.get(gadget.id) is gadget
    assert await repo.get(uuid4()) is None
    await repo.delete(gadget)
    assert await repo.get(gadget.id) is None


async def test_cf04_pages(uow) -> None:
    repo = GadgetRepository(uow.session)
    for n in range(25):
        await repo.add(Gadget(name=f"g{n:02}"))
    query = select(Gadget).order_by(Gadget.name)

    second = await repo.page(query, 2, 10)
    beyond = await repo.page(query, 4, 10)
    filtered = await repo.page(query.where(Gadget.name < "g03"), 1, 2)

    assert [g.name for g in second.items] == [f"g{n:02}" for n in range(10, 20)]
    assert (second.page, second.page_size, second.total) == (2, 10, 25)
    assert (beyond.items, beyond.total) == ([], 25)
    assert ([g.name for g in filtered.items], filtered.total) == (["g00", "g01"], 3)


@pytest.mark.parametrize(("page", "size"), [(0, 10), (1, 0), (1, 101)])
async def test_cf04_impossible_pages_are_a_programming_error(uow, page: int, size: int) -> None:
    with pytest.raises(ValueError, match="checked by the route"):
        await GadgetRepository(uow.session).page(select(Gadget), page, size)
