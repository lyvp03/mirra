"""Create ai.ai_cost_records (B4).

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-29

`cost_usd` is nullable (ADR 0010). `tryon_job_id` and `webcam_session_id` get their foreign keys
with the migrations that create those tables.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FEATURES = (
    "'CHAT', 'GUARDRAIL', 'TRYON_IMAGE', 'TRYON_VIDEO', 'WEBCAM', 'PRODUCT_DRAFT', 'EMBEDDING'"
)


def upgrade() -> None:
    op.create_table(
        "ai_cost_records",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("feature", sa.String(20), nullable=False),
        sa.Column("provider", sa.String(50), nullable=False),
        sa.Column("units", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(10, 4), nullable=True),
        sa.Column("conversation_id", sa.Uuid(), nullable=True),
        sa.Column("tryon_job_id", sa.Uuid(), nullable=True),
        sa.Column("webcam_session_id", sa.Uuid(), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_cost_records")),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["ai.conversations.id"],
            ondelete="SET NULL",
            name=op.f("fk_ai_cost_records_conversation_id_conversations"),
        ),
        sa.CheckConstraint(f"feature IN ({FEATURES})", name=op.f("ck_ai_cost_records_feature")),
        sa.CheckConstraint("units >= 0", name=op.f("ck_ai_cost_records_units")),
        sa.CheckConstraint("cost_usd >= 0", name=op.f("ck_ai_cost_records_cost_usd")),
        sa.CheckConstraint(
            "num_nonnulls(conversation_id, tryon_job_id, webcam_session_id) <= 1",
            name=op.f("ck_ai_cost_records_one_link"),
        ),
        schema="ai",
    )
    op.create_index(
        op.f("ix_ai_cost_records_created_at"), "ai_cost_records", ["created_at"], schema="ai"
    )


def downgrade() -> None:
    op.drop_table("ai_cost_records", schema="ai")
