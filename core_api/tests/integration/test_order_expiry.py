"""PAY-07 and PAY-10 (worker part): `expire_unpaid` with a chosen clock (B9 D3; UC29; plan C6
rules 8-9), the dev routes, and the scheduler of core-worker (ADR 0026 D10)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from tests.conftest import build_settings
from tests.integration.accounts import code
from tests.integration.orders import GUEST, KEM_S, Checkout

from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.payments import NOTE_LATE_PAYMENT_FOUND, NOTE_PAYMENT_TIMEOUT
from core_api.main import create_app
from core_api.repositories.orders import OrderRepository
from core_api.workers.app import EXPIRY_JOB_ID, create_scheduler
from core_api.workers.order_expiry import OrderExpiryJob

pytestmark = pytest.mark.integration

LATER = timedelta(minutes=16)


async def vietqr(checkout: Checkout, email: str = GUEST, lines=((KEM_S, 1),)) -> str:
    return (await checkout.placed(list(lines), method="VIETQR", email=email))["order"]["code"]


# --------------------------------------------------------------------------- PAY-07


async def test_pay07_young_orders_are_left_alone(checkout: Checkout) -> None:
    code_ = await vietqr(checkout)

    handled = await checkout.expire(datetime.now(UTC) + timedelta(minutes=14))

    assert handled == 0
    assert await checkout.status(code_) == "AWAITING_PAYMENT" and await checkout.stock(KEM_S) == 4


async def test_pay07_an_unpaid_order_past_the_deadline_is_cancelled(checkout: Checkout) -> None:
    code_ = await vietqr(checkout)
    cod = (await checkout.placed([(KEM_S, 1)], email="cod@example.com"))["order"]["code"]

    handled = await checkout.expire(datetime.now(UTC) + LATER)

    assert handled == 1
    assert await checkout.status(code_) == "CANCELLED"
    assert await checkout.status(cod) == "AWAITING_CONFIRMATION"  # COD never expires
    assert await checkout.history(code_) == [
        ("AWAITING_PAYMENT", None),
        ("CANCELLED", NOTE_PAYMENT_TIMEOUT),
    ]
    assert await checkout.stock(KEM_S) == 4  # one back, the COD one still taken
    rows = await checkout.ledger(KEM_S)
    assert [(r[0], r[1]) for r in rows] == [
        (1, "ORDER_CANCELLED"),
        (-1, "ORDER_PLACED"),
        (-1, "ORDER_PLACED"),
    ]
    assert int(code_) in checkout.fake.cancelled  # the link is cancelled at payOS
    [mail] = await checkout.mails("ORDER_CANCELLED")
    assert (mail["to"], mail["params"]["reason"]) == (GUEST, NOTE_PAYMENT_TIMEOUT)
    assert mail["params"]["link"] == f"http://localhost:3000/orders/{code_}"
    assert (await checkout.payment_row(code_))[0] == "UNPAID"


async def test_pay07_an_order_paid_at_payos_is_confirmed_instead(checkout: Checkout) -> None:
    code_ = await vietqr(checkout)
    await checkout.fake.pay(int(code_), 318_000, "FT070")  # paid, but the webhook never came

    handled = await checkout.expire(datetime.now(UTC) + LATER)

    assert handled == 1
    assert await checkout.status(code_) == "AWAITING_CONFIRMATION"
    status, txn_id, paid_at, _, _, _ = await checkout.payment_row(code_)
    assert (status, txn_id) == ("PAID", "FT070") and paid_at
    history = await checkout.history(code_)
    assert history[-1] == ("AWAITING_CONFIRMATION", NOTE_LATE_PAYMENT_FOUND)
    assert await checkout.stock(KEM_S) == 4
    [mail] = await checkout.mails("ORDER_STATUS_CHANGED")
    assert mail["params"]["status_label"] == "Đã thanh toán, chờ xác nhận"
    assert checkout.fake.cancelled == []


async def test_pay07_an_unreachable_payos_postpones_the_order(checkout: Checkout) -> None:
    code_ = await vietqr(checkout)
    checkout.fake.unreachable = True

    handled = await checkout.expire(datetime.now(UTC) + LATER)

    assert handled == 0  # not sure, so not cancelled (B6 3-5)
    assert await checkout.status(code_) == "AWAITING_PAYMENT"
    checkout.fake.unreachable = False
    assert await checkout.expire(datetime.now(UTC) + LATER) == 1
    assert await checkout.status(code_) == "CANCELLED"


async def test_pay07_one_failing_order_does_not_stop_the_others(
    checkout: Checkout, monkeypatch
) -> None:
    codes = [await vietqr(checkout, email=f"g{n}@example.com") for n in range(3)]
    payments = checkout.shop.app.state.payment_service
    real = payments.reconcile

    async def reconcile(uow, order):
        if order.code == codes[1]:
            raise RuntimeError("payOS answered nonsense")
        return await real(uow, order)

    monkeypatch.setattr(payments, "reconcile", reconcile)

    handled = await checkout.expire(datetime.now(UTC) + LATER)

    assert handled == 2
    assert [await checkout.status(c) for c in codes] == [
        "CANCELLED",
        "AWAITING_PAYMENT",
        "CANCELLED",
    ]


async def test_pay07_a_cancelled_or_paid_order_is_not_selected(checkout: Checkout) -> None:
    cancelled = await vietqr(checkout)
    token = await checkout.shop.sql("SELECT 1")  # noqa: F841 - the token is in the mail only
    paid = await vietqr(checkout, email="paid@example.com")
    await checkout.pay(paid, reference="FT072")
    await checkout.shop.sql(
        "UPDATE core.orders SET status = 'CANCELLED' WHERE code = :c", c=cancelled
    )
    before = datetime.now(UTC) + LATER

    async with SqlAlchemyUnitOfWork(checkout.shop.sessionmaker) as uow:
        selected = await OrderRepository(uow.session).find_expired_unpaid(before)

    assert selected == []
    assert await checkout.expire(before) == 0


async def test_pay07_find_expired_unpaid_is_oldest_first(checkout: Checkout) -> None:
    first = await vietqr(checkout, email="a@example.com")
    second = await vietqr(checkout, email="b@example.com")
    await checkout.shop.sql(
        "UPDATE core.orders SET created_at = created_at - interval '1 hour' WHERE code = :c",
        c=second,
    )

    async with SqlAlchemyUnitOfWork(checkout.shop.sessionmaker) as uow:
        selected = await OrderRepository(uow.session).find_expired_unpaid(datetime.now(UTC) + LATER)
        codes = [(await OrderRepository(uow.session).get(i)).code for i in selected]

    assert codes == [second, first]


# --------------------------------------------------------------------------- dev routes


async def test_pay07_the_dev_routes_pay_and_expire_on_the_fake(checkout: Checkout) -> None:
    paid = await vietqr(checkout)
    expiring = await vietqr(checkout, email="x@example.com")

    pay = await checkout.client.post("/api/v1/dev/payos/pay", json={"code": paid})
    expire = await checkout.client.post(
        "/api/v1/dev/orders/expire", json={"now": (datetime.now(UTC) + LATER).isoformat()}
    )

    assert pay.status_code == 200, pay.text
    assert pay.json()["outcome"] == "PAID" and pay.json()["reference"].startswith("DEV")
    assert (expire.status_code, expire.json()["expired"]) == (200, 1)
    assert (await checkout.status(paid), await checkout.status(expiring)) == (
        "AWAITING_CONFIRMATION",
        "CANCELLED",
    )
    assert code(
        await checkout.client.post("/api/v1/dev/payos/pay", json={"code": "0000000000"})
    ) == (
        404,
        "NOT_FOUND",
    )


def test_pay07_the_dev_routes_exist_only_in_dev_with_the_fake(signer) -> None:
    def paths(app) -> set[str]:
        return set(app.openapi()["paths"])  # included routers are nested in app.routes

    dev = create_app(build_settings(env="dev"), signer=signer)
    test = create_app(build_settings(env="test"), signer=signer)
    payos = create_app(build_settings(env="dev", payment_gateway="payos"), signer=signer)

    assert {"/api/v1/dev/payos/pay", "/api/v1/dev/orders/expire"} <= paths(dev)
    assert not {"/api/v1/dev/payos/pay", "/api/v1/dev/orders/expire"} & paths(test)
    assert "/api/v1/dev/payos/pay" not in paths(payos)


# --------------------------------------------------------------------------- PAY-10 worker


class Orders:
    def __init__(self) -> None:
        self.asked: list[datetime] = []

    async def expire_unpaid(self, now: datetime) -> int:
        self.asked.append(now)
        return 2


async def test_pay10_the_job_asks_the_service_with_its_clock() -> None:
    orders = Orders()
    now = datetime(2026, 12, 4, 8, 0, tzinfo=UTC)

    await OrderExpiryJob(orders, clock=lambda: now).run()  # type: ignore[arg-type]

    assert orders.asked == [now]


def test_pay10_the_scheduler_runs_the_job_every_minute_once_at_a_time() -> None:
    scheduler = create_scheduler(build_settings(), OrderExpiryJob(Orders()))  # type: ignore[arg-type]

    job = scheduler.get_job(EXPIRY_JOB_ID)
    assert job is not None
    assert job.trigger.interval == timedelta(minutes=1)
    assert job.max_instances == 1 and job.coalesce is True


def test_pay10_order_expiry_enabled_false_registers_nothing() -> None:
    settings = build_settings(order_expiry_enabled=False)

    scheduler = create_scheduler(settings, OrderExpiryJob(Orders()))  # type: ignore[arg-type]

    assert scheduler.get_job(EXPIRY_JOB_ID) is None and scheduler.get_jobs() == []
