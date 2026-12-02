"""Create core.provinces and core.wards (B4 4.3; plan C4 section 4).

Codes are the keys; there is no `id` or `created_at`. A ward always has a coordinate: the seed
fills a missing one from its province centre.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "provinces",
        sa.Column("code", sa.String(5), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_provinces")),
        schema="core",
    )
    op.create_table(
        "wards",
        sa.Column("code", sa.String(10), nullable=False),
        sa.Column("province_code", sa.String(5), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("lat", sa.Double(), nullable=False),
        sa.Column("lng", sa.Double(), nullable=False),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_wards")),
        sa.ForeignKeyConstraint(
            ["province_code"],
            ["core.provinces.code"],
            name=op.f("fk_wards_province_code_provinces"),
        ),
        schema="core",
    )


def downgrade() -> None:
    op.drop_table("wards", schema="core")
    op.drop_table("provinces", schema="core")
