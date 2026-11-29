"""CheckpointCleanupJob (B6 4-1, B7 3-6), run every night by ai-worker.

1. Closed conversations (no message for `chat.conversation_idle_days`): their open action becomes
   EXPIRED and their thread is deleted. Messages and cards stay in `chat_messages`.
2. Every other thread keeps only its newest checkpoint, which is enough to continue or resume.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver

from ai_service.core.settings_provider import SettingsProvider
from ai_service.core.uow import UnitOfWork
from ai_service.domain.chat import ActionStatus
from ai_service.repositories.checkpoint import CheckpointRepository
from ai_service.repositories.conversation import ConversationRepository, PendingActionRepository

logger = logging.getLogger(__name__)

IDLE_DAYS_SETTING = "chat.conversation_idle_days"


class CheckpointCleanupJob:
    def __init__(
        self,
        checkpointer: BaseCheckpointSaver,
        uow_factory: Callable[[], UnitOfWork],
        settings: SettingsProvider,
        *,
        default_idle_days: int = 7,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._checkpointer = checkpointer
        self._uow_factory = uow_factory
        self._settings = settings
        self._default_idle_days = default_idle_days
        self._clock = clock

    async def run(self) -> None:
        closed = await self._close()
        for conversation_id in closed:
            await self._checkpointer.adelete_thread(str(conversation_id))
        async with self._uow_factory() as uow:
            pruned = await CheckpointRepository(uow.session).keep_latest()
            await uow.commit()
        logger.info("Checkpoint cleanup: %d closed threads, %d pruned", len(closed), pruned)

    async def _close(self) -> list[UUID]:
        days = await self._settings.get(IDLE_DAYS_SETTING, self._default_idle_days)
        now = self._clock()
        async with self._uow_factory() as uow:
            closed = await ConversationRepository(uow.session).find_idle_before(
                now - timedelta(days=days)
            )
            actions = PendingActionRepository(uow.session)
            for conversation_id in closed:
                if action := await actions.get_open(conversation_id):
                    await actions.mark(action.id, ActionStatus.EXPIRED, now)
            await uow.commit()
        return closed
