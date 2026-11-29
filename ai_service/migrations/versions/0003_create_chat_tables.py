"""Create ai.conversations, ai.chat_messages, ai.pending_actions (B4).

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-28

Indexes beyond B4 (docs/plans/assistant.md section 3): chat_messages (conversation_id, created_at)
for history and limit counting, and a partial unique index allowing one PENDING action per
conversation. LangGraph checkpoint tables are not created here (library-managed, plan D2).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

GUARDRAIL_FLAGS = (
    "'INPUT_TOO_LONG', 'INPUT_INJECTION', 'INPUT_ABUSE', "
    "'OUTPUT_UNVERIFIED_PRICE', 'OUTPUT_UNVERIFIED_STOCK', 'OUTPUT_PROMPT_LEAK'"
)


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def _conversation_fk(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["conversation_id"],
        ["ai.conversations.id"],
        ondelete="CASCADE",
        name=op.f(f"fk_{table}_conversation_id_conversations"),
    )


def upgrade() -> None:
    op.create_table(
        "conversations",
        _id(),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("guest_session_id", sa.String(64), nullable=True),
        sa.Column("actor_role", sa.String(10), nullable=False),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_conversations")),
        sa.CheckConstraint(
            "actor_role IN ('GUEST', 'CUSTOMER', 'STAFF', 'ADMIN')",
            name=op.f("ck_conversations_actor_role"),
        ),
        sa.CheckConstraint(
            "user_id IS NOT NULL OR guest_session_id IS NOT NULL",
            name=op.f("ck_conversations_owner"),
        ),
        schema="ai",
    )
    op.create_index(
        op.f("ix_conversations_user_id_created_at"),
        "conversations",
        ["user_id", sa.text("created_at DESC")],
        schema="ai",
    )

    op.create_table(
        "chat_messages",
        _id(),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("trace_id", sa.String(64), nullable=True),
        sa.Column("guardrail_flag", sa.String(30), nullable=True),
        sa.Column("cards", JSONB(), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_messages")),
        _conversation_fk("chat_messages"),
        sa.CheckConstraint("role IN ('USER', 'ASSISTANT')", name=op.f("ck_chat_messages_role")),
        sa.CheckConstraint(
            f"guardrail_flag IN ({GUARDRAIL_FLAGS})", name=op.f("ck_chat_messages_guardrail_flag")
        ),
        schema="ai",
    )
    op.create_index(
        op.f("ix_chat_messages_conversation_id_created_at"),
        "chat_messages",
        ["conversation_id", "created_at"],
        schema="ai",
    )

    op.create_table(
        "pending_actions",
        sa.Column("id", sa.Uuid(), nullable=False),  # uuid5(conversation_id, tool_call_id)
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("tool_name", sa.String(50), nullable=False),
        sa.Column("args", JSONB(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_pending_actions")),
        _conversation_fk("pending_actions"),
        sa.CheckConstraint(
            "status IN ('PENDING', 'CONFIRMED', 'REJECTED', 'EXPIRED')",
            name=op.f("ck_pending_actions_status"),
        ),
        schema="ai",
    )
    op.create_index(
        op.f("ix_pending_actions_one_pending"),
        "pending_actions",
        ["conversation_id"],
        unique=True,
        schema="ai",
        postgresql_where=sa.text("status = 'PENDING'"),
    )


def downgrade() -> None:
    op.drop_table("pending_actions", schema="ai")
    op.drop_table("chat_messages", schema="ai")
    op.drop_table("conversations", schema="ai")
