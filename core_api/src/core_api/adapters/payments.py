"""PaymentGateway (B6 3-3 <<interface>>) and its two adapters: `PayOSGateway` for payOS and
`FakePaymentGateway` for development, tests and the demo (ADR 0026 D1), plus the Redis cache of
payment links (D13: B4 keeps no QR column).

Everything about payOS marked [payOS: verify] is checked on the first live run (ADR 0026 D2).
"""

from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import httpx
from redis.asyncio import Redis

from core_api.core.errors import AppError
from core_api.domain.payments import payos_request_signature, payos_signature, verify_signature

logger = logging.getLogger(__name__)

PAYOS_BASE_URL = "https://api-merchant.payos.vn"
PAYOS_PAYMENT_PAGE = "https://pay.payos.vn/web"  # [payOS: verify] the page of a link id
PAYOS_TIMEOUT_SECONDS = 10.0
PAYOS_OK = "00"
VIETNAM = timezone(timedelta(hours=7))  # payOS timestamps are Vietnam local time [payOS: verify]
FAKE_CHECKSUM_KEY = "fake"
FAKE_BIN = "970422"  # a bank BIN; the fake's account is not real


@dataclass(frozen=True)
class BankAccount:
    """Where the buyer transfers to (S08 "thông tin tài khoản")."""

    bin: str
    account_number: str
    account_name: str


@dataclass(frozen=True)
class PaymentLink:
    gateway_ref: str  # payOS paymentLinkId
    qr_code: str | None  # the VietQR payload; None when rebuilt from a status query (rule 3)
    checkout_url: str
    expires_at: datetime
    account: BankAccount | None


@dataclass(frozen=True)
class PaymentNotice:
    """What a webhook or a status query says about one order code."""

    code: int
    txn_id: str
    amount: int
    paid: bool
    link_id: str | None = None
    paid_at: datetime | None = None


class PaymentGateway(ABC):
    @abstractmethod
    async def create_link(
        self, code: int, amount: int, description: str, expires_at: datetime
    ) -> PaymentLink:
        """AppError PAYMENT_GATEWAY_ERROR when the gateway refuses or cannot be reached."""

    @abstractmethod
    def parse_webhook(self, body: bytes) -> PaymentNotice:
        """AppError INVALID_SIGNATURE when the body is not the gateway's."""

    @abstractmethod
    async def get_status(self, code: int) -> PaymentNotice | None:
        """None when the gateway cannot be reached: unreachable is not unpaid (B6 3-5)."""

    @abstractmethod
    async def cancel_link(self, code: int) -> None:
        """AppError PAYMENT_GATEWAY_ERROR on failure; callers treat it as best effort."""


# --------------------------------------------------------------------------- payOS


def parse_payos_webhook(body: bytes, checksum_key: str) -> PaymentNotice:
    """The webhook body `{code, desc, success, data, signature}`; `signature` is over `data`
    [payOS: verify]. Shared by the real and the fake gateway."""
    try:
        payload = json.loads(body)
        data = payload["data"]
        signature = payload["signature"]
        if not isinstance(data, dict) or not isinstance(signature, str):
            raise TypeError
    except (ValueError, KeyError, TypeError) as exc:
        raise AppError("INVALID_SIGNATURE", "Not a payOS webhook body") from exc
    if not verify_signature(data, checksum_key, signature):
        raise AppError("INVALID_SIGNATURE", "The signature does not match the data")
    try:
        code = int(data["orderCode"])
        amount = int(data["amount"])
    except (KeyError, TypeError, ValueError) as exc:
        raise AppError("INVALID_SIGNATURE", "orderCode and amount are needed") from exc
    paid = payload.get("success") is True and str(data.get("code")) == PAYOS_OK
    return PaymentNotice(
        code=code,
        txn_id=str(data.get("reference") or ""),
        amount=amount,
        paid=paid,
        link_id=data.get("paymentLinkId"),
        paid_at=_parse_payos_time(data.get("transactionDateTime")),
    )


