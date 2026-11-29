"""Create ai.search_documents (B4 search-documents, 8-1).

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-28

The vector dimension is hardcoded on purpose: migrations are frozen and never import app constants.
tests/integration/test_search_documents.py checks it equals
models.search_document.EMBEDDING_DIMENSIONS.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DIMENSIONS = 1024  # docs/plans/knowledge.md D1


def upgrade() -> None:
    op.create_table(
        "search_documents",
        sa.Column("source_type", sa.String(10), nullable=False),
        sa.Column("source_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", VECTOR(DIMENSIONS), nullable=False),
        sa.Column("visible", sa.Boolean(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("source_type", "source_id", name=op.f("pk_search_documents")),
        sa.CheckConstraint(
            "source_type IN ('PRODUCT', 'FAQ')", name=op.f("ck_search_documents_source_type")
        ),
        schema="ai",
    )
    # Defaults m=16, ef_construction=64 (pgvector).
    op.create_index(
        op.f("ix_search_documents_embedding"),
        "search_documents",
        ["embedding"],
        schema="ai",
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    op.drop_table("search_documents", schema="ai")
