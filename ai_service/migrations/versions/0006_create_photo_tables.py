"""Create ai.photo_consents and ai.user_photos (B4).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-29

`photo_consents` has no `created_at`: it would repeat `accepted_at` (B4).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _id() -> sa.Column:
    return sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _timestamp(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    op.create_table(
        "photo_consents",
        _id(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("terms_version", sa.String(20), nullable=False),
        _timestamp("accepted_at"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_photo_consents")),
        sa.UniqueConstraint(
            "user_id", "terms_version", name=op.f("uq_photo_consents_user_id_terms_version")
        ),
        schema="ai",
    )
    op.create_table(
        "user_photos",
        _id(),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("object_key", sa.String(255), nullable=False),
        sa.Column("sha256", sa.CHAR(64), nullable=False),
        _timestamp("created_at"),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_user_photos")),
        schema="ai",
    )
    live = sa.text("deleted_at IS NULL")
    for column in ("user_id", "created_at"):
        op.create_index(
            f"ix_user_photos_{column}_live",
            "user_photos",
            [column],
            schema="ai",
            postgresql_where=live,
        )


def downgrade() -> None:
    op.drop_table("user_photos", schema="ai")
    op.drop_table("photo_consents", schema="ai")
