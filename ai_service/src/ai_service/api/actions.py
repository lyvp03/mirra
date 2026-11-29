"""/ai/v1/chat/actions routes (B5 4-1, UC16): confirm or reject a waiting write action."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from ai_service.api.chat import ActorDep, get_chat_stack
from ai_service.api.sse import event_stream
from ai_service.services.action import ActionService

router = APIRouter(prefix="/chat/actions", tags=["actions"])


async def get_action_service(request: Request) -> ActionService:
    return await get_chat_stack(request).actions()


ActionServiceDep = Annotated[ActionService, Depends(get_action_service)]


@router.post("/{action_id}/confirm")
async def confirm(action_id: UUID, actor: ActorDep, service: ActionServiceDep) -> StreamingResponse:
    return await event_stream(service.confirm(action_id, actor))


@router.post("/{action_id}/reject")
async def reject(action_id: UUID, actor: ActorDep, service: ActionServiceDep) -> StreamingResponse:
    return await event_stream(service.reject(action_id, actor))
