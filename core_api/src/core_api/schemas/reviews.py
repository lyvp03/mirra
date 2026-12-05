"""Review DTOs (B5 3-2, 3-3; UC11; plan C9 section 2)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from core_api.domain.reviews import MAX_RATING, MAX_REVIEW_CHARS, MIN_RATING
from core_api.schemas.common import UtcDateTime


def _blank_is_none(value: object) -> object:
    return None if isinstance(value, str) and not value.strip() else value


_Text = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=MAX_REVIEW_CHARS, pattern=r"^[^\x00]*$"),
]
Content = Annotated[_Text | None, BeforeValidator(_blank_is_none)]
Rating = Annotated[int, Field(strict=True, ge=MIN_RATING, le=MAX_RATING)]


class ReviewCmd(BaseModel):
    """`POST /orders/{code}/reviews` (B6 `ReviewCmd`)."""

    model_config = ConfigDict(extra="forbid")

    variant_id: UUID
    rating: Rating
    content: Content = None  # blank text is no text


class HiddenCmd(BaseModel):
    """`PATCH /admin/reviews/{order_id}/{variant_id}`."""

    model_config = ConfigDict(extra="forbid")

    hidden: bool


class ReviewOut(BaseModel):
    """A visible review on the product page; the author as "Anh N." (D13)."""

    rating: int
    content: str | None
    created_at: UtcDateTime
    author: str
    color: str
    size: str


class ReviewPage(BaseModel):
    items: list[ReviewOut]
    page: int
    page_size: int
    total: int


class ReviewAuthor(BaseModel):
    id: UUID
    full_name: str
    email: str


class AdminReview(BaseModel):
    order_id: UUID
    order_code: str
    variant_id: UUID
    product_id: UUID
    product_name: str
    color: str
    size: str
    rating: int
    content: str | None
    hidden: bool
    created_at: UtcDateTime
    author: ReviewAuthor


class AdminReviewPage(BaseModel):
    items: list[AdminReview]
    page: int
    page_size: int
    total: int


class LineReview(BaseModel):
    """`OrderItemOut.review`: the buyer's own review of the line, hidden or not."""

    rating: int
    content: str | None
    hidden: bool
    created_at: UtcDateTime
