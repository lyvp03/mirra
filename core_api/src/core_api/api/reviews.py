"""Reviews (B5 3-2; UC11; plan C9 D11-D13): the visible reviews of a product, and a review of a
delivered order line by its signed-in owner. Guests get UNAUTHENTICATED, Staff and Admin
FORBIDDEN (D11)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from core_api.api.deps import get_review_service, require_role
from core_api.core.repository import MAX_PAGE_SIZE
from core_api.core.security import CurrentUser
from core_api.domain.roles import Role
from core_api.schemas.reviews import ReviewCmd, ReviewOut, ReviewPage
from core_api.services.reviews import ReviewService

router = APIRouter(tags=["reviews"])
Reviews = Annotated[ReviewService, Depends(get_review_service)]
Customer = Annotated[CurrentUser, Depends(require_role(Role.CUSTOMER))]


@router.get("/products/{slug}/reviews")
async def product_reviews(
    reviews: Reviews,
    slug: Annotated[str, Path(max_length=220, pattern=r"^[^\x00]*$")],
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 20,
) -> ReviewPage:
    """Visible reviews only, newest first."""
    found = await reviews.list_for_product(slug, page, page_size)
    return ReviewPage(
        items=found.items, page=found.page, page_size=found.page_size, total=found.total
    )


@router.post("/orders/{code}/reviews", status_code=status.HTTP_201_CREATED)
async def review_line(
    code: Annotated[str, Path(min_length=1, max_length=12)],
    body: ReviewCmd,
    user: Customer,
    reviews: Reviews,
) -> ReviewOut:
    return await reviews.create(code, user, body)
