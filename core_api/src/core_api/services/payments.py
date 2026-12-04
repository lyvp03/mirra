"""PaymentService (B6 3-3, 5-1, 5-2; UC08; plan C6; ADR 0026).

`start` writes the payment row inside the placing transaction; payOS is called only after the
commit (`attach_link`), so no row lock waits on the network. The webhook, the reconciliation and
the SSE stream share `mark_paid` and the SYSTEM transitions. Refunds arrive with C7.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from core_api.adapters.email import EmailQueue
from core_api.adapters.payments import PaymentGateway, PaymentLink, PaymentLinkCache, PaymentNotice
from core_api.core.errors import AppError, FieldError
from core_api.core.jobs import Notifier
from core_api.core.repository import Page
from core_api.core.security import CurrentUser
from core_api.core.settings_provider import SettingsProvider
from core_api.core.uow import UnitOfWork
from core_api.domain.accounts import EmailTemplate
from core_api.domain.inventory import InsufficientStock
from core_api.domain.orders import OrderAccess, OrderStatus, PaymentMethod, PaymentStatus
from core_api.domain.payments import (
    NOTE_LATE_PAYMENT,
    NOTE_LATE_PAYMENT_FOUND,
    PaymentDeadline,
    PaymentOutcome,
)
from core_api.models.orders import Order, Payment
from core_api.repositories.orders import OrderRepository, PaymentRepository
from core_api.schemas.admin import RefundCmd, RefundRow
from core_api.schemas.orders import AccountOut, PaymentOut, PaymentStarted
from core_api.services.order_access import buyer_email, order_link, owned_order
from core_api.services.transitions import SystemTransitions

logger = logging.getLogger(__name__)

LINK_CACHE_MARGIN = timedelta(minutes=60)  # past the deadline, so S08 still shows the QR (D13)
STREAM_GRACE = timedelta(seconds=60)  # the stream closes this long after the deadline
PAID_LABEL = "Đã thanh toán, chờ xác nhận"  # S18 label mailed with ORDER_STATUS_CHANGED
CHANNEL = "mirra:payment:{code}"  # B5 6-3


def payment_channel(code: str) -> str:
    return CHANNEL.format(code=code)


@dataclass(frozen=True)
class PaymentEvent:
    """One `payment.status` frame of the SSE stream (B5 6-1)."""

    state: dict[str, Any]

    @property
    def type(self) -> str:
        return "payment.status"

    @property
    def data(self) -> dict[str, Any]:
        return self.state


@dataclass(frozen=True)
class PaymentFacts:
    """What the payment code needs of an order and its payment, copied inside the unit of work:
    ORM rows expire when it closes."""

    order_id: UUID
    code: str
    created_at: datetime
    order_status: str
    method: str
    status: str
    amount: int
    paid_at: datetime | None
    gateway_ref: str | None

    @classmethod
    def of(cls, order: Order, payment: Payment) -> PaymentFacts:
        return cls(
            order.id,
            order.code,
            order.created_at,
            str(order.status),
            str(payment.method),
            str(payment.status),
            payment.amount,
            payment.paid_at,
            payment.gateway_ref,
        )

    @property
    def open_vietqr(self) -> bool:
        return (
            self.method == PaymentMethod.VIETQR
            and self.order_status == OrderStatus.AWAITING_PAYMENT
        )


class PaymentService:
    def __init__(
        self,
        gateway: PaymentGateway,
        link_cache: PaymentLinkCache,
        notifier: Notifier,
        emails: EmailQueue,
        settings: SettingsProvider,
        uow_factory: Callable[[], UnitOfWork],
        web_url: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.gateway = gateway
        self._cache = link_cache
        self._notifier = notifier
        self._emails = emails
        self._settings = settings
        self._uow_factory = uow_factory
        self._web_url = web_url
        self._clock = clock
        self._transitions = SystemTransitions(clock)

    # ------------------------------------------------------------------ placing (B6 5-1)

    async def start(
        self, uow: UnitOfWork, order: Order, method: PaymentMethod, amount: int
    ) -> Payment:
        """Inside the placing transaction: one UNPAID payment per order (B4 4.14), `amount` what
        the gateway will collect (B4 6-2). No gateway call here."""
        payment = Payment(
            order_id=order.id, method=method, status=PaymentStatus.UNPAID, amount=amount
        )
        await PaymentRepository(uow.session).add(payment)
        return payment

    async def attach_link(self, facts: PaymentFacts) -> PaymentLink | None:
        """After the commit: the payOS link, its id saved on the payment in its own transaction
        and the link cached. A failure is logged and answered as None (ADR 0026 D3)."""
        minutes = await self.timeout_minutes()
        expires_at = PaymentDeadline.expires_at(facts.created_at, minutes)
        try:
            link = await self.gateway.create_link(
                int(facts.code), facts.amount, facts.code, expires_at
            )
        except AppError as exc:
            logger.warning("No payment link for order %s: %s", facts.code, exc.detail)
            return None
        async with self._uow_factory() as uow:
            payment = await PaymentRepository(uow.session).get_by_order(
                facts.order_id, for_update=True
            )
            if payment is not None and payment.gateway_ref != link.gateway_ref:
                payment.gateway_ref = link.gateway_ref
            await uow.commit()
        ttl = int(minutes * 60 + LINK_CACHE_MARGIN.total_seconds())
        await self._cache.save(facts.code, link, ttl)
        return link

    async def started_for(self, facts: PaymentFacts) -> PaymentStarted:
        """`PlacedOrder.payment` (ADR 0026): the link of an open VietQR order, from the cache or
        created now; `link_error` when the gateway fails. COD answers the nulls."""
        if not facts.open_vietqr:
            return self.started(facts, None, None, None)
        minutes = await self.timeout_minutes()
        # A cached link counts only once the payment knows its id: a stale cache entry (the
        # code sequence restarted) must never leave `gateway_ref` empty.
        link = await self._cache.get(facts.code) if facts.gateway_ref else None
        if link is None or link.gateway_ref != facts.gateway_ref:
            link = await self.attach_link(facts)
        return self.started(
            facts,
            link,
            PaymentDeadline.expires_at(facts.created_at, minutes),
            None if link is not None else "PAYMENT_GATEWAY_ERROR",
        )

    @staticmethod
    def started(
        facts: PaymentFacts,
        link: PaymentLink | None,
        expires_at: datetime | None,
        link_error: str | None,
    ) -> PaymentStarted:
        account = None if link is None or link.account is None else AccountOut(**vars(link.account))
        return PaymentStarted(
            method=facts.method,
            status=facts.status,
            amount=facts.amount,
            qr_code=None if link is None else link.qr_code,
            checkout_url=None if link is None else link.checkout_url,
            expires_at=expires_at,
            account=account,
            link_error=link_error,
        )

    # ------------------------------------------------------------------ GET /orders/{code}/payment

    async def get(self, code: str, access: OrderAccess) -> PaymentOut:
        """S08's data; a missing link is re-created here, 502 only when that fails too."""
        link_days = int(await self._settings.get("order.guest_link_days"))
        minutes = await self.timeout_minutes()
        async with self._uow_factory() as uow:
            order = await owned_order(uow, code, access, self._clock(), link_days)
            payment = await PaymentRepository(uow.session).get_by_order(order.id)
            if payment is None:
                raise RuntimeError(f"order {code} has no payment row")  # B4 4.14: always one
            facts = PaymentFacts.of(order, payment)
        started = await self.started_for(facts)
        if started.link_error is not None:
            raise AppError("PAYMENT_GATEWAY_ERROR", "payOS did not give a payment link")
        return PaymentOut(
            **started.model_dump(),
            paid_at=facts.paid_at,
            order_status=facts.order_status,
            deadline_minutes=minutes,
        )

    # ------------------------------------------------------------------ webhook (B6 5-2)

    async def handle_payos_webhook(self, body: bytes) -> PaymentOutcome:
        """Plan C6 rules 5-7. Idempotent on `txn_id`; the order row is locked, so a webhook, a
        buyer cancel and the expiry job on one order run one after the other."""
        notice = self.gateway.parse_webhook(body)
        if not notice.paid:
            return PaymentOutcome.IGNORED_NOT_PAID
        code = f"{notice.code:010d}"
        try:
            async with self._uow_factory() as uow:
                payments = PaymentRepository(uow.session)
                if notice.txn_id and await payments.get_by_txn(notice.txn_id) is not None:
                    return PaymentOutcome.DUPLICATE
                order = await OrderRepository(uow.session).get_by_code(code, for_update=True)
                if order is None:
                    logger.warning("payOS webhook for unknown order %s", code)
                    return PaymentOutcome.IGNORED_UNKNOWN_CODE
                payment = await payments.get_by_order(order.id, for_update=True)
                if payment is None or payment.amount != notice.amount:
                    logger.error("payOS webhook amount mismatch on order %s", code)
                    raise AppError(
                        "VALIDATION_ERROR",
                        "The amount differs from the payment",
                        errors=[FieldError("data.amount", "does not match the order")],
                        status=400,  # ADR 0026 D7
                    )
                if payment.status != PaymentStatus.UNPAID:
                    return PaymentOutcome.DUPLICATE
                if order.status == OrderStatus.AWAITING_PAYMENT:
                    outcome = await self._paid_in_time(uow, order, payment, notice)
                elif order.status == OrderStatus.CANCELLED:
                    outcome = await self._paid_late(uow, order, payment, notice)
                else:
                    return PaymentOutcome.DUPLICATE
                await uow.commit()
        except IntegrityError:  # two deliveries of one reference at once: txn_id UNIQUE
            return PaymentOutcome.DUPLICATE
        return outcome

    async def _paid_in_time(
        self, uow: UnitOfWork, order: Order, payment: Payment, notice: PaymentNotice
    ) -> PaymentOutcome:
        self.mark_paid(payment, notice)
        await self._transitions.transition(uow, order, OrderStatus.AWAITING_CONFIRMATION, None)
        await self._after_payment(uow, order, PAID_LABEL)
        return PaymentOutcome.PAID

    async def _paid_late(
        self, uow: UnitOfWork, order: Order, payment: Payment, notice: PaymentNotice
    ) -> PaymentOutcome:
        """B6 3-3-1 last row, ADR 0026 D9: reopened when the stock can be taken again, else the
        payment waits for its refund and the order stays CANCELLED."""
        self.mark_paid(payment, notice)
        to = await buyer_email(uow, order)
        try:
            await self._transitions.transition(
                uow, order, OrderStatus.AWAITING_CONFIRMATION, NOTE_LATE_PAYMENT
            )
        except InsufficientStock:
            payment.status = PaymentStatus.REFUND_REQUIRED
            await uow.session.flush()
            self._queue(
                uow,
                order,
                payment.status,
                to,
                EmailTemplate.LATE_PAYMENT,
                reopened=False,
                amount=payment.amount,
            )
            return PaymentOutcome.LATE_PAID_REFUND
        self._queue(
            uow,
            order,
            payment.status,
            to,
            EmailTemplate.LATE_PAYMENT,
            reopened=True,
            amount=payment.amount,
        )
        return PaymentOutcome.LATE_PAID_REOPENED

    def mark_paid(self, payment: Payment, notice: PaymentNotice) -> None:
        """Side effect MARK_PAID: PAID, the gateway reference and the moment."""
        payment.status = PaymentStatus.PAID
        payment.txn_id = notice.txn_id or None
        payment.paid_at = notice.paid_at or self._clock()
        if notice.link_id and not payment.gateway_ref:
            payment.gateway_ref = notice.link_id

    async def _after_payment(self, uow: UnitOfWork, order: Order, label: str) -> None:
        """NOTIFY_PAYMENT and the `ORDER_STATUS_CHANGED` mail, after the commit."""
        to = await buyer_email(uow, order)
        self._queue(
            uow,
            order,
            PaymentStatus.PAID,
            to,
            EmailTemplate.ORDER_STATUS_CHANGED,
            status_label=label,
            tracking_no=None,
            note=None,
        )

    def _queue(
        self,
        uow: UnitOfWork,
        order: Order,
        payment_status: str,
        to: str,
        template: EmailTemplate,
        **extra: Any,
    ) -> None:
        code, order_status = order.code, str(order.status)
        params = {
            "name": order.receiver_name,
            "code": code,
            "link": order_link(self._web_url, order, None),
            **extra,
        }
        uow.after_commit(lambda: self._emails.enqueue(template, to, params))
        uow.after_commit(lambda: self.notify(code, payment_status, order_status))

    async def notify(self, code: str, status: str, order_status: str) -> None:
        """`mirra:payment:{code}` `{status, order_status}` (B5 6-3); the stream re-reads."""
        await self._notifier.notify(
            payment_channel(code), {"status": str(status), "order_status": str(order_status)}
        )

    # ------------------------------------------------------------------ refunds (UC23.2)

    async def list_refunds(
        self, status: PaymentStatus, page: int, page_size: int
    ) -> Page[RefundRow]:
        """`GET /admin/refunds` (B5 3-4): REFUND_REQUIRED by default, REFUNDED for the done
        ones, the payment paid longest ago first."""
        async with self._uow_factory() as uow:
            payments, total = await PaymentRepository(uow.session).refunds(status, page, page_size)
            items = [await self._refund_row(uow, payment) for payment in payments]
        return Page(items, page, page_size, total)

    async def record_refund(
        self, payment_id: UUID, cmd: RefundCmd, actor: CurrentUser
    ) -> RefundRow:
        """UC23.2: the Admin transferred the money outside the system; the payment becomes
        REFUNDED with the reference and the moment, the buyer gets the `REFUNDED` mail. The note
        is mailed and logged, not stored (B4 has no column)."""
        async with self._uow_factory() as uow:
            payment = await PaymentRepository(uow.session).get_locked(payment_id)
            if payment is None:
                raise AppError("NOT_FOUND", "No such payment")
            if payment.status != PaymentStatus.REFUND_REQUIRED:
                raise AppError(
                    "INVALID_TRANSITION", f"Payment is {payment.status}, not REFUND_REQUIRED"
                )
            order = await OrderRepository(uow.session).get(payment.order_id)
            if order is None:
                raise RuntimeError(f"payment {payment_id} has no order")
            payment.status = PaymentStatus.REFUNDED
            payment.refund_txn_ref = cmd.refund_txn_ref
            payment.refunded_at = self._clock()
            await uow.session.flush()
            to = await buyer_email(uow, order)
            self._queue(
                uow,
                order,
                payment.status,
                to,
                EmailTemplate.REFUNDED,
                amount=payment.amount,
                refund_txn_ref=cmd.refund_txn_ref,
                note=cmd.note,
            )
            logger.info(
                "Refund of order %s recorded by %s (ref %s)%s",
                order.code,
                actor.id,
                cmd.refund_txn_ref,
                "" if cmd.note is None else f": {cmd.note}",
            )
            row = await self._refund_row(uow, payment, order)
            await uow.commit()
        return row

    async def _refund_row(
        self, uow: UnitOfWork, payment: Payment, order: Order | None = None
    ) -> RefundRow:
        order = order or await OrderRepository(uow.session).get(payment.order_id)
        if order is None:
            raise RuntimeError(f"payment {payment.id} has no order")
        return RefundRow(
            payment_id=payment.id,
            order_id=order.id,
            order_code=order.code,
            method=payment.method,
            status=payment.status,
            amount=payment.amount,
            paid_at=payment.paid_at,
            email=await buyer_email(uow, order),
            receiver_name=order.receiver_name,
            order_status=order.status,
            refund_txn_ref=payment.refund_txn_ref,
            refunded_at=payment.refunded_at,
        )

    # ------------------------------------------------------------------ reconcile (B6 3-5)

    async def reconcile(self, uow: UnitOfWork, order: Order) -> bool | None:
        """Before an unpaid order is cancelled: asks payOS. Paid → PAID and
        AWAITING_CONFIRMATION with its note (True); unpaid → False; unreachable → None."""
        notice = await self.gateway.get_status(int(order.code))
        if notice is None:
            return None
        if not notice.paid:
            return False
        payment = await PaymentRepository(uow.session).get_by_order(order.id, for_update=True)
        if payment is not None and payment.status == PaymentStatus.UNPAID:
            self.mark_paid(payment, notice)
            await self._transitions.transition(
                uow, order, OrderStatus.AWAITING_CONFIRMATION, NOTE_LATE_PAYMENT_FOUND
            )
            await self._after_payment(uow, order, PAID_LABEL)
        return True

    async def cancel_link_quietly(self, code: str) -> None:
        """Best effort (plan C6 rules 8, 10): a later payment goes through the late branch."""
        try:
            await self.gateway.cancel_link(int(code))
        except AppError as exc:
            logger.warning("Could not cancel the payment link of %s: %s", code, exc.detail)

    # ------------------------------------------------------------------ stream (B5 6-1)

    async def stream(self, code: str, access: OrderAccess) -> AsyncIterator[PaymentEvent]:
        """The current state at once, then whenever the channel speaks or every tick, re-read
        from the database; closes after a final state or `expires_at + 60 s`."""
        link_days = int(await self._settings.get("order.guest_link_days"))
        minutes = await self.timeout_minutes()
        async with self._uow_factory() as uow:
            order = await owned_order(uow, code, access, self._clock(), link_days)
            created_at = order.created_at
        state = await self._state(code, minutes)
        yield PaymentEvent(state)
        if _final(state):
            return
        closes_at = PaymentDeadline.expires_at(created_at, minutes) + STREAM_GRACE
        updates = self._notifier.subscribe(payment_channel(code))
        try:
            async for _ in updates:  # `{}` once subscribed, each message, `{}` while idle
                fresh = await self._state(code, minutes)
                if fresh != state:
                    state = fresh
                    yield PaymentEvent(state)
                if _final(state) or self._clock() >= closes_at:
                    return
        finally:
            await updates.aclose()

    async def _state(self, code: str, minutes: int) -> dict[str, Any]:
        async with self._uow_factory() as uow:
            order = await OrderRepository(uow.session).get_by_code(code)
            if order is None:
                raise AppError("NOT_FOUND", "The order is gone")
            payment = await PaymentRepository(uow.session).get_by_order(order.id)
            if payment is None:
                raise RuntimeError(f"order {code} has no payment row")
            facts = PaymentFacts.of(order, payment)
        expires_at = None
        if facts.open_vietqr:
            expires_at = PaymentDeadline.expires_at(facts.created_at, minutes)
        return {
            "status": facts.status,
            "order_status": facts.order_status,
            "paid_at": _iso(facts.paid_at),
            "expires_at": _iso(expires_at),
        }

    async def timeout_minutes(self) -> int:
        return int(await self._settings.get("order.payment_timeout_minutes"))


def _final(state: dict[str, Any]) -> bool:
    return (
        state["status"] != PaymentStatus.UNPAID
        or state["order_status"] != OrderStatus.AWAITING_PAYMENT
    )


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.astimezone(UTC).isoformat().replace("+00:00", "Z")
