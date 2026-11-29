"""Create ai.outfit_suggestions (B4).

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-29

The index on conversation_id is an addition to B4 8-1 (docs/plans/outfit.md 3.6).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "outfit_suggestions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("anchor_variant_id", sa.Uuid(), nullable=True),
        sa.Column("sets", JSONB(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outfit_suggestions")),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["ai.conversations.id"],
            ondelete="CASCADE",
            name=op.f("fk_outfit_suggestions_conversation_id_conversations"),
        ),
        schema="ai",
    )
    op.create_index(
        op.f("ix_outfit_suggestions_conversation_id"),
        "outfit_suggestions",
        ["conversation_id"],
        schema="ai",
    )


def downgrade() -> None:
    op.drop_table("outfit_suggestions", schema="ai")
