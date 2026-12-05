"""Prices and promotions (B5 3-4; UC22; plan C8 section 2): the Admin's only. Staff get
FORBIDDEN, customers too; guests UNAUTHENTICATED."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from core_api.api.deps import get_pricing_service, require_role
from core_api.core.security import CurrentUser
from core_api.domain.roles import Role
from core_api.schemas.admin_catalog import (
    AdminProduct,
    PriceCmd,
    PromotionCmd,
    PromotionList,
    PromotionOut,
    PromotionPatch,
)
from core_api.services.pricing import PricingService

router = APIRouter(prefix="/admin", tags=["admin"])
Pricing = Annotated[PricingService, Depends(get_pricing_service)]
AdminUser = Annotated[CurrentUser, Depends(require_role(Role.ADMIN))]


@router.put("/products/{id}/price")
async def set_price(id: UUID, body: PriceCmd, user: AdminUser, pricing: Pricing) -> AdminProduct:
    return await pricing.set_price(id, body.price, body.publish, user)


@router.get("/products/{id}/promotions")
async def list_promotions(id: UUID, user: AdminUser, pricing: Pricing) -> PromotionList:
    return await pricing.list_promotions(id)


@router.post("/products/{id}/promotions", status_code=status.HTTP_201_CREATED)
async def create_promotion(
    id: UUID, body: PromotionCmd, user: AdminUser, pricing: Pricing
) -> PromotionOut:
    return await pricing.create_promotion(id, body, user)


@router.patch("/promotions/{id}")
async def update_promotion(
    id: UUID, body: PromotionPatch, user: AdminUser, pricing: Pricing
) -> PromotionOut:
    return await pricing.update_promotion(id, body, user)


@router.delete("/promotions/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_promotion(id: UUID, user: AdminUser, pricing: Pricing) -> None:
    await pricing.delete_promotion(id, user)
