"""/me/addresses (B5 3-1; UC04.2, UC04.3): the address book of a Customer."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from core_api.api.deps import get_profile_service, require_role
from core_api.core.security import CurrentUser
from core_api.domain.roles import Role
from core_api.schemas.identity import AddressCmd, AddressList, AddressOut, AddressPatchCmd
from core_api.services.profile import ProfileService

router = APIRouter(prefix="/me/addresses", tags=["account"])
Profile = Annotated[ProfileService, Depends(get_profile_service)]
Customer = Annotated[CurrentUser, Depends(require_role(Role.CUSTOMER))]


@router.get("")
async def list_addresses(user: Customer, profile: Profile) -> AddressList:
    return AddressList(items=await profile.list_addresses(user))


@router.post("", status_code=status.HTTP_201_CREATED)
async def add_address(body: AddressCmd, user: Customer, profile: Profile) -> AddressOut:
    return await profile.add_address(user, body)


@router.patch("/{id}")
async def update_address(
    id: UUID, body: AddressPatchCmd, user: Customer, profile: Profile
) -> AddressOut:
    return await profile.update_address(user, id, body)


@router.delete("/{id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_address(id: UUID, user: Customer, profile: Profile) -> None:
    await profile.delete_address(user, id)
