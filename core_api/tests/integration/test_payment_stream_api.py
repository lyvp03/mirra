"""PAY-09: GET /orders/{code}/payment/stream (B5 6-1, 6-3; plan C6 rule 12).

httpx's ASGI transport hands the body over once the stream closes, so every test makes the
stream end: a payment, a cancel, a passed deadline or a final state at once."""

from __future__ import annotations

import asyncio
import json
import time

import pytest
from tests.integration.accounts import code
from tests.integration.orders import KEM_S, Checkout

from core_api.api import sse

pytestmark = pytest.mark.integration


def events(text: str) -> list[tuple[str, dict]]:
    found = []
    for frame in text.split("\n\n"):
        lines = [line for line in frame.splitlines() if line and not line.startswith(":")]
        if lines:
            kind = lines[0].removeprefix("event: ")
            found.append((kind, json.loads(lines[1].removeprefix("data: "))))
    return found


async def stream(checkout: Checkout, code_: str, token: str | None = None, headers=None):
    sent = dict(headers or {})
    if token is not None:
        sent["X-Order-Token"] = token
    return await checkout.client.get(f"/api/v1/orders/{code_}/payment/stream", headers=sent)


async def vietqr(checkout: Checkout) -> tuple[str, str]:
    placed = await checkout.placed([(KEM_S, 1)], method="VIETQR")
    return placed["order"]["code"], placed["order_token"]


async def test_pay09_the_stream_sends_the_state_then_follows_the_payment(
    checkout: Checkout,
) -> None:
    code_, token = await vietqr(checkout)

    async def pay_soon() -> None:
        await asyncio.sleep(0.4)
        assert (await checkout.pay(code_, reference="FT090")).status_code == 200

    started = time.monotonic()
    worker = asyncio.create_task(pay_soon())
    response = await asyncio.wait_for(stream(checkout, code_, token), timeout=15)
    await worker
    elapsed = time.monotonic() - started

    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["x-accel-buffering"] == "no"
    frames = events(response.text)
    assert [kind for kind, _ in frames] == ["payment.status", "payment.status"]
    first, last = frames[0][1], frames[-1][1]
    assert (first["status"], first["order_status"], first["paid_at"]) == (
        "UNPAID",
        "AWAITING_PAYMENT",
        None,
    )
    assert first["expires_at"].endswith("Z")
    assert (last["status"], last["order_status"], last["expires_at"]) == (
        "PAID",
        "AWAITING_CONFIRMATION",
        None,
    )
    assert last["paid_at"].endswith("Z")
    assert elapsed < 4.5  # the notify woke it, not the 5 s tick


async def test_pay09_a_cancel_closes_the_stream(checkout: Checkout) -> None:
    code_, token = await vietqr(checkout)

    async def cancel_soon() -> None:
        await asyncio.sleep(0.4)
        assert (await checkout.cancel(code_, token=token)).status_code == 204

    worker = asyncio.create_task(cancel_soon())
    response = await asyncio.wait_for(stream(checkout, code_, token), timeout=15)
    await worker

    frames = events(response.text)
    assert [f["order_status"] for _, f in frames] == ["AWAITING_PAYMENT", "CANCELLED"]
    assert frames[-1][1]["status"] == "UNPAID"
    assert int(code_) in checkout.fake.cancelled  # the link was cancelled too (rule 10)


async def test_pay09_a_final_state_closes_at_once(checkout: Checkout) -> None:
    code_, token = await vietqr(checkout)
    await checkout.pay(code_, reference="FT092")
    cod = await checkout.placed([(KEM_S, 1)], email=None, headers=checkout.headers)

    paid = await asyncio.wait_for(stream(checkout, code_, token), timeout=10)
    cash = await asyncio.wait_for(
        stream(checkout, cod["order"]["code"], headers=checkout.headers), timeout=10
    )

    assert [f["status"] for _, f in events(paid.text)] == ["PAID"]
    [(_, frame)] = events(cash.text)
    assert (frame["status"], frame["order_status"], frame["expires_at"]) == (
        "UNPAID",
        "AWAITING_CONFIRMATION",
        None,
    )


async def test_pay09_the_stream_closes_a_minute_after_the_deadline(checkout: Checkout) -> None:
    code_, token = await vietqr(checkout)
    await checkout.shop.sql(
        "UPDATE core.orders SET created_at = created_at - interval '20 minutes' WHERE code = :c",
        c=code_,
    )

    response = await asyncio.wait_for(stream(checkout, code_, token), timeout=10)

    [(_, frame)] = events(response.text)
    assert (frame["status"], frame["order_status"]) == ("UNPAID", "AWAITING_PAYMENT")
    assert await checkout.status(code_) == "AWAITING_PAYMENT"  # the job, not the stream, cancels


async def test_pay09_pings_keep_a_quiet_stream_alive(checkout: Checkout, monkeypatch) -> None:
    monkeypatch.setattr(sse, "PING_SECONDS", 0.2)
    code_, token = await vietqr(checkout)

    async def pay_later() -> None:
        await asyncio.sleep(1.0)
        await checkout.pay(code_, reference="FT093")

    worker = asyncio.create_task(pay_later())
    response = await asyncio.wait_for(stream(checkout, code_, token), timeout=15)
    await worker

    assert response.text.count(": ping\n\n") >= 2
    assert [f["status"] for _, f in events(response.text)] == ["UNPAID", "PAID"]


async def test_pay09_access_errors_come_before_the_stream(checkout: Checkout) -> None:
    code_, _ = await vietqr(checkout)

    assert code(await stream(checkout, code_)) == (401, "UNAUTHENTICATED")
    assert code(await stream(checkout, code_, token="other")) == (404, "NOT_FOUND")
    assert code(await stream(checkout, code_, headers=checkout.headers)) == (404, "NOT_FOUND")
    assert code(await stream(checkout, code_, headers=await checkout.staff())) == (403, "FORBIDDEN")
    assert code(await stream(checkout, "0000000000", token="x")) == (404, "NOT_FOUND")
