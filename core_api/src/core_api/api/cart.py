"""/cart (B5 3-2; UC06; ADR 0021): the server cart of a Customer."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header

from core_api.api.deps import get_cart_service, require_role
from core_api.core.security import CurrentUser
from core_api.domain.cart import CartLine
from core_api.domain.roles import Role
from core_api.schemas.cart import CartOut, CartQuantityIn, MergeIn, MergeOut
from core_api.services.cart import CartService

router = APIRouter(prefix="/cart", tags=["cart"])
Cart = Annotated[CartService, Depends(get_cart_service)]
Customer = Annotated[CurrentUser, Depends(require_role(Role.CUSTOMER))]


@router.get("")
async def get_cart(user: Customer, cart: Cart) -> CartOut:
    return await cart.get(user)


@router.put("/items/{variant_id}")
async def set_item(variant_id: UUID, body: CartQuantityIn, user: Customer, cart: Cart) -> CartOut:
    return await cart.set_item(user, variant_id, body.quantity)


@router.delete("/items/{variant_id}")
async def remove_item(variant_id: UUID, user: Customer, cart: Cart) -> CartOut:
    return await cart.remove_item(user, variant_id)


@router.post("/merge")
async def merge(
    body: MergeIn,
    user: Customer,
    cart: Cart,
    idempotency_key: Annotated[UUID | None, Header(alias="Idempotency-Key")] = None,
) -> MergeOut:
    lines = [CartLine(line.variant_id, line.quantity) for line in body.lines]
    key = None if idempotency_key is None else str(idempotency_key)
    return await cart.merge(user, lines, key)
