"""ORD-03: OrderStateMachine over every (from, to, actor) of 8 x 8 x 4 plus the "(new)" rows:
allowed exactly as the table of B6 3-3-1 (plan C5 section 4), CANNOT_CANCEL vs
INVALID_TRANSITION, the side effects of each row."""

from __future__ import annotations

from itertools import product

import pytest

from core_api.domain.orders import (
    TRANSITIONS,
    ActorKind,
    CannotCancel,
    InvalidTransition,
    OrderStateMachine,
    OrderStatus,
    SideEffect,
)

S, A, E = OrderStatus, ActorKind, SideEffect
PLACED = (E.TAKE_STOCK, E.CREATE_PAYMENT, E.EMAIL_ORDER_PLACED)
GIVE_BACK_AND_REFUND = (E.GIVE_BACK_STOCK, E.REFUND_REQUIRED_IF_PAID)

# The plan's table, written out: (from, to) -> (actors, effects).
TABLE: dict[
    tuple[OrderStatus | None, OrderStatus], tuple[set[ActorKind], tuple[SideEffect, ...]]
] = {
    (None, S.AWAITING_PAYMENT): ({A.BUYER}, PLACED),
    (None, S.AWAITING_CONFIRMATION): ({A.BUYER}, PLACED),
    (S.AWAITING_PAYMENT, S.AWAITING_CONFIRMATION): ({A.SYSTEM}, (E.MARK_PAID, E.NOTIFY_PAYMENT)),
    (S.AWAITING_PAYMENT, S.CANCELLED): ({A.BUYER, A.SYSTEM}, (E.GIVE_BACK_STOCK,)),
    (S.AWAITING_CONFIRMATION, S.CONFIRMED): ({A.STAFF, A.ADMIN}, (E.REQUIRE_PHONE_CHECK,)),
    (S.AWAITING_CONFIRMATION, S.CANCELLED): ({A.BUYER, A.STAFF, A.ADMIN}, GIVE_BACK_AND_REFUND),
    (S.CONFIRMED, S.SHIPPING): ({A.STAFF, A.ADMIN}, (E.SAVE_TRACKING_NO,)),
    (S.CONFIRMED, S.CANCELLED): ({A.ADMIN}, GIVE_BACK_AND_REFUND),
    (S.SHIPPING, S.DELIVERED): ({A.STAFF, A.ADMIN}, (E.COD_PAID,)),
    (S.SHIPPING, S.CANCELLED): ({A.ADMIN}, (E.REFUND_REQUIRED_IF_PAID,)),  # no stock (B6 8)
    (S.SHIPPING, S.DELIVERY_FAILED): ({A.STAFF, A.ADMIN}, ()),
    (S.DELIVERY_FAILED, S.RETURNED): (
        {A.STAFF, A.ADMIN},
        (E.GIVE_BACK_STOCK_RETURNED, E.REFUND_REQUIRED_IF_PAID),
    ),
    (S.CANCELLED, S.AWAITING_CONFIRMATION): ({A.SYSTEM}, (E.RETAKE_STOCK_OR_REFUND,)),
}

FROM: list[OrderStatus | None] = [None, *OrderStatus]
TRIPLES = list(product(FROM, OrderStatus, ActorKind))


def label(triple) -> str:
    status, to, actor = triple
    return f"{'new' if status is None else status.value}->{to.value}:{actor.value}"


def test_ord03_the_table_has_the_thirteen_rows_of_b6_and_nothing_else() -> None:
    assert set(TRANSITIONS) == set(TABLE)
    for pair, (actors, effects) in TABLE.items():
        assert TRANSITIONS[pair].actors == frozenset(actors), pair
        assert TRANSITIONS[pair].effects == effects, pair


def test_ord03_every_triple_is_covered() -> None:
    assert len(TRIPLES) == 9 * 8 * 4  # 8 statuses and "(new)", 8 targets, 4 actors


@pytest.mark.parametrize("triple", TRIPLES, ids=label)
def test_ord03_can_is_exactly_the_table(triple) -> None:
    status, to, actor = triple
    allowed = (status, to) in TABLE and actor in TABLE[(status, to)][0]

    assert OrderStateMachine().can(status, to, actor) is allowed


@pytest.mark.parametrize("triple", TRIPLES, ids=label)
def test_ord03_transition_returns_the_effects_or_refuses(triple) -> None:
    status, to, actor = triple
    machine = OrderStateMachine()

    if (status, to) in TABLE and actor in TABLE[(status, to)][0]:
        assert machine.transition(status, to, actor) == list(TABLE[(status, to)][1])
    elif actor is A.BUYER and to is S.CANCELLED:
        with pytest.raises(CannotCancel) as refused:  # UC10 1a
            machine.transition(status, to, actor)
        assert refused.value.code == "CANNOT_CANCEL"
    else:
        with pytest.raises(InvalidTransition) as refused:
            machine.transition(status, to, actor)
        assert refused.value.code == "INVALID_TRANSITION"


def test_ord03_a_buyer_may_cancel_only_before_confirmation() -> None:
    machine = OrderStateMachine()
    cancellable = {s for s in OrderStatus if machine.can(s, S.CANCELLED, A.BUYER)}

    assert cancellable == {S.AWAITING_PAYMENT, S.AWAITING_CONFIRMATION}


def test_ord03_a_buyer_asking_for_anything_but_a_cancel_is_an_invalid_transition() -> None:
    with pytest.raises(InvalidTransition):
        OrderStateMachine().transition(S.AWAITING_CONFIRMATION, S.CONFIRMED, A.BUYER)


def test_ord03_cod_is_placed_awaiting_confirmation_and_vietqr_awaiting_payment() -> None:
    machine = OrderStateMachine()

    assert machine.transition(None, S.AWAITING_CONFIRMATION, A.BUYER) == list(PLACED)
    assert machine.transition(None, S.AWAITING_PAYMENT, A.BUYER) == list(PLACED)
    assert not any(
        machine.can(None, s, A.BUYER)
        for s in OrderStatus
        if s not in {S.AWAITING_PAYMENT, S.AWAITING_CONFIRMATION}
    )


def test_ord03_the_refusal_names_the_pair() -> None:
    with pytest.raises(InvalidTransition, match="DELIVERED -> SHIPPING by STAFF"):
        OrderStateMachine().transition(S.DELIVERED, S.SHIPPING, A.STAFF)


def test_ord03_transition_hands_out_a_fresh_list() -> None:
    machine = OrderStateMachine()
    effects = machine.transition(S.CONFIRMED, S.SHIPPING, A.STAFF)
    effects.clear()

    assert machine.transition(S.CONFIRMED, S.SHIPPING, A.STAFF) == [E.SAVE_TRACKING_NO]
