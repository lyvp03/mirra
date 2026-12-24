"""/ai/v1/support routes (ADR 0046): Staff and Admin read the conversation a code names."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request

from ai_service.api.tryon import UserDep
from ai_service.core.errors import AppError
from ai_service.core.security import CurrentUser
from ai_service.domain.roles import Role
from ai_service.schemas.support import SupportConversationOut
from ai_service.services.support import SupportService


async def require_staff(user: UserDep) -> CurrentUser:
    if user.role not in (Role.STAFF, Role.ADMIN):
        raise AppError("FORBIDDEN", "Staff and Admins only")
    return user


async def get_support_service(request: Request) -> SupportService:
    return request.app.state.support_service


SupportServiceDep = Annotated[SupportService, Depends(get_support_service)]

router = APIRouter(prefix="/support", tags=["support"], dependencies=[Depends(require_staff)])


@router.get("/conversations/{code}")
async def conversation_by_code(
    service: SupportServiceDep,
    # Loose on purpose: the service normalises `abcd 2345` and answers VALIDATION_ERROR itself.
    code: Annotated[str, Path(min_length=1, max_length=20)],
) -> SupportConversationOut:
    return await service.lookup(code)
