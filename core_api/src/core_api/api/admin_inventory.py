"""/admin/inventory (B5 3-3; UC19): the stock list, receipts and adjustments, the ledger."""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from core_api.api.deps import get_inventory_service, require_role
from core_api.core.repository import MAX_PAGE_SIZE
from core_api.core.security import CurrentUser
from core_api.domain.roles import Role
from core_api.schemas.admin import AdjustCmd, LedgerPage, StockFilter, StockPage, StockRow
from core_api.services.inventory import InventoryService

router = APIRouter(
    prefix="/admin/inventory",
    tags=["staff"],
    dependencies=[Depends(require_role(Role.STAFF, Role.ADMIN))],
)
Inventory = Annotated[InventoryService, Depends(get_inventory_service)]
StaffUser = Annotated[CurrentUser, Depends(require_role(Role.STAFF, Role.ADMIN))]


@router.get("")
async def list_stock(
    inventory: Inventory,
    low_stock: bool = False,
    q: Annotated[str, Query(max_length=100)] = "",
    category: Annotated[str | None, Query(max_length=120)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 20,
) -> StockPage:
    f = StockFilter(low_stock=low_stock, q=q, category=category)
    return await inventory.list_stock(f, page, page_size)


@router.post("/adjustments", status_code=201)
async def adjust(body: AdjustCmd, user: StaffUser, inventory: Inventory) -> StockRow:
    return await inventory.adjust(body, user)


@router.get("/ledger")
async def ledger(
    inventory: Inventory,
    variant_id: UUID | None = None,
    date_from: Annotated[date | None, Query(alias="from")] = None,
    date_to: Annotated[date | None, Query(alias="to")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 20,
) -> LedgerPage:
    return await inventory.ledger(variant_id, date_from, date_to, page, page_size)
