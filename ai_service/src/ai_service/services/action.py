"""ActionService (B6 4-1, UC16): the user confirms or rejects a waiting write action.

Every check that can fail with an HTTP error runs before the first event, like ChatService.send,
so those errors are problem+json and not a half-open stream (B5 5-2).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from ai_service.agent.runner import AgentRunner, Decision
from ai_service.core.errors import AppError
from ai_service.core.uow import UnitOfWork
from ai_service.domain.chat import ActionStatus, ChatActor, ChatEvent
from ai_service.repositories.conversation import ConversationRepository, PendingActionRepository
from ai_service.services.turn import assistant_turn

_STATUS: dict[Decision, ActionStatus] = {
    "approved": ActionStatus.CONFIRMED,
    "rejected": ActionStatus.REJECTED,
}


class ActionService:
    def __init__(
        self,
        uow_factory: Callable[[], UnitOfWork],
        runner: AgentRunner,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._uow_factory = uow_factory
        self._runner = runner
        self._clock = clock

    async def confirm(self, action_id: UUID, actor: ChatActor) -> AsyncIterator[ChatEvent]:
        async for event in self._decide(action_id, actor, "approved"):
            yield event

    async def reject(self, action_id: UUID, actor: ChatActor) -> AsyncIterator[ChatEvent]:
        async for event in self._decide(action_id, actor, "rejected"):
            yield event

    async def _decide(
        self, action_id: UUID, actor: ChatActor, decision: Decision
    ) -> AsyncIterator[ChatEvent]:
        conversation_id = await self._open_action(action_id, actor)
        pending = await self._waiting(conversation_id, actor, action_id)
        status = _STATUS[decision]
        async with self._uow_factory() as uow:
            # Conditional update: of two clicks, or a click racing a new message, one wins.
            if not await PendingActionRepository(uow.session).mark(
                action_id, status, self._clock()
            ):
                raise AppError("ACTION_ALREADY_DECIDED", "This action was already decided")
            await uow.commit()
        if decision == "rejected":
            yield ChatEvent(
                "action.result",
                {
                    "action_id": str(action_id),
                    "status": status.value,
                    "summary": pending["summary"],
                },
            )

        def events(trace_id: str) -> AsyncIterator[ChatEvent]:
            # The actor's token of THIS request is what the tool runs with (B7 2-6).
            return self._runner.resume(conversation_id, actor, decision, trace_id)

        async for event in assistant_turn(self._uow_factory, conversation_id, events):
            yield event

    async def _open_action(self, action_id: UUID, actor: ChatActor) -> UUID:
        """The conversation of an action that is the actor's, still pending and in time."""
        async with self._uow_factory() as uow:
            action = await PendingActionRepository(uow.session).get(action_id)
            conversation = action and await ConversationRepository(uow.session).get(
                action.conversation_id
            )
            if not conversation or not actor.owns(
                user_id=conversation.user_id, guest_session_id=conversation.guest_session_id
            ):
                raise AppError("NOT_FOUND", "Action not found")  # never reveal existence
            assert action is not None
            expired = action.status == ActionStatus.PENDING and action.expires_at <= self._clock()
            if expired or action.status == ActionStatus.EXPIRED:
                # Left PENDING: the graph waits until the next message (B7 2-6).
                raise AppError("ACTION_EXPIRED", "The confirmation window has passed")
            if action.status != ActionStatus.PENDING:
                raise AppError("ACTION_ALREADY_DECIDED", f"Action is {action.status}")
            return action.conversation_id

    async def _waiting(
        self, conversation_id: UUID, actor: ChatActor, action_id: UUID
    ) -> dict[str, Any]:
        pending = await self._runner.pending_action(conversation_id, actor.role)
        if pending is None or pending["action_id"] != str(action_id):
            raise AppError("ACTION_EXPIRED", "The assistant is no longer waiting for this action")
        return pending
