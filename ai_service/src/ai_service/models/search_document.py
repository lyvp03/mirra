"""ai.search_documents (B4 search-documents, 8-1): one embedded product or FAQ.

Composite key (source_type, source_id); no id and no created_at (B4). source_id is a logical
reference to core.products / core.faqs without a foreign key, because core is another schema.
No price or stock: the agent always reads them fresh from core.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import CheckConstraint, DateTime, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from ai_service.models.base import Base

# Plan D1. Migration 0002 hardcodes the same number; a test keeps them equal.
EMBEDDING_DIMENSIONS = 1024


class SearchDocument(Base):
    __tablename__ = "search_documents"
    __table_args__ = (
        CheckConstraint("source_type IN ('PRODUCT', 'FAQ')", name="source_type"),
        Index(
            "ix_search_documents_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    source_type: Mapped[str] = mapped_column(String(10), primary_key=True)
    source_id: Mapped[UUID] = mapped_column(primary_key=True)
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(VECTOR(EMBEDDING_DIMENSIONS))
    visible: Mapped[bool]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
