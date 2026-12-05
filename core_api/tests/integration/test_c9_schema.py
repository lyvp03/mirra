"""ADM-07 (schema part): migration 0009, `core.reviews` (B4 4.16) and the auth_tokens
(user_id, kind) index (B4 8-1): up, down, up; the key, the CHECK and the cascade with the order
line."""

from __future__ import annotations

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from tests.integration.conftest import alembic_config
from tests.integration.test_c5_schema import (
    CLEAN,
    ORDER,
    VARIANT,
    count,
    item,
    order,
    rows,  # noqa: F401 - fixture
    run,
)
from tests.integration.test_migrations import query, versions

pytestmark = pytest.mark.integration


def core_tables() -> set[str]:
    return {row[0] for row in query("SELECT tablename FROM pg_tables WHERE schemaname = 'core'")}


def token_indexes() -> set[str]:
    return {
        row[0]
        for row in query(
            "SELECT indexname FROM pg_indexes WHERE schemaname = 'core' "
            "AND tablename = 'auth_tokens'"
        )
    }


def review(rating: int = 5, content: str = "NULL") -> str:
    return (
        "INSERT INTO core.reviews (order_id, variant_id, rating, content) "
        f"VALUES ('{ORDER}', '{VARIANT}', {rating}, {content})"
    )


def test_adm07_down_to_c8_and_up_again() -> None:
    config = alembic_config()
    head = ScriptDirectory.from_config(config).get_current_head()

    command.downgrade(config, "0008")
    assert versions() == ["0008"]
    assert "reviews" not in core_tables()
    assert "ix_auth_tokens_user_id" in token_indexes()
    assert "ix_auth_tokens_user_id_kind" not in token_indexes()

    command.upgrade(config, "head")
    assert versions() == [head] == ["0009"]
    assert "reviews" in core_tables()
    assert "ix_auth_tokens_user_id_kind" in token_indexes()
    assert "ix_auth_tokens_user_id" not in token_indexes()  # covered by the new one


async def test_adm07_a_review_of_a_line_starts_visible(rows) -> None:  # noqa: F811
    await run(rows, order(status="DELIVERED"), item(), review(4, "'Đẹp'"))

    async with rows.connect() as connection:
        found = await connection.execute(
            text("SELECT hidden, created_at IS NOT NULL FROM core.reviews")
        )
        hidden, created = found.one()
    assert (hidden, created) == (False, True)


@pytest.mark.parametrize(
    "statements",
    [
        [order(), item(), review(0)],
        [order(), item(), review(6)],
        [order(), review()],  # no such line
        [order(), item(), review(), review()],  # one per line
    ],
)
async def test_adm07_bad_reviews_are_refused(rows, statements) -> None:  # noqa: F811
    with pytest.raises(IntegrityError):
        await run(rows, *statements)


async def test_adm07_a_review_goes_with_its_line(rows) -> None:  # noqa: F811
    await run(rows, order(), item(), review(), "DELETE FROM core.order_items")

    assert await count(rows, "reviews") == 0
    await run(rows, *CLEAN)
