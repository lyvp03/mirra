"""AS-01: chat limits (B5 7-2, agreed values 6-2), ChatActor rules, usage windows (D3, D4, D7)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from ai_service.domain.chat import (
    ChatActor,
    ChatLimitPolicy,
    ChatLimitReached,
    ChatLimits,
    usage_window_start,
)
from ai_service.domain.roles import Role

LIMITS = ChatLimits(guest_session=20, customer_daily=50, staff_daily=200)


def actor(role: Role) -> ChatActor:
    if role is Role.GUEST:
        return ChatActor(role=role, guest_session_id="g" * 43)
    return ChatActor(role=role, user_id=uuid4(), access_token="token")


@pytest.mark.parametrize(
    ("role", "limit"),
    [
        (Role.GUEST, 20),
        (Role.CUSTOMER, 50),
        (Role.STAFF, 200),
        (Role.ADMIN, 200),  # D4: Admin shares chat.staff_daily_limit
    ],
)
def test_as01_limit_per_role(role: Role, limit: int) -> None:
    policy = ChatLimitPolicy()
    policy.check(actor(role), used=limit - 1, limits=LIMITS)  # the last allowed message
    with pytest.raises(ChatLimitReached) as exc:
        policy.check(actor(role), used=limit, limits=LIMITS)
    assert exc.value.limit == limit


def test_as01_guest_window_is_the_whole_session() -> None:
    assert usage_window_start(Role.GUEST, datetime(2026, 11, 28, 10, tzinfo=UTC)) is None


@pytest.mark.parametrize(
    ("now_utc", "expected_utc"),
    [
        # 10:00 UTC = 17:00 in Vietnam -> window started 00:00 VN = 17:00 UTC the day before.
        (datetime(2026, 11, 28, 10, 0, tzinfo=UTC), datetime(2026, 11, 27, 17, 0, tzinfo=UTC)),
        # 17:30 UTC = 00:30 VN on the 29th -> a new day already started.
        (datetime(2026, 11, 28, 17, 30, tzinfo=UTC), datetime(2026, 11, 28, 17, 0, tzinfo=UTC)),
    ],
)
def test_as01_daily_window_starts_at_vietnam_midnight(now_utc, expected_utc) -> None:
    start = usage_window_start(Role.CUSTOMER, now_utc)
    assert start == expected_utc


def test_actor_identity_rules() -> None:
    with pytest.raises(ValueError, match="guest_session_id"):
        ChatActor(role=Role.GUEST)
    with pytest.raises(ValueError, match="user_id"):
        ChatActor(role=Role.CUSTOMER, access_token="t")


def test_actor_owns_only_its_own_conversations() -> None:
    customer = actor(Role.CUSTOMER)
    guest = actor(Role.GUEST)
    assert customer.owns(user_id=customer.user_id, guest_session_id=None)
    assert not customer.owns(user_id=uuid4(), guest_session_id=None)
    assert guest.owns(user_id=None, guest_session_id=guest.guest_session_id)
    assert not guest.owns(user_id=None, guest_session_id="other")
    assert not guest.owns(user_id=customer.user_id, guest_session_id=None)
