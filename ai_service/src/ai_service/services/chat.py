"""ChatService (B6 4-1, UC15): guest sessions, conversations, history and one chat turn.

`send` is an async generator (B6 4-1). Every check that can fail with an HTTP error (ownership,
closed conversation, chat limit) runs, and the USER message is saved, before its first event; the
route awaits that first event before opening the SSE response, so those errors are problem+json
and never half-open streams (B5 5-2). Turn order follows B7 3-4: save the message, expire
the open action, then run the turn (the guardrail runs inside AgentRunner).
"""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field
from redis.asyncio import Redis

from ai_service.adapters.core_api import CoreApiClient
from ai_service.agent.runner import AgentInput, AgentRunner
from ai_service.core.errors import AppError
from ai_service.core.settings_provider import SettingsProvider, StaticSettings
from ai_service.core.uow import UnitOfWork
from ai_service.domain.chat import (
    ActionStatus,
    ChatActor,
    ChatEvent,
    ChatLimitPolicy,
    ChatLimitReached,
    ChatLimits,
    MessageRole,
    PageContext,
    next_local_midnight,
    usage_window_start,
)
from ai_service.domain.roles import Role
from ai_service.models.conversation import ChatMessage, Conversation
from ai_service.repositories.conversation import (
    ChatMessageRepository,
    ConversationRepository,
    PendingActionRepository,
)
from ai_service.services.turn import assistant_turn

GUEST_SESSION_KEY = "chat:guest:{}"
GUEST_IP_KEY = "chat:guest-ip:{}"
IP_WINDOW_SECONDS = 3600
SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"


class ChatContext(BaseModel):
    product_slug: str | None = Field(None, pattern=SLUG_PATTERN, max_length=200)


class ConversationOut(BaseModel):
    id: UUID
    created_at: datetime
    page_context: PageContext | None = None  # filled when the conversation is created


