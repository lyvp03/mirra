"""Webcam DTOs (B5 4-1, 5-4)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class AvailabilityOut(BaseModel):
    """Whether to show the webcam button (B5 5-4)."""

    available: bool
    has_session_today: bool  # the customer still has one
    has_budget: bool
    session_seconds: int
    # "ikawn", "decart" or "fake": the page loads that provider's client before the customer
    # starts, and tells them when the first frame takes a while (ADR 0033).
    provider: str | None = None


class OpenSessionIn(BaseModel):
    variant_ids: list[UUID] = Field(min_length=1, max_length=2)


class EndSessionIn(BaseModel):
    used_seconds: int = Field(ge=0)


class WebcamSessionOut(BaseModel):
    id: UUID
    status: str
    max_seconds: int
    used_seconds: int | None = None
    started_at: datetime
    provider_session: dict[str, Any] | None = None  # only when the session is opened
