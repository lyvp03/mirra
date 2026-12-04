"""Payment rules (B6 3-3; B5 2-5, 5-1, 7-2; ADR 0026): the payOS signatures, the payment
deadline, the outcomes of a webhook and the notes the system writes into the order history.

Facts about payOS marked [payOS: verify] were read from payos.vn on 2026-12-03 and are checked
again on the first live run (ADR 0026 D2).
"""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

# History notes of SYSTEM transitions, in Vietnamese because S18 shows them (ADR 0026 D12).
NOTE_PAYMENT_TIMEOUT = "Quá hạn thanh toán"
NOTE_LATE_PAYMENT = "Thanh toán đến muộn, mở lại đơn"
NOTE_LATE_PAYMENT_FOUND = "Đã nhận thanh toán khi đối soát"


class PaymentOutcome(StrEnum):
    """What `PaymentService.handle_payos_webhook` did with a valid notice (plan C6 rule 5)."""

    PAID = "PAID"
    DUPLICATE = "DUPLICATE"  # the reference was seen, or the payment is no longer UNPAID
    LATE_PAID_REOPENED = "LATE_PAID_REOPENED"
    LATE_PAID_REFUND = "LATE_PAID_REFUND"
    IGNORED_UNKNOWN_CODE = "IGNORED_UNKNOWN_CODE"  # payOS's URL check (rule 6)
    IGNORED_NOT_PAID = "IGNORED_NOT_PAID"  # `success: false`: acked, nothing to do


class PaymentDeadline:
    """`expires_at` of a VietQR order: its creation plus `order.payment_timeout_minutes`
    (plan C6 rule 4; `payments` has no time column, B4 7)."""

    @staticmethod
    def expires_at(created_at: datetime, minutes: int) -> datetime:
        return created_at + timedelta(minutes=minutes)


def _signature_value(value: Any) -> str:
    """payOS's string of one value: null -> "", booleans -> true/false, lists and objects ->
    compact JSON, everything else as text [payOS: verify]."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list | dict):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def signature_string(data: Mapping[str, Any]) -> str:
    """`key=value&key=value…` with the keys sorted [payOS: verify]."""
    return "&".join(f"{key}={_signature_value(data[key])}" for key in sorted(data))


def payos_signature(data: Mapping[str, Any], checksum_key: str) -> str:
    """HMAC-SHA256 hex of the signature string, as payOS signs its webhook `data` and expects
    the request signature [payOS: verify]."""
    digest = hmac.new(checksum_key.encode(), signature_string(data).encode(), hashlib.sha256)
    return digest.hexdigest()


def payos_request_signature(
    amount: int,
    cancel_url: str,
    description: str,
    order_code: int,
    return_url: str,
    checksum_key: str,
) -> str:
    """The signature of `POST /v2/payment-requests`: over exactly these five fields
    [payOS: verify]."""
    fields = {
        "amount": amount,
        "cancelUrl": cancel_url,
        "description": description,
        "orderCode": order_code,
        "returnUrl": return_url,
    }
    return payos_signature(fields, checksum_key)


def verify_signature(data: Mapping[str, Any], checksum_key: str, signature: str) -> bool:
    """Constant-time comparison (B5 2-5)."""
    return hmac.compare_digest(payos_signature(data, checksum_key), str(signature))
