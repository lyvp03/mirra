"""Conversation, ChatMessage and PendingAction repositories (B6 4-1). They never commit."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ai_service.domain.chat import ActionStatus, ChatActor, MessageRole
from ai_service.domain.observability import ConversationFilter, day_range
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

    async def search(
        self, f: ConversationFilter, page: int, page_size: int
    ) -> tuple[list[Conversation], int]:
        """Newest first, for the admin trace viewer (UC28)."""
        conditions = []
        if f.user_id is not None:
            conditions.append(Conversation.user_id == f.user_id)
        first, after = day_range(f.start, f.end)
        if first is not None:
            conditions.append(Conversation.created_at >= first)
        if after is not None:
            conditions.append(Conversation.created_at < after)
        if f.flagged:
            conditions.append(
                exists().where(
                    ChatMessage.conversation_id == Conversation.id,
                    ChatMessage.guardrail_flag.is_not(None),
                )
            )
        total = await self._session.scalar(
            select(func.count()).select_from(Conversation).where(*conditions)
        )
        found = await self._session.scalars(
            select(Conversation)
            .where(*conditions)
            .order_by(Conversation.created_at.desc(), Conversation.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return list(found), int(total or 0)

    async def message_stats(
        self, ids: Sequence[UUID]
    ) -> dict[UUID, tuple[int, datetime | None, list[str]]]:
        """(message count, last message, guardrail flags) of each conversation with messages."""
        flags = func.array_remove(func.array_agg(ChatMessage.guardrail_flag.distinct()), None)
        rows = await self._session.execute(
            select(
                ChatMessage.conversation_id,
                func.count(),
                func.max(ChatMessage.created_at),
                flags,
            )
            .where(ChatMessage.conversation_id.in_(ids))
            .group_by(ChatMessage.conversation_id)
        )
        return {id: (count, last, sorted(found)) for id, count, last, found in rows}

    async def find_by_support_code(self, code: str) -> Conversation | None:
        """`code` in its stored form (domain.support.normalise)."""
        return await self._session.scalar(
            select(Conversation).where(Conversation.support_code == code)
        )

    async def set_support_code(self, id: UUID, code: str) -> str | None:
        """Give the conversation `code` unless it has one; returns the code it now has.

        One UPDATE, so two requests at once agree on the first code written. A code already used
        by another conversation raises IntegrityError (the UNIQUE constraint).
        """
        await self._session.execute(
            update(Conversation)
            .where(Conversation.id == id, Conversation.support_code.is_(None))
            .values(support_code=code)
        )
        return await self._session.scalar(
            select(Conversation.support_code).where(Conversation.id == id)
        )

    async def count_by_role(self, first: datetime, after: datetime) -> list[tuple[str, int]]:
        rows = await self._session.execute(
            select(Conversation.actor_role, func.count())
            .where(Conversation.created_at >= first, Conversation.created_at < after)
            .group_by(Conversation.actor_role)
            .order_by(Conversation.actor_role)
        )
        return [(role, count) for role, count in rows]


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

    async def list_for(self, conversation_id: UUID) -> list[PendingAction]:
        result = await self._session.scalars(
            select(PendingAction)
            .where(PendingAction.conversation_id == conversation_id)
            .order_by(PendingAction.created_at, PendingAction.id)
        )
        return list(result)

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
