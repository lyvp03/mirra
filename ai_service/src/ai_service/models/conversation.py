"""ai.conversations, ai.chat_messages, ai.pending_actions (B4).

conversations.id is also the LangGraph thread_id. user_id is a logical reference to core users
(no FK: other schema). A conversation is closed when it has been idle for
`chat_conversation_idle_days`; that is computed, there is no status column.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from ai_service.domain.support import CODE_PATTERN
from ai_service.models.base import Base

GUARDRAIL_FLAGS = (
    "INPUT_TOO_LONG",
    "INPUT_INJECTION",
    "INPUT_ABUSE",
    "OUTPUT_UNVERIFIED_PRICE",
    "OUTPUT_UNVERIFIED_STOCK",
    "OUTPUT_PROMPT_LEAK",
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint(_in("actor_role", ("GUEST", "CUSTOMER", "STAFF", "ADMIN")), "actor_role"),
        CheckConstraint("user_id IS NOT NULL OR guest_session_id IS NOT NULL", "owner"),
        CheckConstraint(f"support_code ~ '{CODE_PATTERN}'", "support_code"),
        Index("ix_conversations_user_id_created_at", "user_id", text("created_at DESC")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID | None]
    guest_session_id: Mapped[str | None] = mapped_column(String(64))
    actor_role: Mapped[str] = mapped_column(String(10))
    # Made only when the owner asks for it (ADR 0046); giving it to the shop lets Staff read this
    # one conversation. Unique, so a code finds one conversation.
    support_code: Mapped[str | None] = mapped_column(String(8), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        CheckConstraint(_in("role", ("USER", "ASSISTANT")), "role"),
        CheckConstraint(_in("guardrail_flag", GUARDRAIL_FLAGS), "guardrail_flag"),
        Index("ix_chat_messages_conversation_id_created_at", "conversation_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai.conversations.id", ondelete="CASCADE")
    )
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str] = mapped_column(Text)
    trace_id: Mapped[str | None] = mapped_column(String(64))
    guardrail_flag: Mapped[str | None] = mapped_column(String(30))
    cards: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PendingAction(Base):
    """A write tool call waiting for the user's decision (UC16, used from P2).

    id = uuid5(conversation_id, tool_call_id) = the interrupt's action_id (plan D5).
    """

    __tablename__ = "pending_actions"
    __table_args__ = (
        CheckConstraint(_in("status", ("PENDING", "CONFIRMED", "REJECTED", "EXPIRED")), "status"),
        # At most one open action per conversation (B7 2-6: a new message supersedes it).
        Index(
            "ix_pending_actions_one_pending",
            "conversation_id",
            unique=True,
            postgresql_where=text("status = 'PENDING'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai.conversations.id", ondelete="CASCADE")
    )
    tool_name: Mapped[str] = mapped_column(String(50))
    args: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(10))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
