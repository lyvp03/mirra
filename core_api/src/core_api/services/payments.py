"""PaymentService (B6 3-3): the payment row of an order. In C5 only cash on delivery exists:
`start` records `UNPAID` for the order total; VietQR answers `FEATURE_DISABLED` until the payOS
gateway arrives (roadmap C6; ADR 0025 D4). Webhook, reconcile and refunds come with it."""

from __future__ import annotations

from uuid import UUID

from core_api.adapters.payments import PaymentGateway
from core_api.core.errors import AppError
from core_api.core.uow import UnitOfWork
from core_api.domain.orders import PaymentMethod, PaymentStatus
from core_api.models.orders import Order, Payment
from core_api.repositories.orders import PaymentRepository


class PaymentService:
    def __init__(self, gateway: PaymentGateway | None = None) -> None:
        self._gateway = gateway  # None until C6

    async def start(
        self, uow: UnitOfWork, order: Order, method: PaymentMethod, amount: int
    ) -> Payment:
        """Inside the placing transaction: one payment per order (B4 4.14), `amount` the total
        the gateway will be told to collect (B4 6-2)."""
        if method is not PaymentMethod.COD:
            raise AppError("FEATURE_DISABLED", "VietQR arrives with the payment milestone")
        payment = Payment(
            order_id=order.id, method=method, status=PaymentStatus.UNPAID, amount=amount
        )
        await PaymentRepository(uow.session).add(payment)
        return payment

    async def mark_refund_required(self, uow: UnitOfWork, order_id: UUID) -> bool:
        """Side effect REFUND_REQUIRED_IF_PAID (B6 3-3-1): a paid payment now waits for its
        refund (UC23.2); an unpaid one is left alone. Answers whether anything changed."""
        payment = await PaymentRepository(uow.session).get_by_order(order_id)
        if payment is None or payment.status != PaymentStatus.PAID:
            return False
        payment.status = PaymentStatus.REFUND_REQUIRED
        await uow.session.flush()
        return True
