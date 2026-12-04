"""PAY-01: the payOS signatures (plan C6 section 1 [payOS: verify]), the constant-time check and
the payment deadline (B5 7-2)."""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime, timedelta

import pytest

from core_api.domain.payments import (
    NOTE_LATE_PAYMENT,
    NOTE_LATE_PAYMENT_FOUND,
    NOTE_PAYMENT_TIMEOUT,
    PaymentDeadline,
    PaymentOutcome,
    payos_request_signature,
    payos_signature,
    signature_string,
    verify_signature,
)

KEY = "7a4d9c1e-checksum-key"
# The webhook `data` of payOS's sample, with the null, empty and nested values it carries.
WEBHOOK_DATA = {
    "orderCode": 123,
    "amount": 3000,
    "description": "VQRIO123",
    "accountNumber": "12345678",
    "reference": "TF230204212323",
    "transactionDateTime": "2023-02-04 18:25:00",
    "currency": "VND",
    "paymentLinkId": "124c33293c43417ab7879e14c8d9eb18",
    "code": "00",
    "desc": "Thành công",
    "counterAccountBankId": "",
    "counterAccountBankName": "",
    "counterAccountName": None,
    "counterAccountNumber": None,
    "virtualAccountName": "",
    "virtualAccountNumber": "",
}
# Written out by hand from the rules: keys sorted, null -> "", as payOS documents it.
WEBHOOK_STRING = (
    "accountNumber=12345678&amount=3000&code=00&counterAccountBankId=&counterAccountBankName=&"
    "counterAccountName=&counterAccountNumber=&currency=VND&desc=Thành công&"
    "description=VQRIO123&orderCode=123&paymentLinkId=124c33293c43417ab7879e14c8d9eb18&"
    "reference=TF230204212323&transactionDateTime=2023-02-04 18:25:00&virtualAccountName=&"
    "virtualAccountNumber="
)


def hmac_hex(message: str) -> str:
    return hmac.new(KEY.encode(), message.encode(), hashlib.sha256).hexdigest()


def test_pay01_the_webhook_signature_string_follows_the_payos_rules() -> None:
    assert signature_string(WEBHOOK_DATA) == WEBHOOK_STRING


def test_pay01_the_webhook_signature_is_hmac_sha256_of_that_string() -> None:
    assert payos_signature(WEBHOOK_DATA, KEY) == hmac_hex(WEBHOOK_STRING)
    assert verify_signature(WEBHOOK_DATA, KEY, hmac_hex(WEBHOOK_STRING))


def test_pay01_the_request_signature_covers_exactly_five_fields_sorted() -> None:
    expected = hmac_hex(
        "amount=445000&cancelUrl=https://m/c&description=2611031042&orderCode=2611031042"
        "&returnUrl=https://m/r"
    )

    assert (
        payos_request_signature(
            445_000, "https://m/c", "2611031042", 2611031042, "https://m/r", KEY
        )
        == expected
    )


@pytest.mark.parametrize(
    ("value", "text"),
    [
        (None, ""),
        (True, "true"),
        (False, "false"),
        (12, "12"),
        ([1, "a"], '[1,"a"]'),
        ({"b": 1}, '{"b":1}'),
    ],
)
def test_pay01_values_are_written_as_payos_writes_them(value, text: str) -> None:
    assert signature_string({"k": value}) == f"k={text}"


@pytest.mark.parametrize(
    "change",
    [{"amount": 3001}, {"orderCode": 124}, {"reference": "TF230204212324"}, {"code": "01"}],
)
def test_pay01_a_tampered_field_fails_the_check(change: dict) -> None:
    signature = payos_signature(WEBHOOK_DATA, KEY)

    assert not verify_signature(WEBHOOK_DATA | change, KEY, signature)
    assert not verify_signature(WEBHOOK_DATA, KEY + "x", signature)
    assert not verify_signature(
        WEBHOOK_DATA, KEY, signature[:-1] + ("0" if signature[-1] != "0" else "1")
    )
    assert not verify_signature(WEBHOOK_DATA, KEY, "")


def test_pay01_the_deadline_is_created_at_plus_the_setting() -> None:
    created = datetime(2026, 12, 3, 8, 0, tzinfo=UTC)

    assert PaymentDeadline.expires_at(created, 15) == created + timedelta(minutes=15)
    assert PaymentDeadline.expires_at(created, 5) == datetime(2026, 12, 3, 8, 5, tzinfo=UTC)


def test_pay01_the_outcomes_and_notes_are_what_the_plan_names() -> None:
    assert {o.value for o in PaymentOutcome} >= {
        "PAID",
        "DUPLICATE",
        "LATE_PAID_REOPENED",
        "LATE_PAID_REFUND",
        "IGNORED_UNKNOWN_CODE",
    }
    assert (NOTE_PAYMENT_TIMEOUT, NOTE_LATE_PAYMENT, NOTE_LATE_PAYMENT_FOUND) == (
        "Quá hạn thanh toán",
        "Thanh toán đến muộn, mở lại đơn",
        "Đã nhận thanh toán khi đối soát",
    )
