"""Try-on DTOs (B5 4-1, 5-3)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class ConsentOut(BaseModel):
    terms_version: str  # the current one (setting tryon.terms_version)
    accepted: bool
    accepted_at: datetime | None = None


class ConsentIn(BaseModel):
    terms_version: str = Field(min_length=1, max_length=20)


class PhotoOut(BaseModel):
    id: UUID
    url: str  # signed, short lived (B5 1-2)
    created_at: datetime
