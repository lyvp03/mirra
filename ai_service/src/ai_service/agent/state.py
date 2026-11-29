"""Graph state and run context (B7 2-3).

AgentState is checkpointed. AgentContext is passed per run (LangGraph `context_schema`) and is
never checkpointed, which keeps the user's access token out of the database (BR17).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated, NotRequired, TypedDict
from uuid import UUID

from langchain_core.messages import AnyMessage
from langgraph.graph import add_messages

from ai_service.domain.chat import PageContext
from ai_service.domain.roles import Role


class AgentState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    page_context: NotRequired[PageContext | None]


@dataclass(frozen=True)
class AgentContext:
    conversation_id: UUID
    role: Role
    user_id: UUID | None
    guest_session_id: str | None
    access_token: str | None = field(repr=False)
    trace_id: str
