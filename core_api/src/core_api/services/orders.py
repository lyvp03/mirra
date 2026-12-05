"""OrderService (B6 3-3; UC07, UC09, UC10, UC29; plans C5 and C6; ADRs 0025, 0026).

Every method is one unit of work. `place` is the sequence of B6 5-1 behind an advisory lock on the
idempotency key: locked variant rows, the quote recomputed, `StockPolicy.take`, the order and its
snapshot, the first history row, the payment, the Customer's cart lines gone, the `ORDER_PLACED`
mail after the commit, and for VietQR the payOS link after the commit too. Domain refusals become
`AppError`s with the codes of B5 7-1.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from core_api.adapters.email import EmailQueue
from core_api.core.errors import AppError, FieldError
from core_api.core.jobs import IdempotencyStore
from core_api.core.repository import Page
from core_api.core.security import CurrentUser
from core_api.core.settings_provider import SettingsProvider
from core_api.core.storage import ObjectStorage
from core_api.core.uow import UnitOfWork
from core_api.domain.accounts import EmailTemplate, normalise_email
from core_api.domain.cart import CartLine
from core_api.domain.inventory import InsufficientStock, LedgerReason, StockPolicy
from core_api.domain.orders import (
    FINAL_STATUSES,
    NOTE_PHONE_CHECKED,
    STAFF_TARGETS,
    STATUS_LABELS,
    ActorKind,
    Buyer,
    CannotCancel,
    InvalidTransition,
    OrderAccess,
    OrderAccessPolicy,
    OrderCodeGenerator,
    OrderFilter,
    OrderStateMachine,
    OrderStatus,
    PaymentMethod,
    PaymentStatus,
    PlaceOrderCmd,
    QuoteCmd,
    SideEffect,
    StaffAction,
    token_hash,
)
from core_api.domain.payments import NOTE_PAYMENT_TIMEOUT, PaymentDeadline
from core_api.domain.roles import Role
from core_api.domain.shipping import DistanceTierStrategy, ShippingLimits, ShippingQuote
from core_api.models.admin_units import Ward
from core_api.models.catalog import Product, ProductVariant
from core_api.models.orders import Order, OrderItem, Payment
from core_api.models.reviews import Review
from core_api.repositories.admin_units import AdminUnitRepository
from core_api.repositories.cart import CartItemRepository
from core_api.repositories.catalog import VariantRepository
from core_api.repositories.identity import UserRepository
from core_api.repositories.orders import LedgerRepository, OrderRepository, PaymentRepository
from core_api.repositories.reviews import ReviewRepository
from core_api.schemas.admin import (
    AdminActor,
    AdminHistoryOut,
    AdminOrderDetail,
    AdminOrderSummary,
    AdminPaymentOut,
    TransitionCmd,
)
from core_api.schemas.orders import (
    HistoryOut,
    OrderDetail,
    OrderItemOut,
    OrderPaymentOut,
    OrderSummary,
    PaymentBrief,
    PaymentStarted,
    PlacedOrderInfo,
    PlacedOrderOut,
    QuoteOut,
    QuoteProblem,
    ShippingOut,
)
from core_api.schemas.reviews import LineReview
from core_api.services.cart import IDEMPOTENCY_TTL, line_out, purchasable, variant_thumbnail
from core_api.services.order_access import buyer_email, order_link, owned_order, payment_link
from core_api.services.payments import PaymentFacts, PaymentService
from core_api.services.pricing import PricingService
from core_api.services.transitions import SystemTransitions

logger = logging.getLogger(__name__)

VIETNAM = timezone(timedelta(hours=7))
TOKEN_BYTES = 32  # plan C5 rule 4
PENDING = "pending_code"  # the placeholder saved before the commit (rule 5)


@dataclass(frozen=True)
class OrderDeps:
    uow_factory: Callable[[], UnitOfWork]
    pricing: PricingService
    storage: ObjectStorage
    idempotency: IdempotencyStore
    settings: SettingsProvider
    emails: EmailQueue
    payments: PaymentService
    web_url: str  # where the links in e-mails point


@dataclass(frozen=True)
class _Written:
    """What `_write_order` left in the transaction."""

    order: Order
    items: list[OrderItem]
    payment: Payment
    token: str | None
    mail_params: dict[str, Any]


@dataclass(frozen=True)
class _Priced:
    """The locked rows of a placement, priced and weighed."""

    rows: dict[UUID, tuple[ProductVariant, Product]]
    prices: dict[UUID, int]  # product id -> effective price
    subtotal: int
    weight_g: int


class OrderService:
    def __init__(
        self, deps: OrderDeps, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._deps = deps
        self._clock = clock
        self._machine = OrderStateMachine()
        self._stock = StockPolicy()
        self._codes = OrderCodeGenerator()
        self._access = OrderAccessPolicy()
        self._transitions = SystemTransitions(clock)

    # ------------------------------------------------------------------ UC07.1, UC07.2 quote

    async def quote(self, cmd: QuoteCmd) -> QuoteOut:
        """Prices now, stock without locks, fee from the ward (rule 1). Problems are listed per
        line, never a 409; an unknown ward is `INVALID_WARD`."""
        strategy = await self._strategy()
        now = self._clock()
        async with self._deps.uow_factory() as uow:
            wanted = [line.variant_id for line in cmd.lines]
            found = await VariantRepository(uow.session).get_many(wanted)
            rows = {variant.id: (variant, product) for variant, product in found}
            prices = await self._deps.pricing.of_products(uow, _base_prices(rows.values()), now)
            ward = None if cmd.ward_code is None else (await _ward(uow, cmd.ward_code))[0]
            lines, problems, subtotal, weight = self._quote_lines(cmd.lines, rows, prices)
            shipping = None if ward is None else strategy.quote(ward, weight, subtotal)
        return QuoteOut(
            lines=lines,
            subtotal=subtotal,
            weight_g=weight,
            shipping=None if shipping is None else _shipping_out(shipping),
            total=None if shipping is None else subtotal + shipping.fee,
            problems=problems,
        )

    def _quote_lines(
        self,
        wanted: Sequence[CartLine],
        rows: dict[UUID, tuple[ProductVariant, Product]],
        prices: dict[UUID, int],
    ) -> tuple[list, list[QuoteProblem], int, int]:
        """The lines found, their problems, and the subtotal and weight of the purchasable ones
        (UC07.1: shown, the order is refused only on `POST /orders`)."""
        lines, problems = [], []
        subtotal = weight = 0
        for line in wanted:
            if line.variant_id not in rows:
                problems.append(QuoteProblem(variant_id=line.variant_id, code="NOT_FOUND"))
                continue
            variant, product = rows[line.variant_id]
            price = prices.get(product.id)
            lines.append(line_out(self._deps.storage, line.quantity, variant, product, price))
            if not purchasable(product):
                problems.append(
                    QuoteProblem(variant_id=line.variant_id, code="PRODUCT_UNAVAILABLE")
                )
                continue
            if variant.stock < line.quantity:
                problems.append(
                    QuoteProblem(
                        variant_id=line.variant_id, code="OUT_OF_STOCK", available=variant.stock
                    )
                )
            subtotal += prices[product.id] * line.quantity
            weight += variant.weight_gram * line.quantity
        return lines, problems, subtotal, weight

    # ------------------------------------------------------------------ UC07 place

    async def place(self, cmd: PlaceOrderCmd, buyer: Buyer, idem_key: str) -> PlacedOrderOut:
        """Rules 3, 4, 5 and 7 of plan C5; VietQR adds the payOS link after the commit (plan C6
        rule 1). The same key answers the first result for 24 hours (B5 1-5); a placeholder
        left by a crash is resolved by looking the code up."""
        scope = _scope(buyer)
        stored = await self._deps.idempotency.get(idem_key, scope)
        if stored is not None and PENDING not in stored:
            return PlacedOrderOut.model_validate(stored)
        # Before the transaction: no second connection held while a row lock waits.
        strategy = await self._strategy()
        minutes = await self._deps.payments.timeout_minutes()
        async with self._deps.uow_factory() as uow:
            await uow.advisory_lock(_lock_key(scope, idem_key))
            replay = await self._replay(uow, idem_key, scope)
            if replay is not None:
                return replay
            email = await self._buyer_email(uow, buyer)
            written = await self._write_order(uow, cmd, buyer, strategy, minutes)
            params = written.mail_params
            uow.after_commit(
                lambda: self._deps.emails.enqueue(EmailTemplate.ORDER_PLACED, email, params)
            )
            await self._deps.idempotency.save(
                idem_key, scope, {PENDING: written.order.code}, IDEMPOTENCY_TTL
            )
            try:
                await uow.commit()
            except BaseException:
                await self._deps.idempotency.forget(idem_key, scope)
                raise
        facts = PaymentFacts.of(written.order, written.payment)  # committed, not expired
        started = await self._deps.payments.started_for(facts)
        out = _placed(written.order, written.items, started, written.token)
        await self._deps.idempotency.replace(
            idem_key, scope, out.model_dump(mode="json"), IDEMPOTENCY_TTL
        )
        return out

    async def _write_order(
        self,
        uow: UnitOfWork,
        cmd: PlaceOrderCmd,
        buyer: Buyer,
        strategy: DistanceTierStrategy,
        timeout_minutes: int,
    ) -> _Written:
        """The sequence of B6 5-1 inside the transaction, with the parameters of the
        `ORDER_PLACED` mail."""
        now = self._clock()
        priced = await self._lock_and_price(uow, cmd.lines, now)
        ward, _ = await _ward(uow, cmd.address.ward_code)
        shipping = strategy.quote(ward, priced.weight_g, priced.subtotal)
        total = priced.subtotal + shipping.fee
        if total != cmd.expected_total:
            raise AppError(
                "PRICE_CHANGED", f"The total is now {total}", extensions={"total": total}
            )
        # B6 3-3-1 "(new)": COD waits for the shop, VietQR for the payment.
        status = (
            OrderStatus.AWAITING_PAYMENT
            if cmd.payment_method is PaymentMethod.VIETQR
            else OrderStatus.AWAITING_CONFIRMATION
        )
        effects = self._machine.transition(None, status, ActorKind.BUYER)
        orders = OrderRepository(uow.session)
        code = self._codes.next(OrderCodeGenerator.day_of(now), await orders.next_sequence())
        token = None if buyer.user_id is not None else secrets.token_urlsafe(TOKEN_BYTES)
        order = Order(
            code=code,
            user_id=buyer.user_id,
            guest_email=None if buyer.user_id is not None else normalise_email(buyer.email or ""),
            guest_token_hash=None if token is None else token_hash(token),
            receiver_name=cmd.address.receiver_name,
            receiver_phone=cmd.address.receiver_phone,
            ward_code=cmd.address.ward_code,
            street=cmd.address.street,
            shipping_fee=shipping.fee,
            status=status,
        )
        await orders.add(order)
        items = [
            OrderItem(
                order_id=order.id,
                variant_id=line.variant_id,
                product_name=priced.rows[line.variant_id][1].name,
                color=priced.rows[line.variant_id][0].color,
                size=priced.rows[line.variant_id][0].size,
                unit_price=priced.prices[priced.rows[line.variant_id][1].id],
                quantity=line.quantity,
            )
            for line in cmd.lines
        ]
        await orders.add_items(items)
        if SideEffect.TAKE_STOCK in effects:
            await self._take_stock(uow, priced, cmd.lines, order.id, buyer.user_id)
        await orders.add_history(order.id, status, buyer.user_id, None)
        if SideEffect.CREATE_PAYMENT not in effects:
            raise RuntimeError("placing an order always creates its payment (B4 4.14)")
        payment = await self._deps.payments.start(uow, order, cmd.payment_method, total)
        if buyer.user_id is not None:  # D8: the ordered lines leave the cart
            cart = CartItemRepository(uow.session)
            for line in cmd.lines:
                await cart.delete_line(buyer.user_id, line.variant_id)
        params = self._placed_params(order, items, payment, token, timeout_minutes)
        return _Written(order, items, payment, token, params)

    async def _replay(self, uow: UnitOfWork, idem_key: str, scope: str) -> PlacedOrderOut | None:
        """Under the advisory lock: the saved answer, the answer rebuilt from the order a
        placeholder names (`order_token` null: the mail has the link), or None to place."""
        stored = await self._deps.idempotency.get(idem_key, scope)
        if stored is None:
            return None
        if PENDING not in stored:
            return PlacedOrderOut.model_validate(stored)
        orders = OrderRepository(uow.session)
        order = await orders.get_by_code(stored[PENDING])
        if order is None:  # the first attempt died before its commit
            await self._deps.idempotency.forget(idem_key, scope)
            return None
        items = [item for item, _, _ in await orders.items_of([order.id])]
        payment = await PaymentRepository(uow.session).get_by_order(order.id)
        if payment is None:
            raise RuntimeError(f"order {order.code} has no payment row")
        # The link comes from the cache or payOS again; the token cannot be answered twice.
        started = await self._deps.payments.started_for(PaymentFacts.of(order, payment))
        out = _placed(order, items, started, None)
        await self._deps.idempotency.replace(
            idem_key, scope, out.model_dump(mode="json"), IDEMPOTENCY_TTL
        )
        return out

    async def _buyer_email(self, uow: UnitOfWork, buyer: Buyer) -> str:
        if buyer.user_id is None:
            if not buyer.email:
                raise AppError(
                    "VALIDATION_ERROR", errors=[FieldError("guest_email", "needed for a guest")]
                )
            return normalise_email(buyer.email)
        account = await UserRepository(uow.session).get(buyer.user_id)
        if account is None:
            raise AppError("UNAUTHENTICATED", "The account no longer exists")
        return account.email

    async def _lock_and_price(
        self, uow: UnitOfWork, lines: Sequence[CartLine], now: datetime
    ) -> _Priced:
        """Row locks in id order (B6 7-2), then the published-and-priced check and the prices."""
        found = await VariantRepository(uow.session).lock_many([line.variant_id for line in lines])
        rows = {variant.id: (variant, product) for variant, product in found}
        for index, line in enumerate(lines):
            if line.variant_id not in rows or not purchasable(rows[line.variant_id][1]):
                raise AppError(
                    "PRODUCT_UNAVAILABLE",
                    "A product is not sold any more",
                    errors=[FieldError(f"lines.{index}", "not sold any more")],
                )
        prices = await self._deps.pricing.of_products(uow, _base_prices(rows.values()), now)
        subtotal = sum(prices[rows[line.variant_id][1].id] * line.quantity for line in lines)
        weight = sum(rows[line.variant_id][0].weight_gram * line.quantity for line in lines)
        return _Priced(rows, prices, subtotal, weight)

    async def _take_stock(
        self,
        uow: UnitOfWork,
        priced: _Priced,
        lines: Sequence[CartLine],
        order_id: UUID,
        actor_id: UUID | None,
    ) -> None:
        variants = [variant for variant, _ in priced.rows.values()]
        try:
            drafts = self._stock.take(variants, lines, order_id=order_id, actor_id=actor_id)
        except InsufficientStock as exc:
            index = next(i for i, line in enumerate(lines) if line.variant_id == exc.variant_id)
            raise AppError(
                "OUT_OF_STOCK",
                f"Only {exc.available} left",
                errors=[FieldError(f"lines.{index}", f"only {exc.available} left")],
                extensions={"available": exc.available},
            ) from exc
        await uow.session.flush()  # the stock, before the ledger rows
        await LedgerRepository(uow.session).add_all(drafts)

    def _placed_params(
        self,
        order: Order,
        items: Sequence[OrderItem],
        payment: Payment,
        token: str | None,
        timeout_minutes: int,
    ) -> dict[str, Any]:
        """The `ORDER_PLACED` mail; a VietQR order adds S08's link and the deadline (plan C6
        rule 11)."""
        subtotal = _subtotal(items)
        vietqr = payment.method == PaymentMethod.VIETQR
        deadline = PaymentDeadline.expires_at(order.created_at, timeout_minutes) if vietqr else None
        return {
            "name": order.receiver_name,
            "code": order.code,
            "link": self._link(order, token),
            "items": [
                {
                    "name": i.product_name,
                    "color": i.color,
                    "size": i.size,
                    "quantity": i.quantity,
                    "unit_price": i.unit_price,
                }
                for i in items
            ],
            "subtotal": subtotal,
            "shipping_fee": order.shipping_fee,
            "total": subtotal + order.shipping_fee,
            "payment_method": str(payment.method),
            "payment_url": payment_link(self._deps.web_url, order, token) if vietqr else None,
            "deadline": None
            if deadline is None
            else deadline.astimezone(VIETNAM).strftime("%H:%M ngày %d/%m/%Y"),
        }

    def _link(self, order: Order, token: str | None) -> str:
        return order_link(self._deps.web_url, order, token)

    # ------------------------------------------------------------------ UC09 list, detail

    async def list_mine(
        self, user: CurrentUser, status: OrderStatus | None, page: int, page_size: int
    ) -> Page[OrderSummary]:
        async with self._deps.uow_factory() as uow:
            found = await OrderRepository(uow.session).list_by_user(
                user.id, status, page, page_size
            )
            summaries = await self._summaries(uow, found.items)
        return Page(summaries, found.page, found.page_size, found.total)

    async def get(self, code: str, access: OrderAccess) -> OrderDetail:
        link_days = await self._link_days()
        async with self._deps.uow_factory() as uow:
            order = await self._owned(uow, code, access, link_days)
            return await self._detail(uow, order)

    async def _owned(
        self, uow: UnitOfWork, code: str, access: OrderAccess, link_days: int, *, lock: bool = False
    ) -> Order:
        """The order, once `OrderAccessPolicy` lets this caller see it (rule 6)."""
        return await owned_order(uow, code, access, self._clock(), link_days, lock=lock)

    async def _summaries(self, uow: UnitOfWork, orders: Sequence[Order]) -> list[OrderSummary]:
        ids = [order.id for order in orders]
        lines: dict[UUID, list[tuple[OrderItem, ProductVariant, Product]]] = {}
        for item, variant, product in await OrderRepository(uow.session).items_of(ids):
            lines.setdefault(item.order_id, []).append((item, variant, product))
        payments = await PaymentRepository(uow.session).by_orders(ids)
        return [
            self._summary(order, lines.get(order.id, []), payments[order.id]) for order in orders
        ]

    def _summary(
        self,
        order: Order,
        lines: Sequence[tuple[OrderItem, ProductVariant, Product]],
        payment: Payment,
    ) -> OrderSummary:
        items = [item for item, _, _ in lines]
        subtotal = _subtotal(items)
        first = lines[0] if lines else None
        return OrderSummary(
            id=order.id,
            code=order.code,
            status=order.status,
            created_at=order.created_at,
            subtotal=subtotal,
            total=subtotal + order.shipping_fee,
            item_count=sum(item.quantity for item in items),
            thumbnail_url=None
            if first is None
            else variant_thumbnail(self._deps.storage, first[1], first[2]),
            payment=PaymentBrief(method=payment.method, status=payment.status),
            tracking_no=order.tracking_no,
        )

    async def _detail(self, uow: UnitOfWork, order: Order) -> OrderDetail:
        orders = OrderRepository(uow.session)
        lines = await orders.items_of([order.id])
        payment = await PaymentRepository(uow.session).get_by_order(order.id)
        if payment is None:
            raise RuntimeError(f"order {order.code} has no payment row")  # B4 4.14: always one
        ward, province_name = await _ward(uow, order.ward_code)
        history = await orders.history_of(order.id)
        reviews = await ReviewRepository(uow.session).for_order(order.id)
        summary = self._summary(order, lines, payment)
        return OrderDetail(
            **summary.model_dump(exclude={"payment"}),
            items=[
                OrderItemOut(
                    variant_id=item.variant_id,
                    product_slug=product.slug,
                    product_name=item.product_name,
                    color=item.color,
                    size=item.size,
                    unit_price=item.unit_price,
                    quantity=item.quantity,
                    thumbnail_url=variant_thumbnail(self._deps.storage, variant, product),
                    review=_line_review(reviews.get(item.variant_id)),
                )
                for item, variant, product in lines
            ],
            shipping_fee=order.shipping_fee,
            receiver_name=order.receiver_name,
            receiver_phone=order.receiver_phone,
            street=order.street,
            ward_code=order.ward_code,
            ward_name=ward.name,
            province_name=province_name,
            payment=OrderPaymentOut(
                method=payment.method,
                status=payment.status,
                amount=payment.amount,
                paid_at=payment.paid_at,
            ),
            history=[
                HistoryOut(status=row.status, created_at=row.created_at, note=row.note)
                for row in history
            ],
            can_cancel=self._machine.can(
                OrderStatus(order.status), OrderStatus.CANCELLED, ActorKind.BUYER
            ),
        )

    # ------------------------------------------------------------------ UC10 cancel

    async def cancel_by_buyer(self, code: str, access: OrderAccess, reason: str) -> None:
        """Rule 8: the table's BUYER row to CANCELLED, stock back with its ledger rows, the
        payment to REFUND_REQUIRED when paid, the history row with the reason, the mail."""
        link_days = await self._link_days()
        async with self._deps.uow_factory() as uow:
            order = await self._owned(uow, code, access, link_days, lock=True)
            try:
                effects = self._machine.transition(
                    OrderStatus(order.status), OrderStatus.CANCELLED, ActorKind.BUYER
                )
            except CannotCancel as exc:
                raise AppError("CANNOT_CANCEL", exc.detail) from exc
            orders = OrderRepository(uow.session)
            items = [item for item, _, _ in await orders.items_of([order.id])]
            if SideEffect.GIVE_BACK_STOCK in effects:
                locked = await VariantRepository(uow.session).lock_many(
                    [item.variant_id for item in items]
                )
                drafts = self._stock.give_back(
                    [variant for variant, _ in locked],
                    items,
                    LedgerReason.ORDER_CANCELLED,
                    order_id=order.id,
                    actor_id=access.user_id,
                )
                await uow.session.flush()
                await LedgerRepository(uow.session).add_all(drafts)
            payment = await PaymentRepository(uow.session).get_by_order(order.id, for_update=True)
            if SideEffect.REFUND_REQUIRED_IF_PAID in effects:
                await self._mark_refund_required(uow, payment)
            order.status = OrderStatus.CANCELLED
            order.updated_at = self._clock()
            await orders.add_history(order.id, OrderStatus.CANCELLED, access.user_id, reason)
            to = await self._order_email(uow, order)
            params = {
                "name": order.receiver_name,
                "code": order.code,
                "link": self._link(order, access.token),
                "reason": reason,
            }
            uow.after_commit(
                lambda: self._deps.emails.enqueue(EmailTemplate.ORDER_CANCELLED, to, params)
            )
            if payment is not None and payment.method == PaymentMethod.VIETQR:
                # Plan C6 rule 10: S08 closes, payOS stops taking the money (best effort).
                code_, payment_status = order.code, str(payment.status)
                uow.after_commit(lambda: self._deps.payments.cancel_link_quietly(code_))
                uow.after_commit(
                    lambda: self._deps.payments.notify(code_, payment_status, "CANCELLED")
                )
            await uow.commit()

    @staticmethod
    async def _mark_refund_required(uow: UnitOfWork, payment: Payment | None) -> None:
        """Side effect REFUND_REQUIRED_IF_PAID (B6 3-3-1): a paid payment waits for its refund
        (UC23.2, C7); an unpaid one is left alone."""
        if payment is not None and payment.status == PaymentStatus.PAID:
            payment.status = PaymentStatus.REFUND_REQUIRED
            await uow.session.flush()

    # ------------------------------------------------------------------ UC29 expiry (B6 3-5)

    async def expire_unpaid(self, now: datetime) -> int:
        """Plan C6 rule 8: every VietQR order past the deadline, each in its own transaction;
        payOS is asked first (reconcile), and an order it cannot answer for waits for the next
        run. Answers how many orders were settled (paid or cancelled)."""
        minutes = await self._deps.payments.timeout_minutes()
        before = now - timedelta(minutes=minutes)
        async with self._deps.uow_factory() as uow:
            ids = await OrderRepository(uow.session).find_expired_unpaid(before)
        handled = 0
        for order_id in ids:
            try:
                handled += await self._expire_one(order_id, before)
            except Exception:  # one order never stops the others (B6 3-5); logged whole
                logger.exception("Expiring order %s failed", order_id)
        return handled

    async def _expire_one(self, order_id: UUID, before: datetime) -> int:
        async with self._deps.uow_factory() as uow:
            order = await OrderRepository(uow.session).get_locked(order_id)
            if order is None or order.status != OrderStatus.AWAITING_PAYMENT:
                return 0  # a webhook or the buyer won the race
            if order.created_at >= before:
                return 0
            payment = await PaymentRepository(uow.session).get_by_order(order.id, for_update=True)
            if (
                payment is None
                or payment.method != PaymentMethod.VIETQR
                or payment.status != PaymentStatus.UNPAID
            ):
                return 0
            paid = await self._deps.payments.reconcile(uow, order)
            if paid is None:
                logger.warning("payOS unreachable: order %s waits for the next run", order.code)
                return 0
            if not paid:
                await self._deps.payments.cancel_link_quietly(order.code)
                await self._transitions.transition(
                    uow, order, OrderStatus.CANCELLED, NOTE_PAYMENT_TIMEOUT
                )
                to = await buyer_email(uow, order)
                params = {
                    "name": order.receiver_name,
                    "code": order.code,
                    "link": self._link(order, None),
                    "reason": NOTE_PAYMENT_TIMEOUT,
                }
                code_ = order.code
                uow.after_commit(
                    lambda: self._deps.emails.enqueue(EmailTemplate.ORDER_CANCELLED, to, params)
                )
                uow.after_commit(lambda: self._deps.payments.notify(code_, "UNPAID", "CANCELLED"))
            await uow.commit()
            return 1

    # ------------------------------------------------------------------ UC09 1a (D2)

    async def resend_tracking_link(self, code: str, email: str) -> None:
        """Answers nothing either way. When the e-mail is the guest order's and the link is
        still valid, the token is rotated and the new link mailed."""
        link_days = await self._link_days()
        now = self._clock()
        async with self._deps.uow_factory() as uow:
            orders = OrderRepository(uow.session)
            order = await orders.get_by_code(code, for_update=True)
            if order is None or order.guest_email != normalise_email(email):
                return
            closed_at = None
            if order.status in FINAL_STATUSES:
                closed_at = await orders.closed_at(order.id)
            if self._access.link_expired(closed_at, now, link_days):
                return
            token = secrets.token_urlsafe(TOKEN_BYTES)
            order.guest_token_hash = token_hash(token)
            order.updated_at = now
            to = order.guest_email
            params = {
                "name": order.receiver_name,
                "code": order.code,
                "link": self._link(order, token),
            }
            uow.after_commit(
                lambda: self._deps.emails.enqueue(EmailTemplate.ORDER_TRACKING_LINK, to, params)
            )
            await uow.commit()

    # ------------------------------------------------------------------ UC20, UC23.1 staff

    async def search(self, f: OrderFilter, page: int, page_size: int) -> Page[AdminOrderSummary]:
        """UC20.1: every order, newest first, with the buyer's e-mail and BR13's flag."""
        async with self._deps.uow_factory() as uow:
            found = await OrderRepository(uow.session).search(f, page, page_size)
            summaries = await self._admin_summaries(uow, found.items)
        return Page(summaries, found.page, found.page_size, found.total)

    async def admin_detail(self, order_id: UUID, actor: CurrentUser) -> AdminOrderDetail:
        async with self._deps.uow_factory() as uow:
            order = await OrderRepository(uow.session).get(order_id)
            if order is None:
                raise AppError("NOT_FOUND", "No such order")
            return await self._admin_detail(uow, order, actor)

    async def staff_transition(
        self, order_id: UUID, action: StaffAction, actor: CurrentUser, cmd: TransitionCmd
    ) -> AdminOrderDetail:
        """B5 3-3's six routes through one method (B6 8): the row of B6 3-3-1 for STAFF or
        ADMIN decides, its effects run here, the history row names the actor, the buyer gets
        `ORDER_STATUS_CHANGED` or `ORDER_CANCELLED` and S08 is told when the payment changes."""
        kind = ActorKind.ADMIN if actor.role is Role.ADMIN else ActorKind.STAFF
        to = STAFF_TARGETS[action]
        async with self._deps.uow_factory() as uow:
            orders = OrderRepository(uow.session)
            order = await orders.get_locked(order_id)
            if order is None:
                raise AppError("NOT_FOUND", "No such order")
            try:
                effects = self._machine.transition(OrderStatus(order.status), to, kind)
            except InvalidTransition as exc:
                raise AppError("INVALID_TRANSITION", exc.detail) from exc
            payment = await PaymentRepository(uow.session).get_by_order(order.id, for_update=True)
            if payment is None:
                raise RuntimeError(f"order {order.code} has no payment row")
            note = _check_input(action, cmd, order, payment, effects)
            payment_changed = await self._run_staff_effects(
                uow, order, payment, effects, actor, cmd
            )
            order.status = to
            order.updated_at = self._clock()
            await orders.add_history(order.id, to, actor.id, note)
            to_address = await buyer_email(uow, order)
            self._queue_staff_mail(uow, order, to_address, action, note)
            if payment_changed:
                code_, payment_status = order.code, str(payment.status)
                uow.after_commit(lambda: self._deps.payments.notify(code_, payment_status, str(to)))
            detail = await self._admin_detail(uow, order, actor)
            await uow.commit()
        return detail

    async def _run_staff_effects(
        self,
        uow: UnitOfWork,
        order: Order,
        payment: Payment,
        effects: Sequence[SideEffect],
        actor: CurrentUser,
        cmd: TransitionCmd,
    ) -> bool:
        """The side effects of a STAFF/ADMIN row; answers whether the payment changed."""
        changed = False
        if SideEffect.SAVE_TRACKING_NO in effects and cmd.tracking_no:
            order.tracking_no = cmd.tracking_no
        give_back = {
            SideEffect.GIVE_BACK_STOCK: LedgerReason.ORDER_CANCELLED,
            SideEffect.GIVE_BACK_STOCK_RETURNED: LedgerReason.RETURNED,
        }
        for effect, reason in give_back.items():
            if effect in effects:
                lines = await OrderRepository(uow.session).items_of([order.id])
                items = [item for item, _, _ in lines]
                locked = await VariantRepository(uow.session).lock_many(
                    [item.variant_id for item in items]
                )
                drafts = self._stock.give_back(
                    [variant for variant, _ in locked],
                    items,
                    reason,
                    order_id=order.id,
                    actor_id=actor.id,
                )
                await uow.session.flush()
                await LedgerRepository(uow.session).add_all(drafts)
        if SideEffect.REFUND_REQUIRED_IF_PAID in effects and payment.status == PaymentStatus.PAID:
            await self._mark_refund_required(uow, payment)
            changed = True
        if (
            SideEffect.COD_PAID in effects
            and payment.method == PaymentMethod.COD
            and payment.status == PaymentStatus.UNPAID
        ):
            payment.status = PaymentStatus.PAID
            payment.paid_at = self._clock()
            await uow.session.flush()
            changed = True
        return changed

    def _queue_staff_mail(
        self, uow: UnitOfWork, order: Order, to: str, action: StaffAction, note: str | None
    ) -> None:
        link = self._link(order, None)
        if action is StaffAction.CANCEL:
            params: dict[str, Any] = {
                "name": order.receiver_name,
                "code": order.code,
                "link": link,
                "reason": note,
            }
            template = EmailTemplate.ORDER_CANCELLED
        else:
            params = {
                "name": order.receiver_name,
                "code": order.code,
                "link": link,
                "status_label": STATUS_LABELS[STAFF_TARGETS[action]],
                "tracking_no": order.tracking_no if action is StaffAction.SHIP else None,
                "note": None if action is StaffAction.CONFIRM else note,
            }
            template = EmailTemplate.ORDER_STATUS_CHANGED
        uow.after_commit(lambda: self._deps.emails.enqueue(template, to, params))

    async def _admin_summaries(
        self, uow: UnitOfWork, orders: Sequence[Order]
    ) -> list[AdminOrderSummary]:
        summaries = await self._summaries(uow, orders)
        ids = [order.id for order in orders]
        checked = await OrderRepository(uow.session).phone_checked(ids)
        emails = await UserRepository(uow.session).emails(
            [order.user_id for order in orders if order.user_id is not None]
        )
        return [
            AdminOrderSummary(
                **summary.model_dump(),
                receiver_name=order.receiver_name,
                receiver_phone=order.receiver_phone,
                email=order.guest_email or emails.get(order.user_id, ""),
                is_guest=order.user_id is None,
                phone_call_checked=order.id in checked,
            )
            for order, summary in zip(orders, summaries, strict=True)
        ]

    async def _admin_detail(
        self, uow: UnitOfWork, order: Order, actor: CurrentUser
    ) -> AdminOrderDetail:
        detail = await self._detail(uow, order)
        [summary] = await self._admin_summaries(uow, [order])
        payment = await PaymentRepository(uow.session).get_by_order(order.id)
        if payment is None:
            raise RuntimeError(f"order {order.code} has no payment row")
        history = await OrderRepository(uow.session).history_of(order.id)
        users = UserRepository(uow.session)
        actors = {
            user.id: user
            for user in await users.get_many(
                [row.actor_id for row in history if row.actor_id is not None]
            )
        }
        kind = ActorKind.ADMIN if actor.role is Role.ADMIN else ActorKind.STAFF
        status = OrderStatus(order.status)
        return AdminOrderDetail(
            **detail.model_dump(exclude={"payment", "history", "receiver_name", "receiver_phone"}),
            receiver_name=summary.receiver_name,
            receiver_phone=summary.receiver_phone,
            email=summary.email,
            is_guest=summary.is_guest,
            phone_call_checked=summary.phone_call_checked,
            payment=AdminPaymentOut(
                id=payment.id,
                method=payment.method,
                status=payment.status,
                amount=payment.amount,
                paid_at=payment.paid_at,
                gateway_ref=payment.gateway_ref,
                txn_id=payment.txn_id,
                refund_txn_ref=payment.refund_txn_ref,
                refunded_at=payment.refunded_at,
            ),
            history=[
                AdminHistoryOut(
                    status=row.status,
                    created_at=row.created_at,
                    note=row.note,
                    actor=None
                    if row.actor_id not in actors
                    else AdminActor(
                        id=actors[row.actor_id].id,
                        full_name=actors[row.actor_id].full_name,
                        role=actors[row.actor_id].role,
                    ),
                )
                for row in history
            ],
            actions=[
                action
                for action, target in STAFF_TARGETS.items()
                if self._machine.can(status, target, kind)
            ],
        )

    # ------------------------------------------------------------------ settings

    async def _strategy(self) -> DistanceTierStrategy:
        return DistanceTierStrategy(ShippingLimits.from_settings(await self._deps.settings.all()))

    async def _link_days(self) -> int:
        return int(await self._deps.settings.get("order.guest_link_days"))

    async def _order_email(self, uow: UnitOfWork, order: Order) -> str:
        return await buyer_email(uow, order)


def _scope(buyer: Buyer) -> str:
    """One key space per buyer (rule 5): another buyer's key is never served."""
    if buyer.user_id is not None:
        return f"orders:{buyer.user_id}"
    return f"orders:guest:{normalise_email(buyer.email or '')}"


