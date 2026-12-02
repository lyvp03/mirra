"""PAC-01: migrations 0005-0007 (provinces, wards, addresses, cart_items) and their constraints."""

from __future__ import annotations

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from tests.integration.conftest import alembic_config
from tests.integration.test_migrations import query, versions

pytestmark = pytest.mark.integration

USER = "33333333-3333-3333-3333-333333333333"
CATEGORY = "11111111-1111-1111-1111-111111111111"
PRODUCT = "22222222-2222-2222-2222-222222222222"
VARIANT = "44444444-4444-4444-4444-444444444444"


def test_pac01_down_to_c3_and_up_again() -> None:
    config = alembic_config()
    head = ScriptDirectory.from_config(config).get_current_head()

    command.downgrade(config, "0004")
    assert versions() == ["0004"]
    tables = {row[0] for row in query("SELECT tablename FROM pg_tables WHERE schemaname = 'core'")}
    assert not tables & {"provinces", "wards", "addresses", "cart_items"}

    command.upgrade(config, "head")
    assert versions() == [head]


async def run(engine, *statements: str) -> None:
    async with engine.begin() as connection:
        for statement in statements:
            await connection.execute(text(statement))


async def count(engine, table: str) -> int:
    async with engine.connect() as connection:
        return await connection.scalar(text(f"SELECT count(*) FROM core.{table}"))


CLEAN = (
    "TRUNCATE core.users, core.provinces, core.categories CASCADE",
    "DELETE FROM core.products",
)


@pytest.fixture
async def rows(engine):
    """A customer, a ward and a variant to point at."""
    await run(engine, *CLEAN)
    await run(
        engine,
        f"INSERT INTO core.users (id, email, full_name, role) "
        f"VALUES ('{USER}', 'a@example.com', 'A', 'CUSTOMER')",
        "INSERT INTO core.provinces (code, name) VALUES ('99', 'Tỉnh Thử')",
        "INSERT INTO core.wards (code, province_code, name, lat, lng) "
        "VALUES ('99001', '99', 'Phường Một', 21.0, 105.8)",
        f"INSERT INTO core.categories (id, name, slug, slot) "
        f"VALUES ('{CATEGORY}', 'Áo', 'ao', 'TOP')",
        f"INSERT INTO core.products (id, category_id, name, slug, description) "
        f"VALUES ('{PRODUCT}', '{CATEGORY}', 'Fleur Top', 'fleur-top', 'Áo ren')",
        f"INSERT INTO core.product_variants (id, product_id, sku, color, size, weight_gram, stock) "
        f"VALUES ('{VARIANT}', '{PRODUCT}', 'A', 'Kem', 'S', 200, 1)",
    )
    yield engine
    await run(engine, *CLEAN)


def address(default: bool = False, ward: str = "99001") -> str:
    return (
        "INSERT INTO core.addresses (user_id, receiver_name, phone, ward_code, street, is_default) "
        f"VALUES ('{USER}', 'Lan', '0912345678', '{ward}', '1 Hàng Bông', {default})"
    )


def cart(quantity: int) -> str:
    return (
        "INSERT INTO core.cart_items (user_id, variant_id, quantity) "
        f"VALUES ('{USER}', '{VARIANT}', {quantity})"
    )


async def test_pac01_an_address_gets_an_id_a_time_and_is_not_default(rows) -> None:
    await run(rows, address())

    async with rows.connect() as connection:
        row = (
            await connection.execute(
                text(
                    "SELECT id IS NOT NULL, created_at IS NOT NULL, is_default FROM core.addresses"
                )
            )
        ).one()
    assert tuple(row) == (True, True, False)


@pytest.mark.parametrize(
    "statements",
    [
        [address(True), address(True)],  # one default per user
        [address(ward="00000")],  # unknown ward
        [cart(0)],
        [cart(11)],
        [cart(1), cart(2)],  # one line per variant
        [
            "INSERT INTO core.wards (code, province_code, name, lat, lng) "
            "VALUES ('99002', '99', 'x', NULL, 105.8)"
        ],
        [
            "INSERT INTO core.wards (code, province_code, name, lat, lng) "
            "VALUES ('98001', '98', 'x', 1, 1)"
        ],  # unknown province
        [address(), "DELETE FROM core.wards"],  # still used by an address
    ],
)
async def test_pac01_bad_rows_are_refused(rows, statements: list[str]) -> None:
    with pytest.raises(IntegrityError):
        await run(rows, *statements)


async def test_pac01_many_addresses_but_one_default(rows) -> None:
    await run(rows, address(True), address(), address())

    assert await count(rows, "addresses") == 3


async def test_pac01_addresses_and_cart_lines_go_with_their_owner(rows) -> None:
    await run(rows, address(True), cart(10), "DELETE FROM core.users")

    assert (await count(rows, "addresses"), await count(rows, "cart_items")) == (0, 0)


async def test_pac01_a_cart_line_goes_with_its_variant(rows) -> None:
    await run(rows, cart(1), "DELETE FROM core.product_variants")

    assert await count(rows, "cart_items") == 0
