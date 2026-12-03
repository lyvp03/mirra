"""Create the ordering tables (B4 4.11-4.15): orders, order_items, order_status_history, payments,
inventory_ledger; their indexes (B4 8-1) and the sequence behind the order code (plan C5 rule 7).

Lines and history go with their order; every other foreign key restricts (B4 8-2: orders,
payments and the ledger are never hard-deleted). Status, reason and method lists are varchar +
CHECK (B4 1-2).

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ORDER_STATUSES = (
    "('AWAITING_PAYMENT', 'AWAITING_CONFIRMATION', 'CONFIRMED', 'SHIPPING', "
    "'DELIVERED', 'DELIVERY_FAILED', 'RETURNED', 'CANCELLED')"
)
LEDGER_REASONS = "('RECEIVE', 'ADJUST', 'ORDER_PLACED', 'ORDER_CANCELLED', 'RETURNED')"
ORDER_CODE_SEQUENCE = sa.Sequence("order_code_seq", schema="core")


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _timestamp(name: str = "created_at") -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def _table(name: str, *items: sa.schema.SchemaItem) -> None:
    op.create_table(name, *items, schema="core")


def _primary_key(table: str, *columns: str) -> sa.PrimaryKeyConstraint:
    return sa.PrimaryKeyConstraint(*(columns or ("id",)), name=op.f(f"pk_{table}"))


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


def _of_order(table: str) -> sa.ForeignKeyConstraint:
    return _references(table, "order_id", "orders", ondelete="CASCADE")


def _index(table: str, *columns: str) -> None:
    op.create_index(f"ix_{table}_{'_'.join(columns)}", table, list(columns), schema="core")


def upgrade() -> None:
    op.execute(sa.schema.CreateSequence(ORDER_CODE_SEQUENCE))
    _create_orders()
    _create_order_children()
    _create_payments()
    _create_inventory_ledger()


def _create_orders() -> None:
    _table(
        "orders",
        _id(),
        _timestamp(),
        sa.Column("code", sa.String(12), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("guest_email", sa.String(255), nullable=True),
        sa.Column("guest_token_hash", sa.CHAR(64), nullable=True),
        sa.Column("receiver_name", sa.String(100), nullable=False),
        sa.Column("receiver_phone", sa.String(15), nullable=False),
        sa.Column("ward_code", sa.String(10), nullable=False),
        sa.Column("street", sa.String(255), nullable=False),
        sa.Column("shipping_fee", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(25), nullable=False),
        sa.Column("tracking_no", sa.String(50), nullable=True),
        _timestamp("updated_at"),
        _primary_key("orders"),
        _unique("orders", "code"),
        _references("orders", "user_id", "users"),
        _references("orders", "ward_code", "wards", "code"),
        _check("orders", "shipping_fee", "shipping_fee >= 0"),
        _check("orders", "status", f"status IN {ORDER_STATUSES}"),
        _check(
            "orders",
            "owner",
            "user_id IS NOT NULL OR (guest_email IS NOT NULL AND guest_token_hash IS NOT NULL)",
        ),
    )
    op.create_index(
        "ix_orders_user_id_created_at",
        "orders",
        ["user_id", sa.text("created_at DESC")],
        schema="core",
    )
    _index("orders", "status", "created_at")


def _create_order_children() -> None:
    _table(
        "order_items",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("variant_id", sa.Uuid(), nullable=False),
        sa.Column("product_name", sa.String(200), nullable=False),
        sa.Column("color", sa.String(50), nullable=False),
        sa.Column("size", sa.String(10), nullable=False),
        sa.Column("unit_price", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.SmallInteger(), nullable=False),
        _primary_key("order_items", "order_id", "variant_id"),
        _of_order("order_items"),
        _references("order_items", "variant_id", "product_variants"),
        _check("order_items", "unit_price", "unit_price > 0"),
        _check("order_items", "quantity", "quantity BETWEEN 1 AND 10"),
    )
    _index("order_items", "variant_id")
    _table(
        "order_status_history",
        _id(),
        _timestamp(),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(25), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("note", sa.String(255), nullable=True),
        _primary_key("order_status_history"),
        _of_order("order_status_history"),
        _references("order_status_history", "actor_id", "users"),
        _check("order_status_history", "status", f"status IN {ORDER_STATUSES}"),
    )
    _index("order_status_history", "order_id", "created_at")


def _create_payments() -> None:
    _table(
        "payments",
        _id(),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("amount", sa.Integer(), nullable=False),
        sa.Column("gateway_ref", sa.String(100), nullable=True),
        sa.Column("txn_id", sa.String(100), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("refund_txn_ref", sa.String(100), nullable=True),
        sa.Column("refunded_at", sa.DateTime(timezone=True), nullable=True),
        _primary_key("payments"),
        _unique("payments", "order_id"),
        _unique("payments", "txn_id"),
        _references("payments", "order_id", "orders"),
        _check("payments", "method", "method IN ('COD', 'VIETQR')"),
        _check("payments", "status", "status IN ('UNPAID', 'PAID', 'REFUND_REQUIRED', 'REFUNDED')"),
        _check("payments", "amount", "amount > 0"),
    )


def _create_inventory_ledger() -> None:
    _table(
        "inventory_ledger",
        _id(),
        _timestamp(),
        sa.Column("variant_id", sa.Uuid(), nullable=False),
        sa.Column("delta", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(20), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=True),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("note", sa.String(255), nullable=True),
        _primary_key("inventory_ledger"),
        _references("inventory_ledger", "variant_id", "product_variants"),
        _references("inventory_ledger", "order_id", "orders"),
        _references("inventory_ledger", "actor_id", "users"),
        _check("inventory_ledger", "delta", "delta <> 0"),
        _check("inventory_ledger", "reason", f"reason IN {LEDGER_REASONS}"),
    )
    _index("inventory_ledger", "variant_id", "created_at")


def downgrade() -> None:
    for name in ("inventory_ledger", "payments", "order_status_history", "order_items", "orders"):
        op.drop_table(name, schema="core")
    op.execute(sa.schema.DropSequence(ORDER_CODE_SEQUENCE))
