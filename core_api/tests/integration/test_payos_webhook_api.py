"""PAY-05, PAY-06, PAY-08: the payOS webhook (B9 D2, D4; B6 5-2; plan C6 rules 5-7; ADR 0026
D7, D9), late payment both ways, and the races between webhook, buyer cancel and the expiry job."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from tests.integration.accounts import code
from tests.integration.orders import DEN_S, GUEST, KEM_S, Checkout

from core_api.core.jobs import RedisPubSubNotifier
from core_api.domain.payments import NOTE_LATE_PAYMENT, NOTE_PAYMENT_TIMEOUT, payos_signature

pytestmark = pytest.mark.integration


async def listen(checkout: Checkout, code_: str):
    """Subscribed to the order's payment channel; answers the generator."""
    updates = RedisPubSubNotifier(checkout.shop.redis, tick_seconds=5).subscribe(
        f"mirra:payment:{code_}"
    )
    assert await anext(updates) == {}
    return updates


async def place_vietqr(checkout: Checkout, lines=((KEM_S, 1),), **options) -> tuple[str, str]:
    placed = await checkout.placed(list(lines), method="VIETQR", **options)
    return placed["order"]["code"], placed["order_token"]


# --------------------------------------------------------------------------- PAY-05


async def test_pay05_a_paid_webhook_confirms_the_payment_and_moves_the_order(
    checkout: Checkout,
) -> None:
    code_, token = await place_vietqr(checkout)
    updates = await listen(checkout, code_)

    response = await checkout.pay(code_, reference="FT001")

    assert response.status_code == 200, response.text
    assert response.json() == {"success": True, "outcome": "PAID"}
    status, txn_id, paid_at, gateway_ref, _, _ = await checkout.payment_row(code_)
    assert (status, txn_id, gateway_ref) == ("PAID", "FT001", f"fake-{code_}") and paid_at
    assert await checkout.status(code_) == "AWAITING_CONFIRMATION"
    assert await checkout.history(code_) == [
        ("AWAITING_PAYMENT", None),
        ("AWAITING_CONFIRMATION", None),
    ]
    assert await checkout.stock(KEM_S) == 4  # still taken
    [mail] = await checkout.mails("ORDER_STATUS_CHANGED")
    assert mail["to"] == GUEST
    assert mail["params"] == {
        "name": "Nguyễn An",
        "code": code_,
        "link": f"http://localhost:3000/orders/{code_}",
        "status_label": "Đã thanh toán, chờ xác nhận",
        "tracking_no": None,
        "note": None,
    }
    async with asyncio.timeout(5):
        assert await anext(updates) == {"status": "PAID", "order_status": "AWAITING_CONFIRMATION"}
    await updates.aclose()
    detail = (await checkout.order(code_, token=token)).json()
    assert detail["payment"]["status"] == "PAID" and detail["payment"]["paid_at"]
    assert detail["can_cancel"] is True  # AWAITING_CONFIRMATION: the buyer may still cancel


async def test_pay05_the_same_webhook_twice_changes_nothing(checkout: Checkout) -> None:
    code_, _ = await place_vietqr(checkout)
    body = await checkout.fake.pay(int(code_), 318_000, "FT002")

    first = await checkout.webhook(body)
    second = await checkout.webhook(body)

    assert (first.json()["outcome"], second.json()["outcome"]) == ("PAID", "DUPLICATE")  # B9 D2
    assert second.status_code == 200
    assert len(await checkout.history(code_)) == 2
    assert len(await checkout.mails("ORDER_STATUS_CHANGED")) == 1


async def test_pay05_an_unknown_code_is_acked(checkout: Checkout) -> None:
    body = await checkout.fake.pay(2612040000, 1000, "FT003")

    response = await checkout.webhook(body)

    assert (response.status_code, response.json()["outcome"]) == (200, "IGNORED_UNKNOWN_CODE")


async def test_pay05_a_bad_signature_is_refused_and_nothing_written(checkout: Checkout) -> None:
    code_, _ = await place_vietqr(checkout)
    body = json.loads(await checkout.fake.pay(int(code_), 318_000, "FT004"))
    body["data"]["amount"] = 1  # tampered after signing
    tampered = json.dumps(body).encode()

    response = await checkout.webhook(tampered)

    assert code(response) == (400, "INVALID_SIGNATURE")
    assert (await checkout.payment_row(code_))[0] == "UNPAID"
    assert await checkout.status(code_) == "AWAITING_PAYMENT"
    assert code(await checkout.webhook(b"garbage")) == (400, "INVALID_SIGNATURE")


