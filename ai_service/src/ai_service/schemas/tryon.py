"""Try-on DTOs (B5 4-1, 5-3)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal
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


class CreateJobCmd(BaseModel):
    """Body of POST /tryon/jobs (B5 5-3)."""

    kind: Literal["IMAGE", "SET_IMAGE"]
    photo_id: UUID
    variant_ids: list[UUID] = Field(min_length=1, max_length=2)


class JobItemOut(BaseModel):
    """One garment of a job. `product_id` and `size` let the history add the result to the cart
    (S23 "Thêm vào giỏ", ADR 0029 D6); they are null when core no longer knows the variant."""

    variant_id: UUID
    product_name: str
    color: str
    product_id: UUID | None = None
    size: str | None = None


class TryOnJobOut(BaseModel):
    id: UUID
    kind: str
    status: str
    items: list[JobItemOut]
    photo_id: UUID | None = None
    source_job_id: UUID | None = None
    result_url: str | None = None  # signed, once COMPLETED
    error_code: str | None = None  # PROVIDER_ERROR, TIMEOUT or INVALID_RESULT
    created_at: datetime
    completed_at: datetime | None = None


class JobResult(BaseModel):
    job: TryOnJobOut
    cached: bool  # True: 200, an existing result; False: 202, a new job


class TryOnHistoryPage(BaseModel):  # B5 1-3
    items: list[TryOnJobOut]
    page: int
    page_size: int
    total: int


class QuotaOut(BaseModel):
    image_remaining: int
    video_remaining: int
    reset_at: datetime
    # Added to B5 by ADR 0041: False when the provider makes no videos (the web hides the button).
    video_available: bool = True


@dataclass(frozen=True)
class JobEvent:
    """One SSE event of GET /tryon/jobs/{id}/stream (B5 6-1)."""

    type: str  # job.status, job.completed, job.failed
    data: dict[str, Any]
