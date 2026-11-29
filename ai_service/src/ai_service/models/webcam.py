"""ai.webcam_sessions (B4): one realtime try-on session."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Index, SmallInteger, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ai_service.models.base import Base


class WebcamSession(Base):
    __tablename__ = "webcam_sessions"
    __table_args__ = (
        CheckConstraint("max_seconds > 0", "max_seconds"),
        CheckConstraint("used_seconds BETWEEN 0 AND max_seconds", "used_seconds"),
        CheckConstraint("status IN ('OPEN', 'CLOSED', 'EXPIRED')", "status"),
        Index("ix_webcam_sessions_user_id_started_at", "user_id", "started_at"),
        Index(
            "ix_webcam_sessions_started_at_open",
            "started_at",
            postgresql_where=text("status = 'OPEN'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user_id: Mapped[uuid.UUID]
    # {"variant_ids": [...], "reference_urls": [...]}: what was tried on, read as a whole.
    target: Mapped[dict[str, Any]] = mapped_column(JSONB)
    provider_session_ref: Mapped[str | None] = mapped_column(String(100))
    max_seconds: Mapped[int] = mapped_column(SmallInteger)
    used_seconds: Mapped[int | None] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(String(10))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