class MessageOut(BaseModel):
    id: UUID
    role: MessageRole
    content: str
    cards: list[dict[str, Any]] | None
    created_at: datetime


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _actor_lock_key(actor: ChatActor) -> int:
    """Concurrent sends of one actor queue up, so two requests cannot both pass the limit."""
    identity = f"chat-actor:{actor.user_id or actor.guest_session_id}"
    digest = hashlib.blake2b(identity.encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big", signed=True)


class ChatService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        redis: Redis,
        core: CoreApiClient,
        runner: AgentRunner,
        *,
        limits: ChatLimits,
        idle_days: int,
        guest_ttl_seconds: int,
        guest_sessions_per_ip_hour: int,
        policy: ChatLimitPolicy | None = None,
        clock: Callable[[], datetime] = _utc_now,
        settings: SettingsProvider | None = None,
    ) -> None:
        self._uow_factory = uow_factory
        self._redis = redis
        self._core = core
        self._runner = runner
        self._default_limits = limits
        self._default_idle_days = idle_days
        self._guest_ttl = guest_ttl_seconds
        self._per_ip = guest_sessions_per_ip_hour
        self._policy = policy or ChatLimitPolicy()
        self._clock = clock
        self._settings = settings or StaticSettings()

    # ------------------------------------------------------------------ guest sessions (B5 2-3)

    async def create_guest_session(self, ip: str) -> str:
        ip_key = GUEST_IP_KEY.format(ip)
        created = await self._redis.incr(ip_key)
        if created == 1:
            await self._redis.expire(ip_key, IP_WINDOW_SECONDS)
        if created > self._per_ip:
            retry_after = max(await self._redis.ttl(ip_key), 1)
            raise AppError(
                "RATE_LIMITED",
                "Too many guest sessions from this address",
                headers={"Retry-After": str(retry_after)},
            )
        session_id = secrets.token_urlsafe(32)  # 43 characters, fits varchar(64)
        await self._redis.set(GUEST_SESSION_KEY.format(session_id), "1", ex=self._guest_ttl)
        return session_id

    async def guest_session_expires_at(self, guest_session_id: str) -> datetime:
        """Raises GUEST_SESSION_INVALID for an unknown or expired session."""
        ttl = -2
        if 0 < len(guest_session_id) <= 64:
            ttl = await self._redis.ttl(GUEST_SESSION_KEY.format(guest_session_id))
        if ttl < 0:  # -2: no such key, -1: key without expiry (never created by us)
            raise AppError("GUEST_SESSION_INVALID", "Unknown or expired guest session")
        return self._clock() + timedelta(seconds=ttl)

    # ------------------------------------------------------------------ conversations

    async def create_conversation(self, actor: ChatActor, context: ChatContext) -> ConversationOut:
        page = await self._page_context(actor, context.product_slug)
        async with self._uow_factory() as uow:
            conversation = await ConversationRepository(uow.session).add(
                Conversation(
                    user_id=actor.user_id,
                    guest_session_id=actor.guest_session_id,
                    actor_role=actor.role,
                )
            )
            out = ConversationOut(
                id=conversation.id, created_at=conversation.created_at, page_context=page
            )
            await uow.commit()
        if page is not None:
            await self._runner.set_page_context(out.id, actor.role, page)
        return out

    async def list_conversations(self, actor: ChatActor) -> list[ConversationOut]:
        # DTOs are built inside the unit of work: leaving it rolls back, which expires ORM objects.
        async with self._uow_factory() as uow:
            conversations = await ConversationRepository(uow.session).list_for(actor)
            return [ConversationOut(id=c.id, created_at=c.created_at) for c in conversations]

    async def list_messages(self, conversation_id: UUID, actor: ChatActor) -> list[MessageOut]:
        async with self._uow_factory() as uow:
            await self._owned(ConversationRepository(uow.session), conversation_id, actor)
            messages = await ChatMessageRepository(uow.session).list_for(conversation_id)
            return [
                MessageOut(
                    id=m.id,
                    role=MessageRole(m.role),
                    content=m.content,
                    cards=m.cards,
                    created_at=m.created_at,
                )
                for m in messages
            ]

    # ------------------------------------------------------------------ one turn (B7 3-4)

    async def send(
        self, conversation_id: UUID, actor: ChatActor, content: str
    ) -> AsyncIterator[ChatEvent]:
        now = self._clock()
        limits, idle = await self._limits(), await self._idle()
        async with self._uow_factory() as uow:
            conversations = ConversationRepository(uow.session)
            conversation = await self._owned(conversations, conversation_id, actor)
            last = await conversations.last_message_at(conversation.id) or conversation.created_at
            if now - last > idle:
                raise AppError("CONVERSATION_CLOSED", "Conversation idle for too long")
            await uow.advisory_lock(_actor_lock_key(actor))
            messages = ChatMessageRepository(uow.session)
            used = await messages.count_user_messages(actor, usage_window_start(actor.role, now))
            try:
                self._policy.check(actor, used, limits)
            except ChatLimitReached as exc:
                reset_at = await self._reset_at(actor, now)
                raise AppError(
                    "CHAT_LIMIT_REACHED",
                    str(exc),
                    extensions={"reset_at": reset_at.isoformat()},
                ) from exc
            conversation_id, user_message_id = conversation.id, uuid4()
            await messages.add(
                ChatMessage(
                    id=user_message_id,
                    conversation_id=conversation_id,
                    role=MessageRole.USER,
                    content=content,
                )
            )
            await uow.commit()
        async for event in self._supersede(conversation_id, actor):
            yield event

        async def blocked(flag: str, trace_id: str) -> None:
            # B7 6-3: the message is kept with its flag and still counts toward the limit.
            await self._flag_message(user_message_id, flag, trace_id)

        def events(trace_id: str) -> AsyncIterator[ChatEvent]:
            return self._runner.stream(conversation_id, actor, AgentInput(content, trace_id))

        async for event in assistant_turn(self._uow_factory, conversation_id, events, blocked):
            yield event

    async def _supersede(self, conversation_id: UUID, actor: ChatActor) -> AsyncIterator[ChatEvent]:
        """A new message expires the action still waiting and closes its card (B7 2-6)."""
        async with self._uow_factory() as uow:
            actions = PendingActionRepository(uow.session)
            action = await actions.get_open(conversation_id)
            if action is None:
                return
            action_id = action.id
            await actions.mark(action_id, ActionStatus.EXPIRED, self._clock())
            await uow.commit()
        pending = await self._runner.pending_action(conversation_id, actor.role)
        if pending is not None:
            async for _ in self._runner.resume(conversation_id, actor, "superseded"):
                pass  # writes the "skipped" result and ends without a model call
        yield ChatEvent(
            "action.result",
            {
                "action_id": str(action_id),
                "status": ActionStatus.EXPIRED.value,
                "summary": pending["summary"] if pending else "",
            },
        )

    async def _flag_message(self, message_id: UUID, flag: str, trace_id: str) -> None:
        async with self._uow_factory() as uow:
            await ChatMessageRepository(uow.session).set_flag(message_id, flag, trace_id)
            await uow.commit()

    # ------------------------------------------------------------------ settings (B5 7-2)

    async def _limits(self) -> ChatLimits:
        default = self._default_limits
        get = self._settings.get
        return ChatLimits(
            guest_session=await get("chat.guest_session_limit", default.guest_session),
            customer_daily=await get("chat.customer_daily_limit", default.customer_daily),
            staff_daily=await get("chat.staff_daily_limit", default.staff_daily),
        )

    async def _idle(self) -> timedelta:
        days = await self._settings.get("chat.conversation_idle_days", self._default_idle_days)
        return timedelta(days=days)

    # ------------------------------------------------------------------ helpers

    async def _owned(
        self, repo: ConversationRepository, conversation_id: UUID, actor: ChatActor
    ) -> Conversation:
        conversation = await repo.get(conversation_id)
        if conversation is None or not actor.owns(
            user_id=conversation.user_id, guest_session_id=conversation.guest_session_id
        ):
            raise AppError("NOT_FOUND", "Conversation not found")  # never reveal existence
        return conversation

    async def _page_context(self, actor: ChatActor, slug: str | None) -> PageContext | None:
        """Unknown or hidden product -> no page context, not an error (B7 2-3)."""
        if slug is None:
            return None
        try:
            product = await self._core.request("GET", f"/products/{slug}", actor.access_token)
        except AppError as exc:
            if exc.code == "NOT_FOUND":  # unknown, or hidden (the public API never serves it)
                return None
            raise
        return PageContext(product_slug=product["slug"], product_name=product["name"])

    async def _reset_at(self, actor: ChatActor, now: datetime) -> datetime:
        if actor.role is Role.GUEST:
            assert actor.guest_session_id is not None
            return await self.guest_session_expires_at(actor.guest_session_id)
        return next_local_midnight(now)
