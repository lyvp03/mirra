"""CAT-02: the catalog and settings tables of B4 and their constraints, as mirra_core."""

from __future__ import annotations

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from core_api.models import (
    addresses,
    admin_units,
    cart,
    catalog,
    faqs,
    identity,
    orders,
    reviews,
    settings,
)
from core_api.models.base import SCHEMA, Base

pytestmark = pytest.mark.integration
MODELS = (
    addresses,
    admin_units,
    cart,
    catalog,
    faqs,
    identity,
    orders,
    reviews,
    settings,
)  # importing them registers their tables

CATEGORY = "11111111-1111-1111-1111-111111111111"
PRODUCT = "22222222-2222-2222-2222-222222222222"


async def run(engine, *statements: str) -> None:
    async with engine.begin() as connection:
        for statement in statements:
            await connection.execute(text(statement))


@pytest.fixture
async def product(engine):
    """One hidden product in one category; removed afterwards."""
    clean = ("DELETE FROM core.products", "DELETE FROM core.categories")
    await run(engine, *clean)
    await run(
        engine,
        f"INSERT INTO core.categories (id, name, slug, slot) "
        f"VALUES ('{CATEGORY}', 'Áo', 'ao', 'TOP')",
        f"INSERT INTO core.products (id, category_id, name, slug, description) "
        f"VALUES ('{PRODUCT}', '{CATEGORY}', 'Fleur Top', 'fleur-top', 'Áo ren')",
    )
    yield engine
    await run(engine, *clean)


def variant(values: str) -> str:
    columns = "(product_id, sku, color, color_hex, size, weight_gram, stock)"
    return f"INSERT INTO core.product_variants {columns} VALUES ('{PRODUCT}', {values})"


def promotion(price: int, start: str, end: str) -> str:
    return (
        "INSERT INTO core.promotions (product_id, sale_price, starts_at, ends_at) "
        f"VALUES ('{PRODUCT}', {price}, '{start}', '{end}')"
    )


async def test_cat02_defaults_of_a_new_product(product) -> None:
    async with product.connect() as connection:
        row = (
            await connection.execute(
                text(
                    "SELECT status, try_on_enabled, ai_generated, price, size_chart_id, "
                    "updated_at IS NOT NULL FROM core.products"
                )
            )
        ).one()

    assert tuple(row) == ("HIDDEN", False, False, None, None, True)


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO core.categories (name, slug, slot) VALUES ('x', 'x', 'HAT')",
        "INSERT INTO core.categories (name, slug, slot) VALUES ('x', 'ao', 'TOP')",
        "UPDATE core.products SET status = 'PUBLISHED'",  # no price yet
        "UPDATE core.products SET price = 0",
        "UPDATE core.products SET status = 'SOLD', price = 1",
        variant("'A', 'Kem', '#FFFFFF', 'S', 200, 1"),  # upper case colour code
        variant("'A', 'Kem', NULL, 'S', 0, 1"),
        variant("'A', 'Kem', NULL, 'S', 200, -1"),
        "INSERT INTO core.product_images (product_id, kind, object_key) "
        f"VALUES ('{PRODUCT}', 'DRAWING', 'a.webp')",
        promotion(0, "2026-12-01", "2026-12-02"),
        promotion(1, "2026-12-02", "2026-12-02"),
        "INSERT INTO core.setting_history (setting_key, new_value) VALUES ('no.such', '1')",
        "DELETE FROM core.categories",  # still has a product
    ],
)
async def test_cat02_bad_rows_are_refused(product, statement: str) -> None:
    with pytest.raises(IntegrityError):
        await run(product, statement)


async def test_cat02_a_colour_and_size_exist_once(product) -> None:
    await run(product, variant("'A', 'Kem', '#efe7da', 'S', 200, 1"))

    with pytest.raises(IntegrityError):
        await run(product, variant("'B', 'Kem', '#efe7da', 'S', 200, 1"))


async def test_cat02_a_product_takes_its_children_with_it(product) -> None:
    await run(
        product,
        variant("'A', 'Kem', NULL, 'S', 200, 1"),
        "INSERT INTO core.product_images (product_id, kind, object_key) "
        f"VALUES ('{PRODUCT}', 'MODEL', 'a.webp')",
        promotion(1, "2026-12-01", "2026-12-02"),
        "DELETE FROM core.products",
    )

    async with product.connect() as connection:
        for table in ("product_variants", "product_images", "promotions"):
            assert await connection.scalar(text(f"SELECT count(*) FROM core.{table}")) == 0


async def test_cat02_search_can_ignore_vietnamese_accents(engine) -> None:
    async with engine.connect() as connection:
        plain = await connection.scalar(text("SELECT core.unaccent('Đầm Lụa Xếp Ly, Áo Thun')"))

    assert plain == "Dam Lua Xep Ly, Ao Thun"


async def test_cat02_models_and_migrations_agree(engine) -> None:
    def differences(connection) -> list:
        context = MigrationContext.configure(
            connection,
            opts={
                "include_schemas": True,
                "include_name": lambda name, kind, _: (
                    name == SCHEMA
                    if kind == "schema"
                    else not str(name).startswith("test_") and name != "alembic_version"
                ),
                "compare_server_default": False,
            },
        )
        return compare_metadata(context, Base.metadata)

    async with engine.connect() as connection:
        assert await connection.run_sync(differences) == []
