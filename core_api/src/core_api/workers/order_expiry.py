"""OrderExpiryJob (B6 3-5; UC29): every minute, settle the VietQR orders past their payment
deadline through `OrderService.expire_unpaid`."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, datetime

from core_api.services.orders import OrderService

logger = logging.getLogger(__name__)


class OrderExpiryJob:
    def __init__(
        self, orders: OrderService, clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    ) -> None:
        self._orders = orders
        self._clock = clock

    async def run(self) -> None:
        if handled := await self._orders.expire_unpaid(self._clock()):
            logger.info("Order expiry: %d unpaid VietQR orders settled", handled)
