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


@router.post("")
async def create_draft(
    user: UserDep,
    service: Annotated[ProductDraftService, Depends(get_product_draft_service)],
    images: Annotated[list[UploadFile], File()],
    note: Annotated[str, Form()] = "",
) -> ProductDraft:
    # Only 5 are read: enough for the service to refuse too many.
    return await service.generate([await read_upload(f) for f in images[:5]], note, user)
