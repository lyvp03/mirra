"""Settings tables (B4 4.18): the current value per key and every value it has had."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from core_api.models.base import Base


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB)


class SettingHistory(Base):
    __tablename__ = "setting_history"
    __table_args__ = (
        Index("ix_setting_history_setting_key_created_at", "setting_key", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    setting_key: Mapped[str] = mapped_column(ForeignKey("core.settings.key"))
    new_value: Mapped[Any] = mapped_column(JSONB)  # the old value is the row before
    actor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("core.users.id"))  # None: seed
