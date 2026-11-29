"""/ai/v1/chat routes (B5 4-1) and the SSE encoder (B5 5-2, 6-1).

Who is chatting: a Bearer access token from core (Customer, Staff, Admin) or an `X-Guest-Session`
header from POST /chat/guest-sessions. Owner-only routes answer NOT_FOUND to anyone else.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from ai_service.api.sse import with_keepalive
from ai_service.core.errors import AppError
from ai_service.core.security import get_auth_context
from ai_service.domain.chat import ChatActor, ChatEvent
from ai_service.domain.roles import Role
from ai_service.services.chat import ChatContext, ChatService, ConversationOut, MessageOut

router = APIRouter(prefix="/chat", tags=["chat"])
_bearer = HTTPBearer(auto_error=False)


class GuestSessionOut(BaseModel):
    guest_session_id: str


class CreateConversationIn(BaseModel):
    context: ChatContext | None = None


class SendMessageIn(BaseModel):
    # No max_length: the 2000-character rule is guardrail R1 (flag INPUT_TOO_LONG, B7 6-3).
    content: str = Field(min_length=1)


def encode_event(event: ChatEvent) -> bytes:
    """One SSE frame. json.dumps escapes newlines, so `data` always stays on one line."""
    data = json.dumps(event.data, ensure_ascii=False, separators=(",", ":"))
    return f"event: {event.type}\ndata: {data}\n\n".encode()


async def get_chat_service(request: Request) -> ChatService:
    stack = getattr(request.app.state, "chat_stack", None)
    if stack is None:
        raise AppError(
            "FEATURE_DISABLED", "Chat needs CORE_API_BASE_URL and GEMINI_API_KEY to be set"
        )
    return await stack.service()


ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]


async def get_chat_actor(
    request: Request,
    service: ChatServiceDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    x_guest_session: Annotated[str | None, Header()] = None,
) -> ChatActor:
    if credentials is not None:
        auth = await get_auth_context(request, credentials)
        return ChatActor(role=auth.user.role, user_id=auth.user.id, access_token=auth.token)
    if x_guest_session is not None:
        await service.guest_session_expires_at(x_guest_session)
        return ChatActor(role=Role.GUEST, guest_session_id=x_guest_session)
    raise AppError("UNAUTHENTICATED", "Bearer token or X-Guest-Session header required")


ActorDep = Annotated[ChatActor, Depends(get_chat_actor)]


@router.post("/guest-sessions", status_code=status.HTTP_201_CREATED)
async def create_guest_session(request: Request, service: ChatServiceDep) -> GuestSessionOut:
    ip = request.client.host if request.client else "unknown"
    return GuestSessionOut(guest_session_id=await service.create_guest_session(ip))


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: CreateConversationIn, actor: ActorDep, service: ChatServiceDep
) -> ConversationOut:
    return await service.create_conversation(actor, body.context or ChatContext())


@router.get("/conversations")
async def list_conversations(actor: ActorDep, service: ChatServiceDep) -> list[ConversationOut]:
    """Newest first. `page_context` is only returned when a conversation is created."""
    return await service.list_conversations(actor)


@router.get("/conversations/{conversation_id}/messages")
async def list_messages(
    conversation_id: UUID, actor: ActorDep, service: ChatServiceDep
) -> list[MessageOut]:
    return await service.list_messages(conversation_id, actor)


@router.post("/conversations/{conversation_id}/messages")
async def send_message(
    conversation_id: UUID, body: SendMessageIn, actor: ActorDep, service: ChatServiceDep
) -> StreamingResponse:
    events = service.send(conversation_id, actor, body.content)
    # Prime the generator: its pre-stream checks run now, so a 404/409/429 raised here is a
    # problem+json response, not an error inside an already-started 200 stream.
    first = await anext(events)
    return StreamingResponse(
        with_keepalive(_frames(first, events)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


async def _frames(first: ChatEvent, events: AsyncIterator[ChatEvent]) -> AsyncIterator[bytes]:
    yield encode_event(first)
    async for event in events:
        yield encode_event(event)
