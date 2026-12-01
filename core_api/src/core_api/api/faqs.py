"""FAQs: the public list (ADR 0017) and staff editing them (B5 3-3; UC21)."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from core_api.api.deps import get_faq_service, require_role
from core_api.domain.events import FaqKind
from core_api.domain.roles import Role
from core_api.schemas.faqs import FaqCmd, FaqList, FaqOut, FaqPatch, PublicFaqList
from core_api.services.faqs import FaqService

public = APIRouter(tags=["faqs"])
admin = APIRouter(
    prefix="/admin/faqs",
    tags=["faqs"],
    dependencies=[Depends(require_role(Role.STAFF, Role.ADMIN))],
)
Faqs = Annotated[FaqService, Depends(get_faq_service)]


@public.get("/faqs")
async def public_faqs(faqs: Faqs, kind: FaqKind | None = None) -> PublicFaqList:
    return PublicFaqList(items=await faqs.list_public(kind))


@admin.get("")
async def list_faqs(faqs: Faqs, kind: FaqKind | None = None) -> FaqList:
    return FaqList(items=await faqs.list(kind))


@admin.post("", status_code=status.HTTP_201_CREATED)
async def create_faq(body: FaqCmd, faqs: Faqs) -> FaqOut:
    return await faqs.create(body)


@admin.patch("/{id}")
async def update_faq(id: UUID, body: FaqPatch, faqs: Faqs) -> FaqOut:
    return await faqs.update(id, body)


@admin.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_faq(id: UUID, faqs: Faqs) -> None:
    await faqs.delete(id)