def _lock_key(scope: str, idem_key: str) -> int:
    digest = hashlib.sha256(f"{scope}:{idem_key}".encode()).digest()
    return int.from_bytes(digest[:8], "big", signed=True)  # a bigint for pg_advisory_xact_lock


def _base_prices(rows) -> dict[UUID, int]:
    return {p.id: p.price for _, p in rows if purchasable(p)}


async def _ward(uow: UnitOfWork, code: str) -> tuple[Ward, str]:
    found = await AdminUnitRepository(uow.session).ward_with_names(code)
    if found is None:
        raise AppError(
            "INVALID_WARD", "No such ward", errors=[FieldError("ward_code", "no such ward")]
        )
    return found


def _shipping_out(quote: ShippingQuote) -> ShippingOut:
    return ShippingOut(fee=quote.fee, distance_km=quote.distance_km, free=quote.free)


def _line_review(review: Review | None) -> LineReview | None:
    if review is None:
        return None
    return LineReview(
        rating=review.rating,
        content=review.content,
        hidden=review.hidden,
        created_at=review.created_at,
    )


def _subtotal(items: Sequence[OrderItem]) -> int:
    return sum(item.unit_price * item.quantity for item in items)


def _placed(
    order: Order, items: Sequence[OrderItem], payment: PaymentStarted, token: str | None
) -> PlacedOrderOut:
    subtotal = _subtotal(items)
    return PlacedOrderOut(
        order=PlacedOrderInfo(
            id=order.id,
            code=order.code,
            status=order.status,
            subtotal=subtotal,
            shipping_fee=order.shipping_fee,
            total=subtotal + order.shipping_fee,
            created_at=order.created_at,
        ),
        payment=payment,
        order_token=token,
    )


def _check_input(
    action: StaffAction,
    cmd: TransitionCmd,
    order: Order,
    payment: Payment,
    effects: Sequence[SideEffect],
) -> str | None:
    """The input rules of B5 3-3 (plan C7 D3: the tracking number is optional); answers the
    history note of the transition."""
    if action in (StaffAction.CANCEL, StaffAction.DELIVERY_FAILED):
        if not cmd.reason:
            raise AppError("VALIDATION_ERROR", errors=[FieldError("reason", "needed")])
        return cmd.reason
    if action is StaffAction.CONFIRM and SideEffect.REQUIRE_PHONE_CHECK in effects:
        guest_cod = order.user_id is None and payment.method == PaymentMethod.COD
        if guest_cod and not cmd.phone_call_checked:  # BR13
            raise AppError("PHONE_CHECK_REQUIRED", "Call the guest before confirming a COD order")
        return NOTE_PHONE_CHECKED if cmd.phone_call_checked else None
    return None
