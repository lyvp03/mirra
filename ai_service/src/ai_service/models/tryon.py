"""Try-on tables of schema `ai` (B4): consent, the customer's photos, jobs and their items."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CHAR,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from ai_service.models.base import Base

_LIVE = text("deleted_at IS NULL")


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))


class PhotoConsent(Base):
    __tablename__ = "photo_consents"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "terms_version", name="uq_photo_consents_user_id_terms_version"
        ),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID]
    terms_version: Mapped[str] = mapped_column(String(20))
    accepted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UserPhoto(Base):
    """A deleted photo keeps its row (jobs refer to it); only the file goes (B4)."""

    __tablename__ = "user_photos"
    __table_args__ = (
        Index("ix_user_photos_user_id_live", "user_id", postgresql_where=_LIVE),
        Index("ix_user_photos_created_at_live", "created_at", postgresql_where=_LIVE),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[uuid.UUID]
    object_key: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str] = mapped_column(CHAR(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TryOnJob(Base):
    """One try-on (or webcam snapshot). The source column depends on `kind` (CHECK, B4)."""

    __tablename__ = "tryon_jobs"
    __table_args__ = (
        UniqueConstraint("provider_ref", name="uq_tryon_jobs_provider_ref"),
        Index("ix_tryon_jobs_user_id_created_at", "user_id", text("created_at DESC")),
        Index("ix_tryon_jobs_photo_id", "photo_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    user_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(15))
    photo_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai.user_photos.id"))
    source_job_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai.tryon_jobs.id"))
    webcam_session_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai.webcam_sessions.id"))
    provider_ref: Mapped[str | None] = mapped_column(String(100))
    result_key: Mapped[str | None] = mapped_column(String(255))
    error: Mapped[str | None] = mapped_column(String(255))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    media_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TryOnJobItem(Base):
    __tablename__ = "tryon_job_items"

    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("ai.tryon_jobs.id", ondelete="CASCADE"), primary_key=True
    )
    variant_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)  # logical ref to core
