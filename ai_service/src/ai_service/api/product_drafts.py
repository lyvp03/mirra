"""POST /ai/v1/product-drafts (B5 4-1, UC18)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from ai_service.api.tryon import UserDep, read_upload
from ai_service.core.errors import AppError
from ai_service.schemas.product_draft import ProductDraft
from ai_service.services.product_draft import ProductDraftService

router = APIRouter(prefix="/product-drafts", tags=["product drafts"])


async def get_product_draft_service(request: Request) -> ProductDraftService:
    service = getattr(request.app.state, "product_draft_service", None)
    if service is None:
        raise AppError("FEATURE_DISABLED", "Product drafts need core and a model")
    return service


@router.post(
    "",
    response_model=ProductDraft,
    summary="Draft a product from its photos (UC18)",
    description=(
        "Staff or Admin bearer token. `multipart/form-data` with 1 to 4 `images` parts (JPEG, PNG "
        "or WebP, each at most 5 MB, no people) and an optional `note` text part of at most "
        "1000 characters. Answers the draft to prefill the product form; nothing is stored. "
        "Errors (RFC 9457): 401 UNAUTHENTICATED, 403 FORBIDDEN, 413 FILE_TOO_LARGE, "
        "415 UNSUPPORTED_FILE_TYPE, 422 VALIDATION_ERROR (count, note length, a person in a "
        "photo: INVALID_PERSON_PHOTO), 502 DRAFT_FAILED, 503 AI_BUDGET_EXCEEDED or "
        "FEATURE_DISABLED."
    ),
)
async def create_draft(
    user: UserDep,
    service: Annotated[ProductDraftService, Depends(get_product_draft_service)],
    images: Annotated[
        list[UploadFile],
        File(description="1 to 4 product photos; one `images` part per file"),
    ],
    note: Annotated[
        str, Form(description="Optional hint from the staff member, e.g. the material")
    ] = "",
) -> ProductDraft:
    # Only 5 are read: enough for the service to refuse too many.
    return await service.generate([await read_upload(f) for f in images[:5]], note, user)
