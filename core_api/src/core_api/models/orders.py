"""Ordering tables (B4 4.11-4.15): orders, their lines and status history, payments and the
inventory ledger. Indexes of B4 8-1. Lines and history go with their order; nothing else is
deleted (B4 8-2). `core.order_code_seq` numbers the order codes (plan C5 rule 7)."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CHAR,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Sequence,
    SmallInteger,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from core_api.models.base import Base

ORDER_STATUSES = (
    "('AWAITING_PAYMENT', 'AWAITING_CONFIRMATION', 'CONFIRMED', 'SHIPPING', "
    "'DELIVERED', 'DELIVERY_FAILED', 'RETURNED', 'CANCELLED')"
)
LEDGER_REASONS = "('RECEIVE', 'ADJUST', 'ORDER_PLACED', 'ORDER_CANCELLED', 'RETURNED')"

# `OrderRepository.next_sequence` reads it; `OrderCodeGenerator` formats the number.
order_code_seq = Sequence("order_code_seq", schema="core", metadata=Base.metadata)


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))


def _timestamp() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _of_order() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("core.orders.id", ondelete="CASCADE"))


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("shipping_fee >= 0", "shipping_fee"),
        CheckConstraint(f"status IN {ORDER_STATUSES}", "status"),
        # A Customer's order or a guest's e-mail and tracking token (B4 4.11).
        CheckConstraint(
            "user_id IS NOT NULL OR (guest_email IS NOT NULL AND guest_token_hash IS NOT NULL)",
            "owner",
        ),
        Index("ix_orders_status_created_at", "status", "created_at"),
    )

    id: Mapped[uuid.UUID] = _id()
    created_at: Mapped[datetime] = _timestamp()
    code: Mapped[str] = mapped_column(String(12), unique=True)  # 10 digits (B5 8-2)
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.users.id"))
    guest_email: Mapped[str | None] = mapped_column(String(255))
    guest_token_hash: Mapped[str | None] = mapped_column(CHAR(64))  # SHA-256, never the token
    receiver_name: Mapped[str] = mapped_column(String(100))
    receiver_phone: Mapped[str] = mapped_column(String(15))
    ward_code: Mapped[str] = mapped_column(String(10), ForeignKey("core.wards.code"))
    street: Mapped[str] = mapped_column(String(255))
    shipping_fee: Mapped[int]  # as quoted when placed
    status: Mapped[str] = mapped_column(String(25))
    tracking_no: Mapped[str | None] = mapped_column(String(50))  # UC20.3
    updated_at: Mapped[datetime] = _timestamp()


# Order history of a Customer, newest first (B4 8-1).
Index("ix_orders_user_id_created_at", Order.user_id, Order.created_at.desc())


class OrderItem(Base):
    """A line as it was bought: name, variant and price are snapshots (B4 6-2)."""

    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("unit_price > 0", "unit_price"),
        CheckConstraint("quantity BETWEEN 1 AND 10", "quantity"),
        Index("ix_order_items_variant_id", "variant_id"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.orders.id", ondelete="CASCADE"), primary_key=True
    )
    variant_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("core.product_variants.id"), primary_key=True
    )
    product_name: Mapped[str] = mapped_column(String(200))
    color: Mapped[str] = mapped_column(String(50))
    size: Mapped[str] = mapped_column(String(10))
    unit_price: Mapped[int]  # effective price when placed, promotions included
    quantity: Mapped[int] = mapped_column(SmallInteger)


class OrderStatusHistory(Base):
    """One row per transition; the previous status is the row before (B4 4.13)."""

    __tablename__ = "order_status_history"
    __table_args__ = (
        CheckConstraint(f"status IN {ORDER_STATUSES}", "status"),
        Index("ix_order_status_history_order_id_created_at", "order_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = _id()
    created_at: Mapped[datetime] = _timestamp()
    order_id: Mapped[uuid.UUID] = _of_order()
    status: Mapped[str] = mapped_column(String(25))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("core.users.id")
    )  # None: system or guest
    note: Mapped[str | None] = mapped_column(String(255))  # cancel or delivery-failed reason


class Payment(Base):
    """One per order, created with it, so no `created_at` (B4 4.14)."""

    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("method IN ('COD', 'VIETQR')", "method"),
        CheckConstraint("status IN ('UNPAID', 'PAID', 'REFUND_REQUIRED', 'REFUNDED')", "status"),
        CheckConstraint("amount > 0", "amount"),
    )

    id: Mapped[uuid.UUID] = _id()
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core.orders.id"), unique=True)
    method: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20))
    amount: Mapped[int]  # what the gateway is told to collect (B4 6-2)
    gateway_ref: Mapped[str | None] = mapped_column(String(100))  # payOS payment link
    txn_id: Mapped[str | None] = mapped_column(
        String(100), unique=True
    )  # blocks a repeated webhook
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    refund_txn_ref: Mapped[str | None] = mapped_column(String(100))  # UC23.2
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InventoryLedger(Base):
    """Every change of a variant's stock (B4 4.15); `StockPolicy` writes the drafts."""

    __tablename__ = "inventory_ledger"
    __table_args__ = (
        CheckConstraint("delta <> 0", "delta"),
        CheckConstraint(f"reason IN {LEDGER_REASONS}", "reason"),
        Index("ix_inventory_ledger_variant_id_created_at", "variant_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = _id()
    created_at: Mapped[datetime] = _timestamp()
    variant_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core.product_variants.id"))
    delta: Mapped[int]  # negative: out
    reason: Mapped[str] = mapped_column(String(20))
    order_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.orders.id"))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.users.id"))
    note: Mapped[str | None] = mapped_column(String(255))
