"""ai.outfit_suggestions (B4): what `suggest_outfit` proposed, to redraw its card."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ai_service.models.base import Base


class OutfitSuggestion(Base):
    __tablename__ = "outfit_suggestions"
    __table_args__ = (Index("ix_outfit_suggestions_conversation_id", "conversation_id"),)

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai.conversations.id", ondelete="CASCADE")
    )
    anchor_variant_id: Mapped[uuid.UUID | None]
    # [{index, reason, items: [{variant_id, product_slug, name, color, price, image_url}]}]
    sets: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
