"""/ai/v1/chat routes (B5 4-1, 5-2).

Who is chatting: a Bearer access token from core (Customer, Staff, Admin) or an `X-Guest-Session`
header from POST /chat/guest-sessions. Owner-only routes answer NOT_FOUND to anyone else.
Staff and Admin get FORBIDDEN when CHAT_STAFF_ENABLED is false (ADR 0021 item 4; on by default
since ADR 0042), on every route that takes the actor: chat, actions and outfits.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from ai_service.api.sse import event_stream
from ai_service.api.support import SupportServiceDep
from ai_service.core.errors import AppError
from ai_service.core.security import get_auth_context
from ai_service.domain.chat import ChatActor
from ai_service.domain.roles import Role
from ai_service.schemas.chat import ChatContext, ConversationOut, MessageOut
from ai_service.schemas.support import SupportCodeOut
from ai_service.services.chat import ChatService

router = APIRouter(prefix="/chat", tags=["chat"])
_bearer = HTTPBearer(auto_error=False)


class GuestSessionOut(BaseModel):
    guest_session_id: str


class CreateConversationIn(BaseModel):
    context: ChatContext | None = None


class SendMessageIn(BaseModel):
    # No max_length: the 2000-character rule is guardrail R1 (flag INPUT_TOO_LONG, B7 6-3).
    # Postgres cannot store NUL in text, so it is refused here.
    content: str = Field(min_length=1, pattern=r"^[^\x00]*$")


def get_chat_stack(request: Request) -> Any:
    """The lazily built chat services (main.ChatStack), or FEATURE_DISABLED."""
    stack = getattr(request.app.state, "chat_stack", None)
    if stack is None:
        raise AppError(
            "FEATURE_DISABLED", "Chat needs CORE_API_BASE_URL and GEMINI_API_KEY to be set"
        )
    return stack


async def get_chat_service(request: Request) -> ChatService:
    return await get_chat_stack(request).service()


ChatServiceDep = Annotated[ChatService, Depends(get_chat_service)]


async def get_chat_actor(
    request: Request,
    service: ChatServiceDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    x_guest_session: Annotated[str | None, Header()] = None,
) -> ChatActor:
    if credentials is not None:
        auth = await get_auth_context(request, credentials)
        staff = auth.user.role in (Role.STAFF, Role.ADMIN)
        if staff and not request.app.state.settings.chat_staff_enabled:
            raise AppError("FORBIDDEN", "The assistant is open to customers only for now")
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
    return await event_stream(service.send(conversation_id, actor, body.content))


@router.post("/conversations/{conversation_id}/support-code")
async def support_code(
    conversation_id: UUID, actor: ActorDep, support: SupportServiceDep
) -> SupportCodeOut:
    """The code the owner gives the shop so Staff can read this conversation (ADR 0046).
    The same code on every call."""
    return await support.issue_code(conversation_id, actor)
