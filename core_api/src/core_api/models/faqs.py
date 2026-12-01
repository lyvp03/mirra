"""core.faqs (B4 4.17): questions and policy pages. No `created_at`."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column

from core_api.models.base import Base


class Faq(Base):
    __tablename__ = "faqs"
    __table_args__ = (CheckConstraint("kind IN ('FAQ', 'POLICY')", "kind"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    question: Mapped[str] = mapped_column(String(300))  # the title of a policy
    answer: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(10))
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
