"""Create ai.webcam_sessions and link jobs and cost records to it (B4).

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_LINKS = (("tryon_jobs", None), ("ai_cost_records", "SET NULL"))


def _fk(table: str) -> str:
    return op.f(f"fk_{table}_webcam_session_id_webcam_sessions")


def upgrade() -> None:
    op.create_table(
        "webcam_sessions",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("target", JSONB(), nullable=False),
        sa.Column("provider_session_ref", sa.String(100), nullable=True),
        sa.Column("max_seconds", sa.SmallInteger(), nullable=False),
        sa.Column("used_seconds", sa.SmallInteger(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column(
            "started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_webcam_sessions")),
        sa.CheckConstraint("max_seconds > 0", name=op.f("ck_webcam_sessions_max_seconds")),
        sa.CheckConstraint(
            "used_seconds BETWEEN 0 AND max_seconds", name=op.f("ck_webcam_sessions_used_seconds")
        ),
        sa.CheckConstraint(
            "status IN ('OPEN', 'CLOSED', 'EXPIRED')", name=op.f("ck_webcam_sessions_status")
        ),
        schema="ai",
    )
    op.create_index(
        "ix_webcam_sessions_user_id_started_at",
        "webcam_sessions",
        ["user_id", "started_at"],
        schema="ai",
    )
    op.create_index(
        "ix_webcam_sessions_started_at_open",
        "webcam_sessions",
        ["started_at"],
        schema="ai",
        postgresql_where=sa.text("status = 'OPEN'"),
    )
    for table, ondelete in _LINKS:
        op.create_foreign_key(
            _fk(table),
            table,
            "webcam_sessions",
            ["webcam_session_id"],
            ["id"],
            source_schema="ai",
            referent_schema="ai",
            ondelete=ondelete,
        )


def downgrade() -> None:
    for table, _ in _LINKS:
        op.drop_constraint(_fk(table), table, schema="ai", type_="foreignkey")
    op.drop_table("webcam_sessions", schema="ai")
