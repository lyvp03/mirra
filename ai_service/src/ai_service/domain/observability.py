"""Values of the admin trace viewer (UC28) and the usage summary (UC26)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from ai_service.domain.chat import VN_TZ


@dataclass(frozen=True)
class ConversationFilter:
    user_id: UUID | None = None
    start: date | None = None  # Vietnam calendar days, both included
    end: date | None = None
    flagged: bool = False  # only conversations with a guardrail flag


def day_range(start: date | None, end: date | None) -> tuple[datetime | None, datetime | None]:
    """[first moment, first moment after) of the Vietnam days start..end."""
    first = datetime.combine(start, time(), tzinfo=VN_TZ) if start else None
    after = datetime.combine(end + timedelta(days=1), time(), tzinfo=VN_TZ) if end else None
    return first, after


@dataclass(frozen=True)
class TraceSpan:
    """One observation of a turn: a model call, a tool, a guardrail check."""

    id: str
    parent_id: str | None
    type: str  # GENERATION, TOOL, GUARDRAIL, AGENT, ...
    name: str | None
    started_at: datetime
    latency_ms: int | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    level: str | None = None
    status_message: str | None = None
    input: Any = None
    output: Any = None


@dataclass(frozen=True)
class TraceDetail:
    trace_id: str
    url: str | None  # to open it in Langfuse
    spans: list[TraceSpan]  # oldest first
