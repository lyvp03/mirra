"""PAY-03: FakePaymentGateway and PaymentLinkCache on the real Redis (ADR 0026 D1, D13)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest

from core_api.adapters.payments import (
    FAKE_BIN,
    BankAccount,
    FakePaymentGateway,
    PaymentLink,
    PaymentLinkCache,
)
from core_api.core.errors import AppError

pytestmark = pytest.mark.integration

CODE = 2612040007
EXPIRES = datetime(2026, 12, 4, 8, 15, tzinfo=UTC)


@pytest.fixture
async def fake(redis) -> FakePaymentGateway:
    async for key in redis.scan_iter("core:fakepayos:*"):
        await redis.delete(key)
    return FakePaymentGateway(redis, "http://localhost:3000/")


async def test_pay03_the_link_is_deterministic(fake: FakePaymentGateway) -> None:
    first = await fake.create_link(CODE, 318_000, str(CODE), EXPIRES)
    again = await fake.create_link(CODE, 318_000, str(CODE), EXPIRES)

    assert first == again
    assert first.gateway_ref == f"fake-{CODE}"
    assert first.checkout_url == f"http://localhost:3000/dev/payos/{CODE}"
    assert first.account == BankAccount(FAKE_BIN, f"FAKE000{CODE}", "MIRRA FAKE")
    assert str(CODE) in first.qr_code and "318000" in first.qr_code
    assert first.expires_at == EXPIRES and fake.created == [CODE, CODE]


async def test_pay03_an_unpaid_link_is_pending_and_pay_makes_it_paid(
    fake: FakePaymentGateway,
) -> None:
    await fake.create_link(CODE, 318_000, str(CODE), EXPIRES)
    before = await fake.get_status(CODE)

    body = await fake.pay(CODE, 318_000, "REF-1")
    after = await fake.get_status(CODE)

    assert before is not None and before.paid is False and before.link_id == f"fake-{CODE}"
    assert after is not None and (after.paid, after.txn_id, after.amount) == (
        True,
        "REF-1",
        318_000,
    )
    assert after.paid_at is not None
    assert json.loads(body)["data"]["orderCode"] == CODE


async def test_pay03_its_webhook_body_passes_its_own_parser(fake: FakePaymentGateway) -> None:
    body = await fake.pay(CODE, 318_000)

    notice = fake.parse_webhook(body)

    assert (notice.code, notice.amount, notice.paid, notice.link_id) == (
        CODE,
        318_000,
        True,
        f"fake-{CODE}",
    )
    assert notice.txn_id.startswith("FAKE") and notice.paid_at is not None
    with pytest.raises(AppError) as error:
        FakePaymentGateway(fake._redis, "http://x", checksum_key="other").parse_webhook(body)
    assert error.value.code == "INVALID_SIGNATURE"


async def test_pay03_unreachable_fails_every_call_but_the_parser(fake: FakePaymentGateway) -> None:
    body = await fake.pay(CODE, 318_000)
    fake.unreachable = True

    with pytest.raises(AppError) as created:
        await fake.create_link(CODE, 318_000, str(CODE), EXPIRES)
    with pytest.raises(AppError) as cancelled:
        await fake.cancel_link(CODE)

    assert created.value.code == cancelled.value.code == "PAYMENT_GATEWAY_ERROR"
    assert await fake.get_status(CODE) is None
    assert fake.parse_webhook(body).paid is True


async def test_pay03_cancel_is_remembered(fake: FakePaymentGateway) -> None:
    await fake.cancel_link(CODE)

    assert fake.cancelled == [CODE]
    assert await fake._redis.get(f"core:fakepayos:cancelled:{CODE}") == "1"


async def test_pay03_the_link_cache_keeps_the_whole_link_until_its_ttl(redis) -> None:
    cache = PaymentLinkCache(redis)
    link = PaymentLink(
        "fake-1", "QR", "http://x/dev/payos/1", EXPIRES, BankAccount("970422", "FAKE0001", "N")
    )
    await cache.forget("0000000001")

    assert await cache.get("0000000001") is None
    await cache.save("0000000001", link, 120)
    assert await cache.get("0000000001") == link
    assert 0 < await redis.ttl("core:payment:link:0000000001") <= 120
    await cache.save("0000000002", PaymentLink("r", None, "u", EXPIRES, None), 60)
    assert await cache.get("0000000002") == PaymentLink("r", None, "u", EXPIRES, None)
    await cache.forget("0000000001")
    await cache.forget("0000000002")
    assert await cache.get("0000000001") is None
    assert EXPIRES + timedelta(0) == EXPIRES
