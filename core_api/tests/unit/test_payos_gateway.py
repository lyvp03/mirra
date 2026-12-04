"""PAY-02: PayOSGateway on httpx.MockTransport (plan C6 section 1 [payOS: verify]): what it
sends, what it accepts, and how failures come back. Nothing here reaches payOS."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import httpx
import pytest

from core_api.adapters.payments import (
    PAYOS_PAYMENT_PAGE,
    BankAccount,
    PaymentLink,
    PayOSGateway,
)
from core_api.core.errors import AppError
from core_api.domain.payments import payos_request_signature, payos_signature

KEY = "checksum"
EXPIRES = datetime(2026, 12, 3, 8, 15, tzinfo=UTC)
LINK_DATA = {
    "bin": "970422",
    "accountNumber": "0123456789",
    "accountName": "MIRRA SHOP",
    "amount": 445000,
    "description": "2611031042",
    "orderCode": 2611031042,
    "currency": "VND",
    "paymentLinkId": "124c33293c43417ab7879e14c8d9eb18",
    "status": "PENDING",
    "checkoutUrl": "https://pay.payos.vn/web/124c33293c43417ab7879e14c8d9eb18",
    "qrCode": "00020101021238570010A000000727012700069704220113VQRQADFHW0208QRIBFTTA5303704540544",
}


class PayOS:
    """A scripted payOS: `answers` by (method, path), `calls` as received."""

    def __init__(self, answers: dict[tuple[str, str], object]) -> None:
        self.answers = answers
        self.calls: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        answer = self.answers.get((request.method, request.url.path))
        if answer is None:
            return httpx.Response(404, json={"code": "404", "desc": "no such route"})
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            return httpx.Response(answer, text="<html>gateway error</html>")
        return httpx.Response(200, json=answer)


def gateway(payos: PayOS) -> PayOSGateway:
    return PayOSGateway(
        httpx.AsyncClient(transport=httpx.MockTransport(payos.handler)),
        "client-id",
        "api-key",
        KEY,
        base_url="https://api-merchant.payos.vn/",
        return_url="https://shop.example/checkout/payment/{code}?from=payos",
        cancel_url="https://shop.example/checkout/payment/{code}?from=payos",
    )


def ok(data: dict) -> dict:
    return {"code": "00", "desc": "success", "data": data}


# --------------------------------------------------------------------------- create_link


async def test_pay02_create_link_sends_the_signed_request_payos_expects() -> None:
    payos = PayOS({("POST", "/v2/payment-requests"): ok(LINK_DATA)})

    link = await gateway(payos).create_link(2611031042, 445_000, "2611031042", EXPIRES)

    [request] = payos.calls
    assert request.headers["x-client-id"] == "client-id"
    assert request.headers["x-api-key"] == "api-key"
    body = json.loads(request.content)
    url = "https://shop.example/checkout/payment/2611031042?from=payos"
    assert body == {
        "orderCode": 2611031042,
        "amount": 445_000,
        "description": "2611031042",
        "returnUrl": url,
        "cancelUrl": url,
        "expiredAt": int(EXPIRES.timestamp()),  # unix seconds
        "signature": payos_request_signature(445_000, url, "2611031042", 2611031042, url, KEY),
    }
    assert link == PaymentLink(
        gateway_ref="124c33293c43417ab7879e14c8d9eb18",
        qr_code=LINK_DATA["qrCode"],
        checkout_url=LINK_DATA["checkoutUrl"],
        expires_at=EXPIRES,
        account=BankAccount("970422", "0123456789", "MIRRA SHOP"),
    )


async def test_pay02_a_refused_link_is_a_gateway_error_unless_payos_already_has_one() -> None:
    refused = PayOS({("POST", "/v2/payment-requests"): {"code": "231", "desc": "duplicate"}})
    with pytest.raises(AppError) as error:
        await gateway(refused).create_link(1, 1000, "1", EXPIRES)
    assert error.value.code == "PAYMENT_GATEWAY_ERROR"

    existing = PayOS(
        {
            ("POST", "/v2/payment-requests"): {"code": "231", "desc": "duplicate"},
            ("GET", "/v2/payment-requests/1"): ok({"id": "abc", "status": "PENDING"}),
        }
    )
    link = await gateway(existing).create_link(1, 1000, "1", EXPIRES)
    assert (link.gateway_ref, link.qr_code, link.checkout_url, link.account) == (
        "abc",
        None,
        f"{PAYOS_PAYMENT_PAGE}/abc",
        None,
    )


@pytest.mark.parametrize(
    "answer",
    [httpx.ConnectError("refused"), httpx.ReadTimeout("slow"), 502, ok({"paymentLinkId": "x"})],
    ids=["connect", "timeout", "502", "incomplete"],
)
async def test_pay02_transport_and_shape_failures_are_gateway_errors(answer) -> None:
    payos = PayOS({("POST", "/v2/payment-requests"): answer})

    with pytest.raises(AppError) as error:
        await gateway(payos).create_link(1, 1000, "1", EXPIRES)

    assert error.value.code == "PAYMENT_GATEWAY_ERROR"


# --------------------------------------------------------------------------- parse_webhook


def webhook(data: dict, *, key: str = KEY, success: bool = True) -> bytes:
    body = {
        "code": "00",
        "desc": "success",
        "success": success,
        "data": data,
        "signature": payos_signature(data, key),
    }
    return json.dumps(body).encode()


PAID = {
    "orderCode": 2611031042,
    "amount": 445000,
    "description": "2611031042",
    "accountNumber": "0123456789",
    "reference": "FT26120300001",
    "transactionDateTime": "2026-12-03 15:05:00",
    "currency": "VND",
    "paymentLinkId": "124c33293c43417ab7879e14c8d9eb18",
    "code": "00",
    "desc": "success",
    "counterAccountBankId": "",
    "counterAccountBankName": "",
    "counterAccountName": None,
    "counterAccountNumber": None,
    "virtualAccountName": "",
    "virtualAccountNumber": "",
}


def test_pay02_a_signed_webhook_becomes_a_paid_notice() -> None:
    notice = gateway(PayOS({})).parse_webhook(webhook(PAID))

    assert (notice.code, notice.txn_id, notice.amount, notice.paid) == (
        2611031042,
        "FT26120300001",
        445_000,
        True,
    )
    assert notice.link_id == "124c33293c43417ab7879e14c8d9eb18"
    assert notice.paid_at == datetime(2026, 12, 3, 8, 5, tzinfo=UTC)  # 15:05 Vietnam time


@pytest.mark.parametrize(
    "body",
    [
        webhook(PAID, key="other"),
        webhook(PAID)[:-5] + b'xxx"}',
        b"not json",
        b'{"data": "x", "signature": "y"}',
        json.dumps({"code": "00", "data": PAID}).encode(),  # no signature
        webhook({"amount": 1}),  # no orderCode
    ],
    ids=["wrong key", "corrupt", "not json", "wrong types", "unsigned", "no code"],
)
def test_pay02_anything_else_is_an_invalid_signature(body: bytes) -> None:
    with pytest.raises(AppError) as error:
        gateway(PayOS({})).parse_webhook(body)

    assert error.value.code == "INVALID_SIGNATURE"


def test_pay02_success_false_or_a_failure_code_is_not_a_payment() -> None:
    assert gateway(PayOS({})).parse_webhook(webhook(PAID, success=False)).paid is False
    assert gateway(PayOS({})).parse_webhook(webhook(PAID | {"code": "01"})).paid is False


# --------------------------------------------------------------------------- get_status, cancel


async def test_pay02_get_status_reads_the_payment_request() -> None:
    data = {
        "id": "124c33293c43417ab7879e14c8d9eb18",
        "orderCode": 2611031042,
        "amount": 445000,
        "amountPaid": 445000,
        "status": "PAID",
        "transactions": [
            {
                "reference": "FT26120300001",
                "amount": 445000,
                "transactionDateTime": "2026-12-03 15:05:00",
            }
        ],
    }
    payos = PayOS({("GET", "/v2/payment-requests/2611031042"): ok(data)})

    notice = await gateway(payos).get_status(2611031042)

    assert notice is not None
    assert (notice.paid, notice.txn_id, notice.amount, notice.link_id) == (
        True,
        "FT26120300001",
        445_000,
        "124c33293c43417ab7879e14c8d9eb18",
    )
    assert payos.calls[0].headers["x-api-key"] == "api-key"


async def test_pay02_a_pending_or_unknown_request_is_unpaid_and_an_outage_is_none() -> None:
    pending = PayOS(
        {
            ("GET", "/v2/payment-requests/1"): ok(
                {"id": "a", "status": "PENDING", "transactions": []}
            )
        }
    )
    unknown = PayOS({("GET", "/v2/payment-requests/1"): {"code": "101", "desc": "not found"}})
    down = PayOS({("GET", "/v2/payment-requests/1"): httpx.ConnectError("refused")})

    assert (await gateway(pending).get_status(1)).paid is False
    assert (await gateway(unknown).get_status(1)).paid is False
    assert await gateway(down).get_status(1) is None  # unreachable is not unpaid (B6 3-5)


async def test_pay02_cancel_link_posts_the_cancel_and_reports_a_refusal() -> None:
    payos = PayOS({("POST", "/v2/payment-requests/1/cancel"): ok({"status": "CANCELLED"})})
    await gateway(payos).cancel_link(1)
    assert payos.calls[0].method == "POST"

    refused = PayOS({("POST", "/v2/payment-requests/1/cancel"): {"code": "20", "desc": "no"}})
    with pytest.raises(AppError) as error:
        await gateway(refused).cancel_link(1)
    assert error.value.code == "PAYMENT_GATEWAY_ERROR"


async def test_pay02_confirm_webhook_registers_the_url() -> None:
    payos = PayOS({("POST", "/confirm-webhook"): ok({})})

    await gateway(payos).confirm_webhook("https://shop.example/api/v1/payments/payos/webhook")

    assert json.loads(payos.calls[0].content) == {
        "webhookUrl": "https://shop.example/api/v1/payments/payos/webhook"
    }
