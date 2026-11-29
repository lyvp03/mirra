"""/ai/v1/admin routes (B5 4-1, UC28): Admin only."""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from ai_service.api.tryon import UserDep
from ai_service.core.errors import AppError
from ai_service.core.security import CurrentUser
from ai_service.domain.observability import ConversationFilter
from ai_service.domain.roles import Role
from ai_service.schemas.observability import ConversationDetail, ConversationPage
from ai_service.services.trace import PAGE_SIZE, TraceService


async def require_admin(user: UserDep) -> CurrentUser:
    if user.role is not Role.ADMIN:
        raise AppError("FORBIDDEN", "Admins only")
    return user


async def get_trace_service(request: Request) -> TraceService:
    return request.app.state.trace_service


router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])
ServiceDep = Annotated[TraceService, Depends(get_trace_service)]


@router.get("/conversations")
async def list_conversations(
    service: ServiceDep,
    user_id: UUID | None = None,
    start: Annotated[date | None, Query(alias="from")] = None,
    end: Annotated[date | None, Query(alias="to")] = None,
    flagged: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = PAGE_SIZE,
) -> ConversationPage:
    f = ConversationFilter(user_id=user_id, start=start, end=end, flagged=flagged)
    return await service.list_conversations(f, page, page_size)


@router.get("/conversations/{conversation_id}")
async def conversation_detail(conversation_id: UUID, service: ServiceDep) -> ConversationDetail:
    return await service.detail(conversation_id)