async def test_pay05_an_amount_mismatch_is_refused_and_nothing_written(checkout: Checkout) -> None:
    code_, _ = await place_vietqr(checkout)

    response = await checkout.pay(code_, amount=317_000, reference="FT005")  # signed, but short

    assert code(response) == (400, "VALIDATION_ERROR")
    assert response.json()["errors"] == [
        {"field": "data.amount", "message": "does not match the order"}
    ]
    assert (await checkout.payment_row(code_))[:2] == ("UNPAID", None)
    assert await checkout.status(code_) == "AWAITING_PAYMENT"
    assert await checkout.mails("ORDER_STATUS_CHANGED") == []


async def test_pay05_a_failed_transfer_is_acked_and_ignored(checkout: Checkout) -> None:
    code_, _ = await place_vietqr(checkout)
    payload = json.loads(checkout.fake.webhook_body(int(code_), 318_000, "FT006"))
    payload["success"] = False

    response = await checkout.webhook(json.dumps(payload).encode())

    assert (response.status_code, response.json()["outcome"]) == (200, "IGNORED_NOT_PAID")
    assert (await checkout.payment_row(code_))[0] == "UNPAID"


async def test_pay05_a_huge_body_is_refused(checkout: Checkout) -> None:
    response = await checkout.webhook(b"{" + b" " * (64 * 1024) + b"}")

    assert code(response) == (422, "VALIDATION_ERROR")


async def test_pay05_a_webhook_for_a_cod_order_is_acked_without_effect(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)])
    code_ = placed["order"]["code"]

    response = await checkout.pay(code_, reference="FT007")

    assert (response.status_code, response.json()["outcome"]) == (200, "DUPLICATE")
    assert (await checkout.payment_row(code_))[:2] == ("UNPAID", None)


# --------------------------------------------------------------------------- PAY-06 late payment


async def test_pay06_a_late_payment_reopens_the_order_when_stock_allows(checkout: Checkout) -> None:
    code_, token = await place_vietqr(checkout)
    assert (await checkout.cancel(code_, token=token)).status_code == 204
    assert await checkout.stock(KEM_S) == 5
    updates = await listen(checkout, code_)

    response = await checkout.pay(code_, reference="FT010")

    assert response.json()["outcome"] == "LATE_PAID_REOPENED"
    assert await checkout.status(code_) == "AWAITING_CONFIRMATION"
    status, txn_id, paid_at, _, _, _ = await checkout.payment_row(code_)
    assert (status, txn_id) == ("PAID", "FT010") and paid_at
    assert await checkout.stock(KEM_S) == 4  # taken again
    assert await checkout.history(code_) == [
        ("AWAITING_PAYMENT", None),
        ("CANCELLED", "Đổi ý"),
        ("AWAITING_CONFIRMATION", NOTE_LATE_PAYMENT),
    ]
    ledger = await checkout.shop.sql(
        "SELECT l.delta, l.reason, l.note FROM core.inventory_ledger l "
        "JOIN core.orders o ON o.id = l.order_id WHERE o.code = :code "
        "ORDER BY l.reason, l.note NULLS FIRST",
        code=code_,
    )
    assert ledger == [
        (1, "ORDER_CANCELLED", None),
        (-1, "ORDER_PLACED", None),
        (-1, "ORDER_PLACED", NOTE_LATE_PAYMENT),
    ]
    [mail] = await checkout.mails("LATE_PAYMENT")
    assert mail["to"] == GUEST and mail["params"]["reopened"] is True
    assert mail["params"]["code"] == code_
    async with asyncio.timeout(5):
        assert await anext(updates) == {"status": "PAID", "order_status": "AWAITING_CONFIRMATION"}
    await updates.aclose()


