"""SystemTransitions: the SYSTEM rows of B6 3-3-1, run the same way by the payOS webhook, the
reconciliation and the expiry job (plan C6 section 1).

The stock effects run before the status changes, so a late payment whose stock is gone leaves the
order untouched (`InsufficientStock` propagates; the caller refunds). `MARK_PAID` and
`NOTIFY_PAYMENT` are the payment's own business and stay with `PaymentService`.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime

from core_api.core.uow import UnitOfWork
from core_api.domain.inventory import LedgerReason, StockPolicy
from core_api.domain.orders import ActorKind, OrderStateMachine, OrderStatus, SideEffect
from core_api.domain.payments import NOTE_LATE_PAYMENT
from core_api.models.orders import Order
from core_api.repositories.catalog import VariantRepository
from core_api.repositories.orders import LedgerRepository, OrderRepository


class SystemTransitions:
    def __init__(self, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._clock = clock
        self._machine = OrderStateMachine()
        self._stock = StockPolicy()

    async def transition(
        self, uow: UnitOfWork, order: Order, to: OrderStatus, note: str | None
    ) -> list[SideEffect]:
        """Moves a locked order as SYSTEM: stock given back or taken again with its ledger rows,
        the status, the history row (actor null). `InvalidTransition` for a pair not in the
        table; `InsufficientStock` when the order cannot be reopened."""
        effects = self._machine.transition(OrderStatus(order.status), to, ActorKind.SYSTEM)
        orders = OrderRepository(uow.session)
        items = [item for item, _, _ in await orders.items_of([order.id])]
        if SideEffect.GIVE_BACK_STOCK in effects or SideEffect.RETAKE_STOCK_OR_REFUND in effects:
            locked = await VariantRepository(uow.session).lock_many([i.variant_id for i in items])
            variants = [variant for variant, _ in locked]
            if SideEffect.GIVE_BACK_STOCK in effects:
                drafts = self._stock.give_back(
                    variants, items, LedgerReason.ORDER_CANCELLED, order_id=order.id
                )
            else:  # all or nothing: a short line raises before anything changes
                drafts = [
                    replace(draft, note=NOTE_LATE_PAYMENT)
                    for draft in self._stock.take(variants, items, order_id=order.id)
                ]
            await uow.session.flush()
            await LedgerRepository(uow.session).add_all(drafts)
        order.status = to
        order.updated_at = self._clock()
        await orders.add_history(order.id, to, None, note)
        return effects
