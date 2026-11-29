"""Create ai.tryon_jobs and ai.tryon_job_items; link cost records to jobs (B4).

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-29

`webcam_session_id` gets its foreign key with the migration that creates webcam_sessions.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KINDS = "'IMAGE', 'VIDEO', 'SET_IMAGE', 'WEBCAM_SNAPSHOT'"
STATUSES = "'PENDING', 'PROCESSING', 'COMPLETED', 'FAILED'"
# Exactly the source column of its kind (B4).
SOURCE = (
    "(kind IN ('IMAGE', 'SET_IMAGE') AND photo_id IS NOT NULL "
    "AND source_job_id IS NULL AND webcam_session_id IS NULL) OR "
    "(kind = 'VIDEO' AND source_job_id IS NOT NULL "
    "AND photo_id IS NULL AND webcam_session_id IS NULL) OR "
    "(kind = 'WEBCAM_SNAPSHOT' AND webcam_session_id IS NOT NULL "
    "AND photo_id IS NULL AND source_job_id IS NULL)"
)


def upgrade() -> None:
    op.create_table(
        "tryon_jobs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("status", sa.String(15), nullable=False),
        sa.Column("photo_id", sa.Uuid(), nullable=True),
        sa.Column("source_job_id", sa.Uuid(), nullable=True),
        sa.Column("webcam_session_id", sa.Uuid(), nullable=True),
        sa.Column("provider_ref", sa.String(100), nullable=True),
        sa.Column("result_key", sa.String(255), nullable=True),
        sa.Column("error", sa.String(255), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("media_deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tryon_jobs")),
        sa.UniqueConstraint("provider_ref", name=op.f("uq_tryon_jobs_provider_ref")),
        sa.ForeignKeyConstraint(
            ["photo_id"], ["ai.user_photos.id"], name=op.f("fk_tryon_jobs_photo_id_user_photos")
        ),
        sa.ForeignKeyConstraint(
            ["source_job_id"],
            ["ai.tryon_jobs.id"],
            name=op.f("fk_tryon_jobs_source_job_id_tryon_jobs"),
        ),
        sa.CheckConstraint(f"kind IN ({KINDS})", name=op.f("ck_tryon_jobs_kind")),
        sa.CheckConstraint(f"status IN ({STATUSES})", name=op.f("ck_tryon_jobs_status")),
        sa.CheckConstraint(SOURCE, name=op.f("ck_tryon_jobs_source")),
        schema="ai",
    )
    op.create_index(
        "ix_tryon_jobs_user_id_created_at",
        "tryon_jobs",
        ["user_id", sa.text("created_at DESC")],
        schema="ai",
    )
    op.create_index("ix_tryon_jobs_photo_id", "tryon_jobs", ["photo_id"], schema="ai")
    op.create_table(
        "tryon_job_items",
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("variant_id", sa.Uuid(), nullable=False),
        sa.PrimaryKeyConstraint("job_id", "variant_id", name=op.f("pk_tryon_job_items")),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["ai.tryon_jobs.id"],
            ondelete="CASCADE",
            name=op.f("fk_tryon_job_items_job_id_tryon_jobs"),
        ),
        schema="ai",
    )
    op.create_foreign_key(
        op.f("fk_ai_cost_records_tryon_job_id_tryon_jobs"),
        "ai_cost_records",
        "tryon_jobs",
        ["tryon_job_id"],
        ["id"],
        source_schema="ai",
        referent_schema="ai",
        ondelete="SET NULL",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_ai_cost_records_tryon_job_id_tryon_jobs"),
        "ai_cost_records",
        schema="ai",
        type_="foreignkey",
    )
    op.drop_table("tryon_job_items", schema="ai")
    op.drop_table("tryon_jobs", schema="ai")
