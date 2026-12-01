"""Create the catalog and settings tables (B4 4.5-4.9, 4.18) and the unaccent extension used by
the product search (plan C2 rule 3).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _timestamp(name: str = "created_at") -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _table(name: str, *items: sa.schema.SchemaItem) -> None:
    op.create_table(name, *items, schema="core")


def _primary_key(table: str, column: str = "id") -> sa.PrimaryKeyConstraint:
    return sa.PrimaryKeyConstraint(column, name=op.f(f"pk_{table}"))


def _unique(table: str, *columns: str) -> sa.UniqueConstraint:
    return sa.UniqueConstraint(*columns, name=op.f(f"uq_{table}_{'_'.join(columns)}"))


def _check(table: str, name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=op.f(f"ck_{table}_{name}"))


def _references(table: str, column: str, target: str, key: str = "id", **options: str):
    return sa.ForeignKeyConstraint(
        [column],
        [f"core.{target}.{key}"],
        name=op.f(f"fk_{table}_{column}_{target}"),
        **options,
    )


def _of_product(table: str) -> sa.ForeignKeyConstraint:
    return _references(table, "product_id", "products", ondelete="CASCADE")


def upgrade() -> None:
    # Trusted: mirra_core may create it with its CREATE right on the database.
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA core")
    _create_catalog()
    _create_product_children()
    _create_settings()


def _create_catalog() -> None:
    _table(
        "categories",
        _id(),
        _timestamp(),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("slug", sa.String(120), nullable=False),
        sa.Column("slot", sa.String(10), nullable=False),
        _primary_key("categories"),
        _unique("categories", "slug"),
        _check(
            "categories", "slot", "slot IN ('TOP', 'BOTTOM', 'ONE_PIECE', 'OTHER', 'ACCESSORY')"
        ),
    )
    _table(
        "size_charts",
        _id(),
        _timestamp(),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("measurements", postgresql.JSONB(), nullable=False),
        _primary_key("size_charts"),
    )
    _table(
        "products",
        _id(),
        _timestamp(),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("size_chart_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("name_vi", sa.String(200), nullable=True),
        sa.Column("slug", sa.String(220), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("material", sa.String(200), nullable=True),
        sa.Column("price", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(10), server_default="HIDDEN", nullable=False),
        sa.Column("try_on_enabled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("ai_generated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        _timestamp("updated_at"),
        _primary_key("products"),
        _unique("products", "slug"),
        _references("products", "category_id", "categories"),
        _references("products", "size_chart_id", "size_charts"),
        _check("products", "price", "price > 0"),
        _check("products", "status", "status IN ('HIDDEN', 'PUBLISHED')"),
        _check("products", "published_has_price", "status = 'HIDDEN' OR price IS NOT NULL"),
    )
    op.create_index(
        "ix_products_category_id_status", "products", ["category_id", "status"], schema="core"
    )


def _create_product_children() -> None:
    _table(
        "product_variants",
        _id(),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("sku", sa.String(50), nullable=False),
        sa.Column("color", sa.String(50), nullable=False),
        sa.Column("color_hex", sa.String(7), nullable=True),
        sa.Column("size", sa.String(10), nullable=False),
        sa.Column("weight_gram", sa.Integer(), nullable=False),
        sa.Column("stock", sa.Integer(), nullable=False),
        _primary_key("product_variants"),
        _unique("product_variants", "sku"),
        _unique("product_variants", "product_id", "color", "size"),
        _of_product("product_variants"),
        _check("product_variants", "color_hex", "color_hex ~ '^#[0-9a-f]{6}$'"),
        _check("product_variants", "weight_gram", "weight_gram > 0"),
        _check("product_variants", "stock", "stock >= 0"),
    )
    _table(
        "product_images",
        _id(),
        _timestamp(),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("color", sa.String(50), nullable=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("object_key", sa.String(255), nullable=False),
        sa.Column("position", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        _primary_key("product_images"),
        _of_product("product_images"),
        _check("product_images", "kind", "kind IN ('MODEL', 'FLAT_LAY')"),
    )
    op.create_index(
        "ix_product_images_product_id_position",
        "product_images",
        ["product_id", "position"],
        schema="core",
    )
    _table(
        "promotions",
        _id(),
        _timestamp(),
        sa.Column("product_id", sa.Uuid(), nullable=False),
        sa.Column("sale_price", sa.Integer(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        _primary_key("promotions"),
        _of_product("promotions"),
        _check("promotions", "sale_price", "sale_price > 0"),
        _check("promotions", "window", "starts_at < ends_at"),
    )
    op.create_index(
        "ix_promotions_product_id_starts_at",
        "promotions",
        ["product_id", "starts_at"],
        schema="core",
    )


def _create_settings() -> None:
    _table(
        "settings",
        sa.Column("key", sa.String(50), nullable=False),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        _primary_key("settings", "key"),
    )
    _table(
        "setting_history",
        _id(),
        _timestamp(),
        sa.Column("setting_key", sa.String(50), nullable=False),
        sa.Column("new_value", postgresql.JSONB(), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        _primary_key("setting_history"),
        _references("setting_history", "setting_key", "settings", "key"),
        _references("setting_history", "actor_id", "users"),
    )
    op.create_index(
        "ix_setting_history_setting_key_created_at",
        "setting_history",
        ["setting_key", "created_at"],
        schema="core",
    )


def downgrade() -> None:
    for name in (
        "setting_history",
        "settings",
        "promotions",
        "product_images",
        "product_variants",
        "products",
        "size_charts",
        "categories",
    ):
        op.drop_table(name, schema="core")
    op.execute("DROP EXTENSION IF EXISTS unaccent")
