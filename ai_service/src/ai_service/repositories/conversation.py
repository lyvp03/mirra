"""Conversation, ChatMessage and PendingAction repositories (B6 4-1). They never commit."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ai_service.domain.chat import ActionStatus, ChatActor, MessageRole
from ai_service.domain.roles import Role
from ai_service.models.conversation import ChatMessage, Conversation, PendingAction


def _owned_by(actor: ChatActor):
    if actor.role is Role.GUEST:
        return Conversation.guest_session_id == actor.guest_session_id
    return Conversation.user_id == actor.user_id


class ConversationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, conversation: Conversation) -> Conversation:
        self._session.add(conversation)
        await self._session.flush()
        await self._session.refresh(conversation)  # server-side created_at
        return conversation

    async def get(self, id: UUID) -> Conversation | None:
        return await self._session.get(Conversation, id)

    async def list_for(self, actor: ChatActor) -> list[Conversation]:
        result = await self._session.scalars(
            select(Conversation).where(_owned_by(actor)).order_by(Conversation.created_at.desc())
        )
        return list(result)

    async def last_message_at(self, id: UUID) -> datetime | None:
        return await self._session.scalar(
            select(func.max(ChatMessage.created_at)).where(ChatMessage.conversation_id == id)
        )

    async def find_idle_before(self, before: datetime) -> list[UUID]:
        """Conversations whose last activity (message or creation) is older than `before`."""
        last = func.coalesce(func.max(ChatMessage.created_at), Conversation.created_at)
        result = await self._session.scalars(
            select(Conversation.id)
            .outerjoin(ChatMessage, ChatMessage.conversation_id == Conversation.id)
            .group_by(Conversation.id)
            .having(last < before)
        )
        return list(result)


class ChatMessageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, message: ChatMessage) -> ChatMessage:
        self._session.add(message)
        await self._session.flush()
        return message

    async def set_flag(self, message_id: UUID, flag: str, trace_id: str | None = None) -> None:
        """Mark a message the guardrail blocked (B4 guardrail_flag) and link its trace."""
        await self._session.execute(
            update(ChatMessage)
            .where(ChatMessage.id == message_id)
            .values(guardrail_flag=flag, trace_id=trace_id)
        )

    async def list_for(self, conversation_id: UUID) -> list[ChatMessage]:
        result = await self._session.scalars(
            select(ChatMessage)
            .where(ChatMessage.conversation_id == conversation_id)
            .order_by(ChatMessage.created_at, ChatMessage.id)
        )
        return list(result)

    async def count_user_messages(self, actor: ChatActor, since: datetime | None) -> int:
        """USER messages of this actor across all their conversations (B6: limits are per actor).

        `since=None` counts everything (a guest's whole session, plan D3). Blocked messages count
        too (B7 6-3), because they are stored as USER rows with a guardrail flag.
        """
        query = (
            select(func.count())
            .select_from(ChatMessage)
            .join(Conversation, Conversation.id == ChatMessage.conversation_id)
            .where(_owned_by(actor), ChatMessage.role == MessageRole.USER)
        )
        if since is not None:
            query = query.where(ChatMessage.created_at >= since)
        return int(await self._session.scalar(query) or 0)


class PendingActionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, id: UUID) -> PendingAction | None:
        return await self._session.get(PendingAction, id)

    async def get_pending(self, id: UUID) -> PendingAction | None:
        action = await self.get(id)
        return action if action and action.status == ActionStatus.PENDING else None

    async def get_open(self, conversation_id: UUID) -> PendingAction | None:
        """The PENDING action of a conversation, past its expiry or not (B7 2-6)."""
        return await self._session.scalar(
            select(PendingAction).where(
                PendingAction.conversation_id == conversation_id,
                PendingAction.status == ActionStatus.PENDING,
            )
        )

    async def upsert(self, action: PendingAction) -> datetime:
        """Insert once: recording the same interrupt again changes nothing (B7 3-3).

        Returns the stored `expires_at`.
        """
        statement = insert(PendingAction).values(
            id=action.id,
            conversation_id=action.conversation_id,
            tool_name=action.tool_name,
            args=action.args,
            status=action.status,
            expires_at=action.expires_at,
        )
        await self._session.execute(statement.on_conflict_do_nothing(index_elements=["id"]))
        stored = await self._session.scalar(
            select(PendingAction.expires_at).where(PendingAction.id == action.id)
        )
        assert stored is not None
        return stored

    async def mark(self, id: UUID, status: ActionStatus, decided_at: datetime) -> bool:
        """Decide a PENDING action. False when it was already decided (plan D5)."""
        result = await self._session.execute(
            update(PendingAction)
            .where(PendingAction.id == id, PendingAction.status == ActionStatus.PENDING)
            .values(status=status, decided_at=decided_at)
            .returning(PendingAction.id)
        )
        return result.scalar_one_or_none() is not None
