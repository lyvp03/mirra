"""ai.ai_cost_records (B4): one row per use of a paid AI provider."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ai_service.models.base import Base

FEATURES = (
    "CHAT", "GUARDRAIL", "TRYON_IMAGE", "TRYON_VIDEO", "WEBCAM", "PRODUCT_DRAFT", "EMBEDDING"
)  # fmt: skip


class AICostRecord(Base):
    __tablename__ = "ai_cost_records"
    __table_args__ = (
        CheckConstraint("feature IN ({})".format(", ".join(f"'{f}'" for f in FEATURES)), "feature"),
        CheckConstraint("units >= 0", "units"),
        CheckConstraint("cost_usd >= 0", "cost_usd"),
        CheckConstraint(
            "num_nonnulls(conversation_id, tryon_job_id, webcam_session_id) <= 1", "one_link"
        ),
        Index("ix_ai_cost_records_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    feature: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(50))
    units: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(10, 4))  # ADR 0010
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ai.conversations.id", ondelete="SET NULL")
    )
    tryon_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ai.tryon_jobs.id", ondelete="SET NULL")
    )
    webcam_session_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("ai.webcam_sessions.id", ondelete="SET NULL")
    )
