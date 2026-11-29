"""One assistant turn: run the agent, save what it said, forward events (B7 3-4).

Shared by ChatService (a new message) and ActionService (a confirm or reject), which differ only
in where the runner events come from.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from uuid import UUID, uuid4

from ai_service.agent.runner import GUARDRAIL_EVENT
from ai_service.core.errors import AppError
from ai_service.core.uow import UnitOfWork
from ai_service.domain.chat import ChatEvent, MessageRole
from ai_service.models.conversation import ChatMessage
from ai_service.repositories.conversation import ChatMessageRepository

logger = logging.getLogger(__name__)

# User-facing text of in-stream errors (Vietnamese). Internal details stay in the logs.
STREAM_ERROR_TEXT = {
    "LLM_UNAVAILABLE": "Trợ lý đang tạm thời không phản hồi, bạn thử lại sau ít phút nhé.",
    "AGENT_STEP_LIMIT": "Yêu cầu hơi phức tạp, bạn thử hỏi ngắn gọn hơn nhé.",
    # Plan D4 (the design gives no text): "Mirra" voice per B7 5-1.
    "GUARDRAIL_BLOCKED": (
        "Mirra chưa thể hỗ trợ yêu cầu này. Bạn thử hỏi về sản phẩm, size hoặc chính sách của "
        "Mirra nhé."
    ),
}
DEFAULT_STREAM_ERROR_TEXT = "Đã có lỗi xảy ra, bạn thử lại sau nhé."

Events = Callable[[str], AsyncIterator[ChatEvent]]  # trace_id -> runner events
OnInputBlocked = Callable[[str, str], Awaitable[None]]  # (flag, trace_id)


class _Answer:
    """What the assistant said in this turn, collected from the events."""

    def __init__(self) -> None:
        self.text: list[str] = []
        self.cards: list[dict[str, Any]] = []
        self.flag: str | None = None

    def take(self, event: ChatEvent) -> None:
        if event.type == "token":
            self.text.append(event.data["text"])
        elif event.type == "message.replace":
            self.text = [event.data["text"]]  # B7 6-5: the safe text is what gets saved
        elif event.type.startswith("card."):
            self.cards.append(event.data)


async def assistant_turn(
    uow_factory: Callable[[], UnitOfWork],
    conversation_id: UUID,
    events: Events,
    on_input_blocked: OnInputBlocked | None = None,
) -> AsyncIterator[ChatEvent]:
    """`message.start` ... then `message.end`, `action.pending` or `error` (B5 6-1)."""
    message_id, trace_id = uuid4(), uuid4().hex
    yield ChatEvent("message.start", {"message_id": str(message_id)})
    answer = _Answer()

    async def save() -> None:
        async with uow_factory() as uow:
            await ChatMessageRepository(uow.session).add(
                ChatMessage(
                    id=message_id,
                    conversation_id=conversation_id,
                    role=MessageRole.ASSISTANT,
                    content="".join(answer.text),
                    trace_id=trace_id,
                    guardrail_flag=answer.flag,
                    cards=answer.cards or None,
                )
            )
            await uow.commit()

    try:
        async for event in events(trace_id):
            if event.type == GUARDRAIL_EVENT:  # internal: never sent to the browser
                if event.data["stage"] == "input":
                    assert on_input_blocked is not None
                    await on_input_blocked(event.data["flag"], trace_id)
                    yield error_event("GUARDRAIL_BLOCKED")
                    return
                answer.flag = event.data["flag"]
                continue
            if event.type == "action.pending":
                if answer.text or answer.cards:  # saved first: this event closes the stream
                    await save()
                yield event
                return
            answer.take(event)
            yield event
    except AppError as exc:
        logger.warning("Chat turn %s failed: %s", trace_id, exc)
        yield error_event(exc.code)
        return
    except Exception:
        logger.exception("Chat turn %s failed unexpectedly", trace_id)
        yield error_event("INTERNAL_ERROR")
        return
    await save()
    yield ChatEvent("message.end", {"message_id": str(message_id)})


def error_event(code: str) -> ChatEvent:
    return ChatEvent(
        "error", {"code": code, "message": STREAM_ERROR_TEXT.get(code, DEFAULT_STREAM_ERROR_TEXT)}
    )
