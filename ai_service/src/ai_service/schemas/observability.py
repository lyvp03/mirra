"""Trace viewer (B5 4-1) and usage summary (B5 4-3) DTOs. AI costs are in USD."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from ai_service.domain.observability import TraceDetail


class ConversationRow(BaseModel):
    id: UUID
    actor_role: str
    user_id: UUID | None  # null for a guest; the guest session id is never returned
    created_at: datetime
    last_message_at: datetime | None
    message_count: int
    cost_usd: float
    guardrail_flags: list[str]


class ConversationPage(BaseModel):  # B5 1-3
    items: list[ConversationRow]
    page: int
    page_size: int
    total: int


class MessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    guardrail_flag: str | None
    trace_id: str | None
    cards: list[dict[str, Any]] | None
    created_at: datetime


class ActionRecordOut(BaseModel):
    id: UUID
    tool_name: str
    args: dict[str, Any]
    status: str
    expires_at: datetime
    decided_at: datetime | None
    created_at: datetime


class FeatureCostOut(BaseModel):
    feature: str
    units: int
    cost_usd: float


class ConversationDetail(BaseModel):
    conversation: ConversationRow
    messages: list[MessageOut]
    actions: list[ActionRecordOut]
    costs: list[FeatureCostOut]
    traces: list[TraceDetail]
    traces_available: bool  # false: Langfuse could not be read (B2 UC28)


class JobKindUsage(BaseModel):
    kind: str
    total: int
    completed: int
    failed: int
    success_rate: float | None  # of the finished jobs


class RoleCount(BaseModel):
    role: str
    count: int


class DayCostOut(BaseModel):
    date: date
    cost_usd: float


class BudgetOut(BaseModel):
    """This month's spending against `ai.budget_usd_month` (NFR13)."""

    spent_usd: float
    cap_usd: float
    ratio: float
    warning: bool  # from 80 %


class TryOnPair(BaseModel):
    """One customer's completed try-ons of the period: core joins them with the orders placed
    after `first_at` for the try-on conversion rate (plan c9 D17)."""

    user_id: UUID
    variant_ids: list[UUID]  # distinct, in the order first tried
    first_at: datetime  # when the first of them completed


class AiUsage(BaseModel):
    start: date
    end: date
    tryon_jobs: list[JobKindUsage]
    webcam_seconds: int
    conversations: list[RoleCount]
    costs: list[FeatureCostOut]
    by_day: list[DayCostOut]
    budget: BudgetOut
    tryon_pairs: list[TryOnPair] = []  # at most MAX_TRYON_PAIRS (user, variant) pairs
