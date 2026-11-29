"""TraceService (B6 4-5, UC28): conversations for the admin, with their Langfuse traces."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from uuid import UUID

from ai_service.adapters.trace_store import TraceStore
from ai_service.core.errors import AppError
from ai_service.core.uow import UnitOfWork
from ai_service.domain.observability import ConversationFilter, TraceDetail
from ai_service.models.conversation import Conversation
from ai_service.repositories.ai_cost_record import AICostRecordRepository
from ai_service.repositories.conversation import (
    ChatMessageRepository,
    ConversationRepository,
    PendingActionRepository,
)
from ai_service.schemas.observability import (
    ActionRecordOut,
    ConversationDetail,
    ConversationPage,
    ConversationRow,
    FeatureCostOut,
    MessageOut,
)

PAGE_SIZE = 20  # B5 1-3
MAX_TRACES = 20  # newest turns of one conversation
TRACE_CONCURRENCY = 5


class TraceService:
    def __init__(self, uow_factory: Callable[[], UnitOfWork], traces: TraceStore) -> None:
        self._uow_factory = uow_factory
        self._traces = traces

    async def list_conversations(
        self, f: ConversationFilter, page: int, page_size: int = PAGE_SIZE
    ) -> ConversationPage:
        async with self._uow_factory() as uow:
            found, total = await ConversationRepository(uow.session).search(f, page, page_size)
            rows = await _rows(uow, found)
        return ConversationPage(items=rows, page=page, page_size=page_size, total=total)

    async def detail(self, id: UUID) -> ConversationDetail:
        async with self._uow_factory() as uow:
            conversation = await ConversationRepository(uow.session).get(id)
            if conversation is None:
                raise AppError("NOT_FOUND", "Conversation not found")
            [row] = await _rows(uow, [conversation])
            messages = [
                MessageOut.model_validate(m, from_attributes=True)
                for m in await ChatMessageRepository(uow.session).list_for(id)
            ]
            actions = [
                ActionRecordOut.model_validate(a, from_attributes=True)
                for a in await PendingActionRepository(uow.session).list_for(id)
            ]
            costs = [
                FeatureCostOut(feature=c.feature, units=c.units, cost_usd=float(c.cost_usd))
                for c in await AICostRecordRepository(uow.session).sum_for_conversation(id)
            ]
        traces = await self._fetch([m.trace_id for m in messages if m.trace_id])
        return ConversationDetail(
            conversation=row,
            messages=messages,
            actions=actions,
            costs=costs,
            traces=traces,
            traces_available=bool(traces),
        )

    async def _fetch(self, trace_ids: Sequence[str]) -> list[TraceDetail]:
        """The traces that can be read, outside any database transaction."""
        newest = list(dict.fromkeys(trace_ids))[-MAX_TRACES:]
        limit = asyncio.Semaphore(TRACE_CONCURRENCY)

        async def one(trace_id: str) -> TraceDetail | None:
            async with limit:
                return await self._traces.fetch_trace(trace_id)

        return [t for t in await asyncio.gather(*(one(i) for i in newest)) if t is not None]


async def _rows(uow: UnitOfWork, conversations: list[Conversation]) -> list[ConversationRow]:
    ids = [c.id for c in conversations]
    stats = await ConversationRepository(uow.session).message_stats(ids)
    costs = await AICostRecordRepository(uow.session).totals_by_conversation(ids)
    rows = []
    for c in conversations:
        count, last, flags = stats.get(c.id, (0, None, []))
        rows.append(
            ConversationRow(
                id=c.id,
                actor_role=c.actor_role,
                user_id=c.user_id,
                created_at=c.created_at,
                last_message_at=last,
                message_count=count,
                cost_usd=float(costs.get(c.id, 0)),
                guardrail_flags=flags,
            )
        )
    return rows
