"""Create core.reviews (B4 4.16; UC11; plan C9 D11) and index auth_tokens (user_id, kind) (B4 8-1).

One review per order line: the key is the line's, and the review goes with it. Ratings are
computed when read (D15), so no column holds them. The (user_id, kind) index replaces the one on
user_id alone, which it covers.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-05
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "reviews",
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("variant_id", sa.Uuid(), nullable=False),
        sa.Column("rating", sa.SmallInteger(), nullable=False),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("hidden", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("order_id", "variant_id", name=op.f("pk_reviews")),
        sa.ForeignKeyConstraint(
            ["order_id", "variant_id"],
            ["core.order_items.order_id", "core.order_items.variant_id"],
            name=op.f("fk_reviews_order_id_order_items"),
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("rating BETWEEN 1 AND 5", name=op.f("ck_reviews_rating")),
        schema="core",
    )
    op.create_index(
        "ix_auth_tokens_user_id_kind", "auth_tokens", ["user_id", "kind"], schema="core"
    )
    op.drop_index("ix_auth_tokens_user_id", table_name="auth_tokens", schema="core")


def downgrade() -> None:
    op.create_index("ix_auth_tokens_user_id", "auth_tokens", ["user_id"], schema="core")
    op.drop_index("ix_auth_tokens_user_id_kind", table_name="auth_tokens", schema="core")
    op.drop_table("reviews", schema="core")
