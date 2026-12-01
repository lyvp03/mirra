"""Catalog tables (B4 4.5-4.9). Indexes of B4 8-1; children go with their product (B4 8-2)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core_api.models.base import Base


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))


def _timestamp() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _of_product() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("core.products.id", ondelete="CASCADE"))


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        CheckConstraint("slot IN ('TOP', 'BOTTOM', 'ONE_PIECE', 'OTHER', 'ACCESSORY')", "slot"),
    )

    id: Mapped[uuid.UUID] = _id()
    created_at: Mapped[datetime] = _timestamp()
    name: Mapped[str] = mapped_column(String(100))
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    slot: Mapped[str] = mapped_column(String(10))


class SizeChart(Base):
    __tablename__ = "size_charts"

    id: Mapped[uuid.UUID] = _id()
    created_at: Mapped[datetime] = _timestamp()
    name: Mapped[str] = mapped_column(String(100))
    measurements: Mapped[dict[str, Any]] = mapped_column(JSONB)  # shown as a whole


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("price > 0", "price"),
        CheckConstraint("status IN ('HIDDEN', 'PUBLISHED')", "status"),
        CheckConstraint("status = 'HIDDEN' OR price IS NOT NULL", "published_has_price"),
        Index("ix_products_category_id_status", "category_id", "status"),
    )

    id: Mapped[uuid.UUID] = _id()
    created_at: Mapped[datetime] = _timestamp()
    category_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("core.categories.id"))
    size_chart_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.size_charts.id"))
    name: Mapped[str] = mapped_column(String(200))  # English trade name
    name_vi: Mapped[str | None] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(220), unique=True)
    description: Mapped[str] = mapped_column(Text)
    material: Mapped[str | None] = mapped_column(String(200))
    price: Mapped[int | None]  # before promotions; empty until an Admin sets it
    status: Mapped[str] = mapped_column(String(10), server_default="HIDDEN")
    try_on_enabled: Mapped[bool] = mapped_column(server_default=text("false"))
    ai_generated: Mapped[bool] = mapped_column(server_default=text("false"))
    updated_at: Mapped[datetime] = _timestamp()

    # Loaded on request only: queries name what they need, so none runs by surprise.
    category: Mapped[Category] = relationship(lazy="raise")
    size_chart: Mapped[SizeChart | None] = relationship(lazy="raise")
    variants: Mapped[list[ProductVariant]] = relationship(
        lazy="raise", cascade="all, delete-orphan", passive_deletes=True
    )
    images: Mapped[list[ProductImage]] = relationship(
        lazy="raise", cascade="all, delete-orphan", passive_deletes=True
    )


class ProductVariant(Base):
    __tablename__ = "product_variants"
    __table_args__ = (
        UniqueConstraint("product_id", "color", "size"),
        CheckConstraint("color_hex ~ '^#[0-9a-f]{6}$'", "color_hex"),
        CheckConstraint("weight_gram > 0", "weight_gram"),
        CheckConstraint("stock >= 0", "stock"),
    )

    id: Mapped[uuid.UUID] = _id()
    product_id: Mapped[uuid.UUID] = _of_product()
    sku: Mapped[str] = mapped_column(String(50), unique=True)
    color: Mapped[str] = mapped_column(String(50))
    color_hex: Mapped[str | None] = mapped_column(String(7))
    size: Mapped[str] = mapped_column(String(10))
    weight_gram: Mapped[int]
    stock: Mapped[int]  # sellable units


class ProductImage(Base):
    __tablename__ = "product_images"
    __table_args__ = (
        CheckConstraint("kind IN ('MODEL', 'FLAT_LAY')", "kind"),
        Index("ix_product_images_product_id_position", "product_id", "position"),
    )

    id: Mapped[uuid.UUID] = _id()
    created_at: Mapped[datetime] = _timestamp()
    product_id: Mapped[uuid.UUID] = _of_product()
    color: Mapped[str | None] = mapped_column(String(50))  # empty: every colour
    kind: Mapped[str] = mapped_column(String(10))
    object_key: Mapped[str] = mapped_column(String(255))  # in bucket `products`
    position: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))


class Promotion(Base):
    __tablename__ = "promotions"
    __table_args__ = (
        CheckConstraint("sale_price > 0", "sale_price"),
        CheckConstraint("starts_at < ends_at", "window"),
        Index("ix_promotions_product_id_starts_at", "product_id", "starts_at"),
    )

    id: Mapped[uuid.UUID] = _id()
    created_at: Mapped[datetime] = _timestamp()
    product_id: Mapped[uuid.UUID] = _of_product()
    sale_price: Mapped[int]  # below the base price: checked by the application
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
