"""core.reviews (B4 4.16; UC11): one review per order line. The author is the order's owner."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    SmallInteger,
    Text,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from core_api.models.base import Base


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["order_id", "variant_id"],
            ["core.order_items.order_id", "core.order_items.variant_id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("rating BETWEEN 1 AND 5", "rating"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    variant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    rating: Mapped[int] = mapped_column(SmallInteger)
    content: Mapped[str | None] = mapped_column(Text)
    hidden: Mapped[bool] = mapped_column(Boolean, server_default=false())  # by Staff (UC11.2)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
