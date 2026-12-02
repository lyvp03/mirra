"""Create core.addresses (B4 4.4, 8-1; UC04.2, UC04.3).

At most one default per user (a partial unique index); at most 5 addresses, checked by the
service.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "addresses",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("receiver_name", sa.String(100), nullable=False),
        sa.Column("phone", sa.String(15), nullable=False),
        sa.Column("ward_code", sa.String(10), nullable=False),
        sa.Column("street", sa.String(255), nullable=False),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_addresses")),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["core.users.id"],
            name=op.f("fk_addresses_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["ward_code"], ["core.wards.code"], name=op.f("fk_addresses_ward_code_wards")
        ),
        schema="core",
    )
    op.create_index(op.f("ix_addresses_user_id"), "addresses", ["user_id"], schema="core")
    op.create_index(
        op.f("uq_addresses_user_id_default"),
        "addresses",
        ["user_id"],
        unique=True,
        schema="core",
        postgresql_where=sa.text("is_default"),
    )


def downgrade() -> None:
    op.drop_table("addresses", schema="core")
