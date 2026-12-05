"""/admin/customers and /admin/staff (B5 3-4; UC24, UC25; plan C9 section 2, D1-D8).

Staff and Admin read customers; only Admin locks them and manages staff accounts (D1). Refusals
of a change on yourself or of the last active Admin are VALIDATION_ERROR with
`extensions.reason` SELF or LAST_ADMIN (D4).
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from core_api.api.deps import get_account_admin_service, require_role
from core_api.core.repository import MAX_PAGE_SIZE
from core_api.core.security import CurrentUser
from core_api.domain.accounts import UserStatus
from core_api.domain.roles import Role
from core_api.schemas.accounts import (
    CustomerDetail,
    CustomerLockCmd,
    CustomerPage,
    CustomerRow,
    EmptyCmd,
    InviteCmd,
    StaffLockCmd,
    StaffPage,
    StaffPatch,
    StaffRow,
)
from core_api.services.account_admin import AccountAdminService

router = APIRouter(prefix="/admin", tags=["admin"])
Accounts = Annotated[AccountAdminService, Depends(get_account_admin_service)]
StaffUser = Annotated[CurrentUser, Depends(require_role(Role.STAFF, Role.ADMIN))]
AdminUser = Annotated[CurrentUser, Depends(require_role(Role.ADMIN))]
Page_ = Annotated[int, Query(ge=1, le=10_000)]
PageSize = Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)]
CustomerStatus = Literal[UserStatus.ACTIVE, UserStatus.LOCKED]


# --------------------------------------------------------------------------- customers (UC24)


@router.get("/customers")
async def search_customers(
    user: StaffUser,
    accounts: Accounts,
    q: Annotated[str, Query(max_length=100, pattern=r"^[^\x00]*$")] = "",
    status: CustomerStatus | None = None,
    page: Page_ = 1,
    page_size: PageSize = 20,
) -> CustomerPage:
    """Newest first; `q` is part of the name or e-mail, or the start of the phone."""
    found = await accounts.search_customers(q, status, page, page_size)
    return CustomerPage(
        items=found.items, page=found.page, page_size=found.page_size, total=found.total
    )


@router.get("/customers/{id}")
async def get_customer(id: UUID, user: StaffUser, accounts: Accounts) -> CustomerDetail:
    return await accounts.get_customer(id)


@router.post("/customers/{id}/lock")
async def lock_customer(
    id: UUID, body: CustomerLockCmd, user: AdminUser, accounts: Accounts
) -> CustomerRow:
    return await accounts.set_customer_locked(id, True, body.reason, user)


@router.post("/customers/{id}/unlock")
async def unlock_customer(
    id: UUID, user: AdminUser, accounts: Accounts, body: EmptyCmd | None = None
) -> CustomerRow:
    return await accounts.set_customer_locked(id, False, None, user)


# --------------------------------------------------------------------------- staff (UC25)


@router.get("/staff")
async def list_staff(
    user: AdminUser, accounts: Accounts, page: Page_ = 1, page_size: PageSize = 20
) -> StaffPage:
    found = await accounts.list_staff(page, page_size, user)
    return StaffPage(
        items=found.items, page=found.page, page_size=found.page_size, total=found.total
    )


@router.post("/staff", status_code=status.HTTP_201_CREATED)
async def invite_staff(body: InviteCmd, user: AdminUser, accounts: Accounts) -> StaffRow:
    return await accounts.invite_staff(body, user)


@router.post("/staff/{id}/invitation", status_code=status.HTTP_202_ACCEPTED)
async def resend_invitation(id: UUID, user: AdminUser, accounts: Accounts) -> None:
    """D5: INVITED accounts only; older links stop working."""
    await accounts.resend_invitation(id, user)


@router.patch("/staff/{id}")
async def update_staff(id: UUID, body: StaffPatch, user: AdminUser, accounts: Accounts) -> StaffRow:
    return await accounts.update_staff(id, body, user)


@router.post("/staff/{id}/lock")
async def lock_staff(
    id: UUID, user: AdminUser, accounts: Accounts, body: StaffLockCmd | None = None
) -> StaffRow:
    return await accounts.set_staff_locked(id, True, body.reason if body else None, user)


@router.post("/staff/{id}/unlock")
async def unlock_staff(
    id: UUID, user: AdminUser, accounts: Accounts, body: EmptyCmd | None = None
) -> StaffRow:
    return await accounts.set_staff_locked(id, False, None, user)
