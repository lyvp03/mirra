"""PAY-04: placing a VietQR order (B9 D1; plan C6 rules 1-4; ADR 0026 D3, D13) and
GET /orders/{code}/payment."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta

import pytest
from tests.integration.accounts import code
from tests.integration.orders import GUEST, KEM_S, Checkout

pytestmark = pytest.mark.integration

WEB = "http://localhost:3000"


def iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


# --------------------------------------------------------------------------- placement


async def test_pay04_a_guest_vietqr_order_waits_for_payment_with_its_link(
    checkout: Checkout,
) -> None:
    response = await checkout.place([(KEM_S, 1)], method="VIETQR")

    assert response.status_code == 201, response.text
    body = response.json()
    order, payment, token = body["order"], body["payment"], body["order_token"]
    code_ = order["code"]
    assert order["status"] == "AWAITING_PAYMENT"
    assert await checkout.stock(KEM_S) == 4  # taken at once (B9 D1)
    assert (payment["method"], payment["status"], payment["amount"]) == (
        "VIETQR",
        "UNPAID",
        318_000,
    )
    assert code_ in payment["qr_code"] and "318000" in payment["qr_code"]
    assert payment["checkout_url"] == f"{WEB}/dev/payos/{code_}"
    assert payment["account"] == {
        "bin": "970422",
        "account_number": f"FAKE000{code_}",
        "account_name": "MIRRA FAKE",
    }
    assert iso(payment["expires_at"]) == iso(order["created_at"]) + timedelta(minutes=15)
    assert payment["link_error"] is None and token

    status, txn_id, paid_at, gateway_ref, amount, method = await checkout.payment_row(code_)
    assert (status, txn_id, paid_at, gateway_ref, amount, method) == (
        "UNPAID",
        None,
        None,
        f"fake-{code_}",  # saved in its own transaction after the commit (rule 1)
        318_000,
        "VIETQR",
    )
    cached = json.loads(await checkout.shop.redis.get(f"core:payment:link:{code_}"))
    assert cached["gateway_ref"] == f"fake-{code_}" and cached["qr_code"] == payment["qr_code"]
    assert 15 * 60 < await checkout.shop.redis.ttl(f"core:payment:link:{code_}") <= 75 * 60
    assert await checkout.history(code_) == [("AWAITING_PAYMENT", None)]

    [mail] = await checkout.mails("ORDER_PLACED")
    params = mail["params"]
    assert params["payment_method"] == "VIETQR"
    assert params["payment_url"] == f"{WEB}/checkout/payment/{code_}?token={token}"
    assert params["deadline"].endswith(f"ngày {iso(order['created_at']).strftime('%d/%m/%Y')}") or (
        "ngày" in params["deadline"]
    )


async def test_pay04_a_customer_vietqr_order_links_to_the_account_pages(checkout: Checkout) -> None:
    body = await checkout.placed(
        [(KEM_S, 1)], method="VIETQR", email=None, headers=checkout.headers
    )

    assert body["order_token"] is None and body["payment"]["qr_code"]
    [mail] = await checkout.mails("ORDER_PLACED")
    assert mail["params"]["payment_url"] == f"{WEB}/checkout/payment/{body['order']['code']}"
    assert mail["params"]["link"] == f"{WEB}/account/orders/{body['order']['code']}"


async def test_pay04_a_cod_order_answers_the_link_fields_as_null(checkout: Checkout) -> None:
    body = await checkout.placed([(KEM_S, 1)])

    assert body["payment"] == {
        "method": "COD",
        "status": "UNPAID",
        "amount": 318_000,
        "qr_code": None,
        "checkout_url": None,
        "expires_at": None,
        "account": None,
        "link_error": None,
    }
    [mail] = await checkout.mails("ORDER_PLACED")
    assert (mail["params"]["payment_url"], mail["params"]["deadline"]) == (None, None)


async def test_pay04_when_payos_fails_the_order_is_still_placed(checkout: Checkout) -> None:
    checkout.fake.unreachable = True

    response = await checkout.place([(KEM_S, 1)], method="VIETQR")

    assert response.status_code == 201, response.text  # D3: never a 502 that loses the token
    body = response.json()
    code_, token = body["order"]["code"], body["order_token"]
    assert body["order"]["status"] == "AWAITING_PAYMENT" and token
    assert body["payment"]["link_error"] == "PAYMENT_GATEWAY_ERROR"
    assert (
        body["payment"]["qr_code"],
        body["payment"]["checkout_url"],
        body["payment"]["account"],
    ) == (
        None,
        None,
        None,
    )
    assert body["payment"]["expires_at"] is not None
    assert (await checkout.payment_row(code_))[3] is None  # no gateway_ref yet
    assert await checkout.shop.redis.get(f"core:payment:link:{code_}") is None
    assert await checkout.stock(KEM_S) == 4

    still_down = await checkout.payment(code_, token=token)
    assert code(still_down) == (502, "PAYMENT_GATEWAY_ERROR")

    checkout.fake.unreachable = False
    recreated = await checkout.payment(code_, token=token)
    assert recreated.status_code == 200, recreated.text
    assert recreated.json()["qr_code"] and recreated.json()["link_error"] is None
    assert (await checkout.payment_row(code_))[3] == f"fake-{code_}"


async def test_pay04_an_idempotent_retry_answers_the_same_link(checkout: Checkout) -> None:
    key = str(uuid.uuid4())

    first = await checkout.place([(KEM_S, 1)], method="VIETQR", key=key)
    again = await checkout.place([(KEM_S, 1)], method="VIETQR", key=key)

    assert first.status_code == again.status_code == 201
    assert first.json() == again.json()
    assert again.json()["payment"]["qr_code"]
    assert checkout.fake.created.count(int(first.json()["order"]["code"])) == 1


async def test_pay04_a_placeholder_retry_rebuilds_the_answer_with_the_cached_link(
    checkout: Checkout,
) -> None:
    first = await checkout.placed([(KEM_S, 1)], method="VIETQR")
    code_ = first["order"]["code"]
    key = str(uuid.uuid4())
    await checkout.shop.redis.set(
        f"core:idem:orders:guest:{GUEST}:{key}", json.dumps({"pending_code": code_}), ex=600
    )

    retry = await checkout.place([(KEM_S, 1)], method="VIETQR", key=key)

    assert retry.status_code == 201, retry.text
    body = retry.json()
    assert body["order"] == first["order"] and body["order_token"] is None
    assert body["payment"] == first["payment"]  # from the cache, not a second payOS link
    assert checkout.fake.created.count(int(code_)) == 1


# --------------------------------------------------------------------------- GET /payment


async def test_pay04_the_payment_screen_data(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)], method="VIETQR")
    code_, token = placed["order"]["code"], placed["order_token"]

    response = await checkout.payment(code_, token=token)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {
        **placed["payment"],
        "paid_at": None,
        "order_status": "AWAITING_PAYMENT",
        "deadline_minutes": 15,
    }


async def test_pay04_an_evicted_link_is_rebuilt_from_the_gateway(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)], method="VIETQR")
    code_, token = placed["order"]["code"], placed["order_token"]
    await checkout.shop.redis.delete(f"core:payment:link:{code_}")

    response = await checkout.payment(code_, token=token)

    assert response.status_code == 200, response.text
    assert response.json()["qr_code"] == placed["payment"]["qr_code"]  # the fake is deterministic
    assert checkout.fake.created.count(int(code_)) == 2
    assert await checkout.shop.redis.get(f"core:payment:link:{code_}") is not None


async def test_pay04_a_cod_order_has_no_link_to_show(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)], email=None, headers=checkout.headers)

    response = await checkout.payment(placed["order"]["code"], headers=checkout.headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["method"], body["qr_code"], body["order_status"], body["deadline_minutes"]) == (
        "COD",
        None,
        "AWAITING_CONFIRMATION",
        15,
    )
    assert checkout.fake.created == []


async def test_pay04_the_payment_is_the_owners_alone(checkout: Checkout) -> None:
    placed = await checkout.placed([(KEM_S, 1)], method="VIETQR")
    code_, token = placed["order"]["code"], placed["order_token"]
    mine = await checkout.placed(
        [(KEM_S, 1)], method="VIETQR", email=None, headers=checkout.headers
    )

    assert code(await checkout.payment(code_)) == (401, "UNAUTHENTICATED")
    assert code(await checkout.payment(code_, token="other")) == (404, "NOT_FOUND")
    assert code(await checkout.payment(code_, headers=checkout.headers)) == (404, "NOT_FOUND")
    assert code(await checkout.payment(code_, headers=await checkout.staff())) == (403, "FORBIDDEN")
    assert code(await checkout.payment("0000000000", token=token)) == (404, "NOT_FOUND")
    other = await checkout.other_customer()
    assert code(await checkout.payment(mine["order"]["code"], headers=other)) == (404, "NOT_FOUND")
    assert (
        await checkout.payment(mine["order"]["code"], headers=checkout.headers)
    ).status_code == 200
