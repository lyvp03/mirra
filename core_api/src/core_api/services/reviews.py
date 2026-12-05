"""ReviewService (B6 3-2; UC11; plan C9 rule 5, D11-D15).

One review per order line by the signed-in owner of a delivered order; never edited. Staff hide
and show them. Ratings are computed when products are read (D15), so a review sends no event.
"""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from core_api.core.errors import AppError
from core_api.core.repository import Page
from core_api.core.security import CurrentUser
from core_api.core.uow import UnitOfWork
from core_api.domain.catalog import ProductStatus
from core_api.domain.reviews import ReviewRefusal, ReviewRule, short_author
from core_api.models.reviews import Review
from core_api.repositories.catalog import ProductRepository
from core_api.repositories.reviews import ReviewRepository, ReviewRow
from core_api.schemas.reviews import AdminReview, ReviewAuthor, ReviewCmd, ReviewOut
from core_api.services.catalog_admin import audit

_DETAILS = {
    ReviewRefusal.REVIEW_NOT_ALLOWED: "Only a delivered line of your order can be reviewed",
    ReviewRefusal.ALREADY_REVIEWED: "This line already has its review",
}


class ReviewService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork]) -> None:
        self._uow_factory = uow_factory
        self._rule = ReviewRule()

    async def create(self, order_code: str, actor: CurrentUser, cmd: ReviewCmd) -> ReviewOut:
        """Someone else's or an unknown order is NOT_FOUND (D12). Of two reviews of one line at
        once, the key keeps the first; the second is ALREADY_REVIEWED."""
        async with self._uow_factory() as uow:
            reviews = ReviewRepository(uow.session)
            target = await reviews.eligible_item(order_code, cmd.variant_id, actor.id)
            if target is None:
                raise AppError("NOT_FOUND", "No such order")
            refusal = self._rule.check(target)
            if refusal is not None:
                raise AppError(refusal.value, _DETAILS[refusal])
            review = Review(
                order_id=target.order_id,
                variant_id=cmd.variant_id,
                rating=cmd.rating,
                content=cmd.content,
            )
            try:
                await reviews.add(review)
            except IntegrityError as exc:  # written a moment ago by another request
                refusal = ReviewRefusal.ALREADY_REVIEWED
                raise AppError(refusal.value, _DETAILS[refusal]) from exc
            row = await reviews.get_row(target.order_id, cmd.variant_id)
            assert row is not None
            out = _public(row)
            await uow.commit()
        return out

    async def list_for_product(self, slug: str, page: int, page_size: int) -> Page[ReviewOut]:
        """Visible reviews of a published product, newest first."""
        async with self._uow_factory() as uow:
            product = await ProductRepository(uow.session).get_by_slug(slug)
            if product is None or product.status != ProductStatus.PUBLISHED:
                raise AppError("NOT_FOUND", "No such product")
            found = await ReviewRepository(uow.session).list_public(product.id, page, page_size)
            items = [_public(row) for row in found.items]
        return Page(items, found.page, found.page_size, found.total)

    async def admin_list(
        self,
        product_id: UUID | None,
        hidden: bool | None,
        rating: int | None,
        page: int,
        page_size: int,
    ) -> Page[AdminReview]:
        """D14: every review, hidden ones too, newest first."""
        async with self._uow_factory() as uow:
            found = await ReviewRepository(uow.session).admin_list(
                product_id, hidden, rating, page, page_size
            )
            items = [_admin(row) for row in found.items]
        return Page(items, found.page, found.page_size, found.total)

    async def set_hidden(
        self, order_id: UUID, variant_id: UUID, hidden: bool, actor: CurrentUser
    ) -> AdminReview:
        """Hidden reviews leave the product's list and its average (UC11.2); one audit line."""
        async with self._uow_factory() as uow:
            reviews = ReviewRepository(uow.session)
            review = await reviews.get_locked(order_id, variant_id)
            if review is None:
                raise AppError("NOT_FOUND", "No such review")
            changed = review.hidden != hidden
            review.hidden = hidden
            await uow.session.flush()
            row = await reviews.get_row(order_id, variant_id)
            assert row is not None
            out = _admin(row)
            await uow.commit()
        if changed:
            action = "review.hide" if hidden else "review.show"
            audit(actor, action, row.product_id, [str(order_id), str(variant_id)])
        return out


def _public(row: ReviewRow) -> ReviewOut:
    return ReviewOut(
        rating=row.review.rating,
        content=row.review.content,
        created_at=row.review.created_at,
        author=short_author(row.author.full_name),
        color=row.color,
        size=row.size,
    )


def _admin(row: ReviewRow) -> AdminReview:
    review = row.review
    return AdminReview(
        order_id=review.order_id,
        order_code=row.order_code,
        variant_id=review.variant_id,
        product_id=row.product_id,
        product_name=row.product_name,
        color=row.color,
        size=row.size,
        rating=review.rating,
        content=review.content,
        hidden=review.hidden,
        created_at=review.created_at,
        author=ReviewAuthor(
            id=row.author.id, full_name=row.author.full_name, email=row.author.email
        ),
    )
