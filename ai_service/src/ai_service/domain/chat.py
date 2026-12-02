"""Chat domain (B6 4-1, B7 2-3): actors, limits, usage windows, page context, stream events."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from enum import StrEnum
from typing import Any, TypedDict
from uuid import UUID
from zoneinfo import ZoneInfo

from ai_service.domain.roles import Role

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")  # daily limits reset at local midnight (plan D7)


class MessageRole(StrEnum):
    USER = "USER"
    ASSISTANT = "ASSISTANT"


@dataclass(frozen=True)
class ChatActor:
    """Who is chatting. The access token is the current request's (BR17), never stored."""

    role: Role
    user_id: UUID | None = None
    guest_session_id: str | None = None
    access_token: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if self.role is Role.GUEST and not self.guest_session_id:
            raise ValueError("A guest actor needs a guest_session_id")
        if self.role is not Role.GUEST and self.user_id is None:
            raise ValueError("A signed-in actor needs a user_id")

    def owns(self, *, user_id: UUID | None, guest_session_id: str | None) -> bool:
        if self.role is Role.GUEST:
            return user_id is None and guest_session_id == self.guest_session_id
        return user_id is not None and user_id == self.user_id


@dataclass(frozen=True)
class ChatLimits:
    guest_session: int
    customer_daily: int
    staff_daily: int  # Staff and Admin (plan D4)

    def for_role(self, role: Role) -> int:
        if role is Role.GUEST:
            return self.guest_session
        if role is Role.CUSTOMER:
            return self.customer_daily
        return self.staff_daily


class ActionStatus(StrEnum):
    """pending_actions.status (B4, state diagram B7 2-6)."""

    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class ChatLimitReached(Exception):
    def __init__(self, limit: int) -> None:
        super().__init__(f"Chat limit of {limit} messages reached")
        self.limit = limit


class ChatLimitPolicy:
    def check(self, actor: ChatActor, used: int, limits: ChatLimits) -> None:
        """`used` = USER messages already sent in the current window."""
        limit = limits.for_role(actor.role)
        if used >= limit:
            raise ChatLimitReached(limit)


def usage_window_start(role: Role, now: datetime) -> datetime | None:
    """Start of the counting window: None for a guest (the whole session), else local midnight."""
    if role is Role.GUEST:
        return None
    local_midnight = datetime.combine(now.astimezone(VN_TZ).date(), time(), tzinfo=VN_TZ)
    return local_midnight.astimezone(now.tzinfo)


def next_local_midnight(now: datetime) -> datetime:
    """reset_at of a daily limit (plan D7)."""
    tomorrow = now.astimezone(VN_TZ).date() + timedelta(days=1)
    return datetime.combine(tomorrow, time(), tzinfo=VN_TZ)


class PageContext(TypedDict):
    """The product page the chat was opened from (B7 2-3). Stored in graph state."""

    product_slug: str
    product_name: str


@dataclass(frozen=True)
class ChatEvent:
    """One SSE event: `type` is the event name, `data` its JSON body (B5 5-2)."""

    type: str
    data: dict[str, Any]


def action_result(action_id: str, status: ActionStatus, summary: str, *, ok: bool) -> ChatEvent:
    """`action.result`, the event that closes a confirmation card (B5 5-2, ADR 0021):

        {"action_id": str, "status": "CONFIRMED" | "REJECTED" | "EXPIRED", "ok": bool,
         "summary": str}

    `ok` is true only when the write ran and core accepted it: a confirmed write core refused is
    CONFIRMED with `ok: false` (its summary then starts with "Không thực hiện được: "); a
    rejected or expired action wrote nothing, so `ok` is false there too.
    """
    data = {"action_id": action_id, "status": status.value, "ok": ok, "summary": summary}
    return ChatEvent("action.result", data)