def _parse_payos_time(value: Any) -> datetime | None:
    """`2023-02-04 18:25:00` in Vietnam time [payOS: verify]; unreadable -> None."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=VIETNAM)
    except ValueError:
        return None


class PayOSGateway(PaymentGateway):
    """payOS merchant API v2 [payOS: verify]: `x-client-id` and `x-api-key` headers, bodies
    signed with the checksum key."""

    def __init__(
        self,
        client: httpx.AsyncClient,
        client_id: str,
        api_key: str,
        checksum_key: str,
        *,
        base_url: str = PAYOS_BASE_URL,
        return_url: str,
        cancel_url: str,
        timeout: float = PAYOS_TIMEOUT_SECONDS,
    ) -> None:
        self._client = client
        self._headers = {"x-client-id": client_id, "x-api-key": api_key}
        self._checksum_key = checksum_key
        self._base_url = base_url.rstrip("/")
        self._return_url = return_url
        self._cancel_url = cancel_url
        self._timeout = timeout

    async def create_link(
        self, code: int, amount: int, description: str, expires_at: datetime
    ) -> PaymentLink:
        return_url = self._return_url.format(code=f"{code:010d}")
        cancel_url = self._cancel_url.format(code=f"{code:010d}")
        body = {
            "orderCode": code,
            "amount": amount,
            "description": description,
            "returnUrl": return_url,
            "cancelUrl": cancel_url,
            "expiredAt": int(expires_at.timestamp()),  # unix seconds [payOS: verify]
            "signature": payos_request_signature(
                amount, cancel_url, description, code, return_url, self._checksum_key
            ),
        }
        answer = await self._call("POST", "/v2/payment-requests", body)
        if answer.get("code") != PAYOS_OK:
            # payOS refuses a second link for an orderCode [payOS: verify]: a half-created one
            # is found by a status query and its page used (plan C6 rule 2).
            existing = await self._pending_link(code, expires_at)
            if existing is not None:
                return existing
            raise AppError("PAYMENT_GATEWAY_ERROR", f"payOS answered {answer.get('code')!r}")
        data = answer.get("data") or {}
        try:
            return PaymentLink(
                gateway_ref=str(data["paymentLinkId"]),
                qr_code=str(data["qrCode"]),
                checkout_url=str(data["checkoutUrl"]),
                expires_at=expires_at,
                account=BankAccount(
                    str(data["bin"]), str(data["accountNumber"]), str(data["accountName"])
                ),
            )
        except KeyError as exc:
            raise AppError("PAYMENT_GATEWAY_ERROR", f"payOS answer lacks {exc}") from exc

    async def _pending_link(self, code: int, expires_at: datetime) -> PaymentLink | None:
        status = await self._status_data(code)
        if status is None or status.get("status") != "PENDING" or not status.get("id"):
            return None
        return PaymentLink(
            gateway_ref=str(status["id"]),
            qr_code=None,  # a status query carries no QR [payOS: verify]
            checkout_url=f"{PAYOS_PAYMENT_PAGE}/{status['id']}",
            expires_at=expires_at,
            account=None,
        )

    def parse_webhook(self, body: bytes) -> PaymentNotice:
        return parse_payos_webhook(body, self._checksum_key)

    async def get_status(self, code: int) -> PaymentNotice | None:
        """`GET /v2/payment-requests/{code}`: `status` PAID, PENDING, CANCELLED or EXPIRED and
        the transactions [payOS: verify]. None when payOS cannot be reached."""
        try:
            data = await self._status_data(code)
        except AppError:
            return None
        if data is None:
            return PaymentNotice(code, "", 0, False)  # payOS knows no such link: unpaid
        transactions = data.get("transactions") or []
        first = transactions[0] if transactions else {}
        return PaymentNotice(
            code=code,
            txn_id=str(first.get("reference") or ""),
            amount=int(first.get("amount") or data.get("amountPaid") or 0),
            paid=data.get("status") == "PAID",
            link_id=data.get("id"),
            paid_at=_parse_payos_time(first.get("transactionDateTime")),
        )

    async def _status_data(self, code: int) -> dict[str, Any] | None:
        answer = await self._call("GET", f"/v2/payment-requests/{code}")
        if answer.get("code") != PAYOS_OK:
            return None
        return answer.get("data") or None

    async def cancel_link(self, code: int) -> None:
        answer = await self._call(
            "POST",
            f"/v2/payment-requests/{code}/cancel",
            {"cancellationReason": "Đơn hàng đã hủy"},  # [payOS: verify]
        )
        if answer.get("code") != PAYOS_OK:
            raise AppError("PAYMENT_GATEWAY_ERROR", f"payOS answered {answer.get('code')!r}")

    async def confirm_webhook(self, webhook_url: str) -> None:
        """One-off registration of our webhook URL [payOS: verify] (`core-worker
        confirm-webhook`)."""
        answer = await self._call("POST", "/confirm-webhook", {"webhookUrl": webhook_url})
        if answer.get("code") not in (PAYOS_OK, None):
            raise AppError("PAYMENT_GATEWAY_ERROR", f"payOS answered {answer.get('code')!r}")

    async def _call(
        self, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        try:
            response = await self._client.request(
                method,
                f"{self._base_url}{path}",
                json=body,
                headers=self._headers,
                timeout=self._timeout,
            )
            answer = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            # Only the type: the text could quote the request.
            raise AppError(
                "PAYMENT_GATEWAY_ERROR", f"payOS unreachable: {type(exc).__name__}"
            ) from exc
        if not isinstance(answer, dict):
            raise AppError("PAYMENT_GATEWAY_ERROR", "payOS answered no object")
        return answer


# --------------------------------------------------------------------------- fake


class FakePaymentGateway(PaymentGateway):
    """A payOS that always answers (ADR 0026 D1): deterministic links, `pay()` records a payment
    in Redis and signs the webhook body payOS would send, `unreachable` makes every call fail."""

    def __init__(self, redis: Redis, web_url: str, checksum_key: str = FAKE_CHECKSUM_KEY) -> None:
        self._redis = redis
        self._web_url = web_url.rstrip("/")
        self._checksum_key = checksum_key
        self.unreachable = False
        self.cancelled: list[int] = []
        self.created: list[int] = []

    async def create_link(
        self, code: int, amount: int, description: str, expires_at: datetime
    ) -> PaymentLink:
        self._check_reachable()
        self.created.append(code)
        await self._redis.set(
            _fake_key("link", code),
            json.dumps({"amount": amount, "expires_at": expires_at.isoformat()}),
            ex=7 * 24 * 3600,
        )
        return PaymentLink(
            gateway_ref=f"fake-{code}",
            qr_code=f"00020101021238FAKE{code}5303704540{amount}5802VN6304",
            checkout_url=f"{self._web_url}/dev/payos/{code:010d}",
            expires_at=expires_at,
            account=BankAccount(FAKE_BIN, f"FAKE000{code}", "MIRRA FAKE"),
        )

    def parse_webhook(self, body: bytes) -> PaymentNotice:
        return parse_payos_webhook(body, self._checksum_key)

    async def pay(self, code: int, amount: int, reference: str | None = None) -> bytes:
        """The buyer paid: remembered for `get_status`; answers the signed webhook body."""
        now = datetime.now(UTC)
        reference = reference or f"FAKE{now:%y%m%d%H%M%S}{code % 1000:03d}"
        record = {"reference": reference, "amount": amount, "paid_at": now.isoformat()}
        await self._redis.set(_fake_key("paid", code), json.dumps(record), ex=7 * 24 * 3600)
        return self.webhook_body(code, amount, reference, now)

    def webhook_body(
        self, code: int, amount: int, reference: str, paid_at: datetime | None = None
    ) -> bytes:
        """A webhook body payOS would send, signed with the fake key [payOS: verify]."""
        paid_at = paid_at or datetime.now(UTC)
        data = {
            "orderCode": code,
            "amount": amount,
            "description": f"{code:010d}",
            "accountNumber": f"FAKE000{code}",
            "reference": reference,
            "transactionDateTime": paid_at.astimezone(VIETNAM).strftime("%Y-%m-%d %H:%M:%S"),
            "currency": "VND",
            "paymentLinkId": f"fake-{code}",
            "code": PAYOS_OK,
            "desc": "success",
            "counterAccountBankId": "",
            "counterAccountBankName": "",
            "counterAccountName": None,
            "counterAccountNumber": None,
            "virtualAccountName": "",
            "virtualAccountNumber": "",
        }
        payload = {
            "code": PAYOS_OK,
            "desc": "success",
            "success": True,
            "data": data,
            "signature": payos_signature(data, self._checksum_key),
        }
        return json.dumps(payload, ensure_ascii=False).encode()

    async def get_status(self, code: int) -> PaymentNotice | None:
        if self.unreachable:
            return None
        stored = await self._redis.get(_fake_key("paid", code))
        if stored is None:
            return PaymentNotice(code, "", 0, False, link_id=f"fake-{code}")
        record = json.loads(stored)
        return PaymentNotice(
            code=code,
            txn_id=record["reference"],
            amount=int(record["amount"]),
            paid=True,
            link_id=f"fake-{code}",
            paid_at=datetime.fromisoformat(record["paid_at"]),
        )

    async def cancel_link(self, code: int) -> None:
        self._check_reachable()
        self.cancelled.append(code)
        await self._redis.set(_fake_key("cancelled", code), "1", ex=7 * 24 * 3600)

    def _check_reachable(self) -> None:
        if self.unreachable:
            raise AppError("PAYMENT_GATEWAY_ERROR", "the fake payOS is switched off")


def _fake_key(kind: str, code: int) -> str:
    return f"core:fakepayos:{kind}:{code}"


# --------------------------------------------------------------------------- link cache


class PaymentLinkCache:
    """The `PaymentLink` of an open VietQR order, in Redis until well past its deadline (ADR
    0026 D13); rebuilt from the gateway when evicted."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def save(self, code: str, link: PaymentLink, ttl_seconds: int) -> None:
        record = asdict(link) | {"expires_at": link.expires_at.isoformat()}
        await self._redis.set(_cache_key(code), json.dumps(record), ex=max(ttl_seconds, 1))

    async def get(self, code: str) -> PaymentLink | None:
        stored = await self._redis.get(_cache_key(code))
        if stored is None:
            return None
        record = json.loads(stored)
        account = record.get("account")
        return PaymentLink(
            gateway_ref=record["gateway_ref"],
            qr_code=record.get("qr_code"),
            checkout_url=record["checkout_url"],
            expires_at=datetime.fromisoformat(record["expires_at"]),
            account=None if account is None else BankAccount(**account),
        )

    async def forget(self, code: str) -> None:
        await self._redis.delete(_cache_key(code))


def _cache_key(code: str) -> str:
    return f"core:payment:link:{code}"