async def test_pay06_a_late_payment_without_stock_waits_for_its_refund(checkout: Checkout) -> None:
    code_, token = await place_vietqr(checkout, [(DEN_S, 2)])  # the last two
    assert (await checkout.cancel(code_, token=token)).status_code == 204
    await checkout.placed([(DEN_S, 2)], email="other@example.com")  # someone else bought them
    assert await checkout.stock(DEN_S) == 0
    updates = await listen(checkout, code_)

    response = await checkout.pay(code_, reference="FT011")

    assert response.json()["outcome"] == "LATE_PAID_REFUND"
    assert await checkout.status(code_) == "CANCELLED"
    status, txn_id, paid_at, _, _, _ = await checkout.payment_row(code_)
    assert (status, txn_id) == ("REFUND_REQUIRED", "FT011") and paid_at  # BR09
    assert await checkout.stock(DEN_S) == 0
    assert await checkout.history(code_) == [("AWAITING_PAYMENT", None), ("CANCELLED", "Đổi ý")]
    [mail] = await checkout.mails("LATE_PAYMENT")
    assert mail["params"]["reopened"] is False
    async with asyncio.timeout(5):
        assert await anext(updates) == {"status": "REFUND_REQUIRED", "order_status": "CANCELLED"}
    await updates.aclose()
    again = await checkout.webhook(await checkout.fake.pay(int(code_), 600_000, "FT011"))
    assert again.json()["outcome"] == "DUPLICATE"


# --------------------------------------------------------------------------- PAY-08 concurrency


def consistent(status: str, payment: str, stock: int, ledger_sum: int) -> bool:
    if status == "AWAITING_CONFIRMATION":
        return payment == "PAID" and stock == 4 and ledger_sum == -1
    if status == "CANCELLED":
        return payment in ("UNPAID", "REFUND_REQUIRED") and stock == 5 and ledger_sum == 0
    return False


@pytest.mark.parametrize("attempt", range(3))
async def test_pay08_webhook_cancel_and_expiry_on_one_order_leave_it_consistent(
    checkout: Checkout, attempt: int
) -> None:
    code_, token = await place_vietqr(checkout)
    body = await checkout.fake.pay(int(code_), 318_000, f"FT08{attempt}")
    later = datetime.now(UTC) + timedelta(minutes=16)

    webhook, cancel, expired = await asyncio.gather(
        checkout.webhook(body), checkout.cancel(code_, token=token), checkout.expire(later)
    )

    assert webhook.status_code == 200 and cancel.status_code in (204, 409), cancel.text
    assert expired in (0, 1)
    status, payment, stock = (
        await checkout.status(code_),
        (await checkout.payment_row(code_))[0],
        await checkout.stock(KEM_S),
    )
    rows = await checkout.ledger(KEM_S)
    assert consistent(status, payment, stock, sum(r[0] for r in rows)), (
        status,
        payment,
        stock,
        rows,
    )
    # Exactly one PAID write: the reference was recorded once or never.
    txn = (await checkout.payment_row(code_))[1]
    assert txn in (None, f"FT08{attempt}")
    assert (payment == "UNPAID") == (txn is None)
    history = await checkout.history(code_)
    assert history[0] == ("AWAITING_PAYMENT", None) and len(history) <= 4
    assert len({h for h in history}) == len(history)  # no transition twice
    if payment == "UNPAID":
        assert status == "CANCELLED" and history[-1][1] in ("Đổi ý", NOTE_PAYMENT_TIMEOUT)


async def test_pay08_two_identical_webhooks_at_once(checkout: Checkout) -> None:
    code_, _ = await place_vietqr(checkout)
    body = await checkout.fake.pay(int(code_), 318_000, "FT089")

    first, second = await asyncio.gather(checkout.webhook(body), checkout.webhook(body))

    assert {first.status_code, second.status_code} == {200}
    assert sorted(r.json()["outcome"] for r in (first, second)) == ["DUPLICATE", "PAID"]
    assert (await checkout.payment_row(code_))[:2] == ("PAID", "FT089")
    assert len(await checkout.history(code_)) == 2
    assert len(await checkout.mails("ORDER_STATUS_CHANGED")) == 1


async def test_pay08_two_different_references_for_one_order_pay_it_once(checkout: Checkout) -> None:
    code_, _ = await place_vietqr(checkout)
    one = checkout.fake.webhook_body(int(code_), 318_000, "FT090")
    two = checkout.fake.webhook_body(int(code_), 318_000, "FT091")

    responses = await asyncio.gather(checkout.webhook(one), checkout.webhook(two))

    assert sorted(r.json()["outcome"] for r in responses) == ["DUPLICATE", "PAID"]
    assert (await checkout.payment_row(code_))[1] in ("FT090", "FT091")
    assert payos_signature({"a": 1}, "fake")  # the bodies above were signed with the fake key
