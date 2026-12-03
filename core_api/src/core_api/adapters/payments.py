"""PaymentGateway (B6 3-3 <<interface>>): what core asks of payOS. The adapter `PayOSGateway`
arrives with VietQR (roadmap C6); C5 names the interface so `PaymentService` is built for it."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class PaymentLink:
    gateway_ref: str
    qr_code: str
    checkout_url: str
    expires_at: datetime


@dataclass(frozen=True)
class PaymentNotice:
    """What a webhook or a status query says about one order code."""

    code: int
    txn_id: str
    amount: int
    paid: bool


class PaymentGateway(ABC):
    @abstractmethod
    async def create_link(
        self, code: int, amount: int, description: str, expires_at: datetime
    ) -> PaymentLink: ...

    @abstractmethod
    def parse_webhook(self, body: bytes) -> PaymentNotice:
        """AppError INVALID_SIGNATURE when the body is not payOS's."""

    @abstractmethod
    async def get_status(self, code: int) -> PaymentNotice | None: ...

    @abstractmethod
    async def cancel_link(self, code: int) -> None: ...
