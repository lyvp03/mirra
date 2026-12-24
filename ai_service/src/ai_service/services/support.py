"""SupportService (ADR 0046): the support code of a conversation and the Staff lookup."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from ai_service.core.errors import AppError, FieldError
from ai_service.core.uow import UnitOfWork
from ai_service.domain.chat import ChatActor, MessageRole
from ai_service.domain.roles import Role
from ai_service.domain.support import (
    ActionRecord,
    InvalidSupportCode,
    MessageRecord,
    build_facts,
    display,
    new_code,
    normalise,
)
from ai_service.repositories.conversation import (
    ChatMessageRepository,
    ConversationRepository,
    PendingActionRepository,
)
from ai_service.schemas.chat import MessageOut
from ai_service.schemas.support import (
    SupportCodeOut,
    SupportConversationInfo,
    SupportConversationOut,
    SupportFactsOut,
)

ATTEMPTS = 3  # a collision needs ~1e6 codes in use to be likely; three draws are plenty
_BACK_OFFICE = (Role.STAFF.value, Role.ADMIN.value)


class SupportService:
    def __init__(
        self, uow_factory: Callable[[], UnitOfWork], make_code: Callable[[], str] = new_code
    ) -> None:
        self._uow_factory = uow_factory
        self._make_code = make_code

    async def issue_code(self, conversation_id: UUID, actor: ChatActor) -> SupportCodeOut:
        """The owner's code for this conversation, made on the first call (idempotent)."""
        for _ in range(ATTEMPTS):
            try:
                async with self._uow_factory() as uow:
                    repo = ConversationRepository(uow.session)
                    conversation = await repo.get(conversation_id)
                    if conversation is None or not actor.owns(
                        user_id=conversation.user_id,
                        guest_session_id=conversation.guest_session_id,
                    ):
                        raise AppError("NOT_FOUND", "Conversation not found")  # never reveal it
                    if conversation.actor_role in _BACK_OFFICE:
                        # Staff and Admin are the people the code would reach (plan 4.5).
                        raise AppError("FORBIDDEN", "Back-office conversations have no code")
                    code = conversation.support_code or await repo.set_support_code(
                        conversation_id, self._make_code()
                    )
                    await uow.commit()
            except IntegrityError:
                continue  # the code drawn belongs to another conversation: draw again
            assert code is not None
            return SupportCodeOut(code=display(code))
        raise AppError("INTERNAL_ERROR", "Could not draw a free support code")

    async def lookup(self, typed: str) -> SupportConversationOut:
        """The conversation a code names, for Staff and Admin (the route checks the role)."""
        try:
            code = normalise(typed)
        except InvalidSupportCode:
            raise AppError(
                "VALIDATION_ERROR",
                "A support code is 8 characters, e.g. ABCD-2345",
                errors=[FieldError("code", "8 characters of 0-9 and A-Z without I, L, O, U")],
            ) from None
        async with self._uow_factory() as uow:
            conversation = await ConversationRepository(uow.session).find_by_support_code(code)
            if conversation is None or conversation.actor_role in _BACK_OFFICE:
                raise AppError("NOT_FOUND", "No conversation has this code")
            messages = await ChatMessageRepository(uow.session).list_for(conversation.id)
            actions = await PendingActionRepository(uow.session).list_for(conversation.id)
            facts = build_facts(
                [MessageRecord(m.role, m.content, m.cards) for m in messages],
                [ActionRecord(a.tool_name, a.args, a.status) for a in actions],
            )
            return SupportConversationOut(
                code=display(code),
                conversation=SupportConversationInfo(
                    actor_role=conversation.actor_role,  # type: ignore[arg-type]
                    user_id=conversation.user_id,
                    created_at=conversation.created_at,
                    last_message_at=messages[-1].created_at if messages else None,
                    message_count=len(messages),
                ),
                facts=SupportFactsOut.model_validate(facts, from_attributes=True),
                messages=[
                    MessageOut(
                        id=m.id,
                        role=MessageRole(m.role),
                        content=m.content,
                        cards=m.cards,
                        created_at=m.created_at,
                    )
                    for m in messages
                ],
            )
