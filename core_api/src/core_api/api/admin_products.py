"""/admin/products, variants, photos, the try-on switch and the size charts (B5 3-3; UC17, UC18;
plan C8 section 2), and the moderation of reviews (UC11.2; plan C9 D14). Staff and Admin;
customers get FORBIDDEN, guests UNAUTHENTICATED."""

from __future__ import annotations

import unicodedata
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status

from core_api.api.deps import get_catalog_service, get_review_service, require_role
from core_api.core.errors import AppError
from core_api.core.repository import MAX_PAGE_SIZE
from core_api.core.security import CurrentUser
from core_api.domain.catalog import MAX_UPLOAD_BYTES, ImageKind, ProductStatus
from core_api.domain.reviews import MAX_RATING, MIN_RATING
from core_api.domain.roles import Role
from core_api.schemas.admin_catalog import (
    AdminImage,
    AdminImageList,
    AdminProduct,
    AdminProductPage,
    AdminVariant,
    ImagePatch,
    ProductCreate,
    ProductPatch,
    SizeChartList,
    TryOnCmd,
    VariantCreate,
    VariantPatch,
)
from core_api.schemas.reviews import AdminReview, AdminReviewPage, HiddenCmd
from core_api.services.catalog import CatalogService
from core_api.services.reviews import ReviewService

router = APIRouter(prefix="/admin", tags=["staff"])
Catalog = Annotated[CatalogService, Depends(get_catalog_service)]
Reviews = Annotated[ReviewService, Depends(get_review_service)]
StaffUser = Annotated[CurrentUser, Depends(require_role(Role.STAFF, Role.ADMIN))]
NO_CONTENT = status.HTTP_204_NO_CONTENT


@router.get("/products")
async def list_products(
    user: StaffUser,
    catalog: Catalog,
    q: Annotated[str, Query(max_length=100, pattern=r"^[^\x00]*$")] = "",
    category: Annotated[str, Query(max_length=500, pattern=r"^[^\x00]*$")] = "",
    status: ProductStatus | None = None,
    priced: bool | None = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 20,
) -> AdminProductPage:
    """Newest change first; `category` takes slugs separated by commas (D19)."""
    categories = [slug.strip() for slug in category.split(",") if slug.strip()]
    found = await catalog.admin_list(q, categories, status, priced, page, page_size)
    return AdminProductPage(
        items=found.items, page=found.page, page_size=found.page_size, total=found.total
    )


@router.post("/products", status_code=status.HTTP_201_CREATED)
async def create_product(body: ProductCreate, user: StaffUser, catalog: Catalog) -> AdminProduct:
    return await catalog.create_product(body, user)


@router.get("/products/{id}")
async def get_product(id: UUID, user: StaffUser, catalog: Catalog) -> AdminProduct:
    return await catalog.admin_get(id)


@router.patch("/products/{id}")
async def update_product(
    id: UUID, body: ProductPatch, user: StaffUser, catalog: Catalog
) -> AdminProduct:
    return await catalog.update_product(id, body, user)


@router.delete("/products/{id}", status_code=NO_CONTENT)
async def delete_product(id: UUID, user: StaffUser, catalog: Catalog) -> None:
    await catalog.delete_product(id, user)


@router.post("/products/{id}/variants", status_code=status.HTTP_201_CREATED)
async def add_variant(
    id: UUID, body: VariantCreate, user: StaffUser, catalog: Catalog
) -> AdminVariant:
    return await catalog.add_variant(id, body, user)


@router.patch("/variants/{id}")
async def update_variant(
    id: UUID, body: VariantPatch, user: StaffUser, catalog: Catalog
) -> AdminVariant:
    return await catalog.update_variant(id, body, user)


@router.delete("/variants/{id}", status_code=NO_CONTENT)
async def delete_variant(id: UUID, user: StaffUser, catalog: Catalog) -> None:
    await catalog.delete_variant(id, user)


@router.post("/products/{id}/images", status_code=status.HTTP_201_CREATED)
async def upload_image(
    id: UUID,
    user: StaffUser,
    catalog: Catalog,
    file: Annotated[UploadFile, File()],
    kind: Annotated[ImageKind, Form()],
    color: Annotated[str | None, Form(max_length=50, pattern=r"^[^\x00]*$")] = None,
    position: Annotated[int | None, Form(ge=0, le=100)] = None,
) -> AdminImage:
    """multipart: `file` (JPG, PNG or WebP, at most 5 MB, 4:5), `kind`, `color` (empty: every
    colour), `position` (empty: last)."""
    data = await file.read(MAX_UPLOAD_BYTES + 1)  # one byte more tells a file too large
    if len(data) > MAX_UPLOAD_BYTES:
        raise AppError("FILE_TOO_LARGE", "Ảnh tối đa 5 MB")
    colour = unicodedata.normalize("NFC", color).strip() if color else None
    return await catalog.upload_image(
        id, data, file.content_type, kind, colour or None, position, user
    )


@router.patch("/images/{id}")
async def update_image(
    id: UUID, body: ImagePatch, user: StaffUser, catalog: Catalog
) -> AdminImageList:
    return await catalog.update_image(id, body, user)


@router.delete("/images/{id}", status_code=NO_CONTENT)
async def delete_image(id: UUID, user: StaffUser, catalog: Catalog) -> None:
    await catalog.delete_image(id, user)


@router.put("/products/{id}/try-on")
async def set_try_on(id: UUID, body: TryOnCmd, user: StaffUser, catalog: Catalog) -> AdminProduct:
    return await catalog.set_try_on(id, body.enabled, user)


@router.get("/size-charts")
async def size_charts(user: StaffUser, catalog: Catalog) -> SizeChartList:
    return await catalog.list_size_charts()


# --------------------------------------------------------------------------- reviews (UC11.2, D14)


@router.get("/reviews")
async def list_reviews(
    user: StaffUser,
    reviews: Reviews,
    product_id: UUID | None = None,
    hidden: bool | None = None,
    rating: Annotated[int | None, Query(ge=MIN_RATING, le=MAX_RATING)] = None,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 20,
) -> AdminReviewPage:
    """Every review, hidden ones too, newest first."""
    found = await reviews.admin_list(product_id, hidden, rating, page, page_size)
    return AdminReviewPage(
        items=found.items, page=found.page, page_size=found.page_size, total=found.total
    )


@router.patch("/reviews/{order_id}/{variant_id}")
async def set_review_hidden(
    order_id: UUID, variant_id: UUID, body: HiddenCmd, user: StaffUser, reviews: Reviews
) -> AdminReview:
    return await reviews.set_hidden(order_id, variant_id, body.hidden, user)
