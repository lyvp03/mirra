"""Add ai.conversations.support_code (ADR 0046).

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-24

An addition to B4 5-6: a code made when the customer asks to contact the shop, with which Staff
read that one conversation. Existing conversations get none (NULL); nothing to backfill.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Kept here, not imported: a migration must not change when the code moves on.
_CODE_PATTERN = r"^[0-9A-HJKMNP-TV-Z]{8}$"


def upgrade() -> None:
    op.add_column(
        "conversations", sa.Column("support_code", sa.String(8), nullable=True), schema="ai"
    )
    op.create_unique_constraint(
        op.f("uq_conversations_support_code"), "conversations", ["support_code"], schema="ai"
    )
    op.create_check_constraint(
        op.f("ck_conversations_support_code"),
        "conversations",
        f"support_code ~ '{_CODE_PATTERN}'",
        schema="ai",
    )


def downgrade() -> None:
    op.drop_column("conversations", "support_code", schema="ai")
