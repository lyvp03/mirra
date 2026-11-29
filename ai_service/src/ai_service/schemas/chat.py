"""Chat DTOs (B5 4-1, 5-2)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from ai_service.domain.chat import MessageRole, PageContext

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class ChatContext(BaseModel):
    product_slug: str | None = Field(None, pattern=SLUG_PATTERN, max_length=200)


class ConversationOut(BaseModel):
    id: UUID
    created_at: datetime
    page_context: PageContext | None = None  # filled when the conversation is created


class MessageOut(BaseModel):
    id: UUID
    role: MessageRole
    content: str
    cards: list[dict[str, Any]] | None
    created_at: datetime
