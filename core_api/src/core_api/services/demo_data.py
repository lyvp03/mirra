"""DemoDataService: delivered orders and reviews for the published products, so a fresh shop shows
ratings and units sold (ADR 0038). Only for development and the thesis demo: `workers seed-demo`.

Everything is made of real rows: invited customers (they cannot sign in), delivered orders with one
line each, a paid COD payment, and a review on about half of the lines. Orders carry codes that
start with `88`, which the real generator (`yymmdd` + 4 digits) never produces, so a later run
finds them and adds only what is missing.

The dashboard needs recent days and orders still on their way (ADR 0052), so every run also fills
the time from the newest demo order until now, in every status staff work with, and delivers the
demo orders that an earlier run left open. An open order takes its stock with a ledger row, as a
real one does: cancelling or returning it on the order screen gives the same units back.
"""

from __future__ import annotations

import logging
import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from core_api.core.uow import UnitOfWork
from core_api.domain.catalog import ProductStatus
from core_api.domain.inventory import StockPolicy
from core_api.domain.orders import VIETNAM, OrderStatus, PaymentMethod, PaymentStatus
from core_api.models.admin_units import Ward
from core_api.models.catalog import Product, ProductVariant
from core_api.models.identity import User
from core_api.models.orders import Order, OrderItem, OrderStatusHistory, Payment
from core_api.models.reviews import Review
from core_api.repositories.catalog import VariantRepository
from core_api.repositories.orders import LedgerRepository

logger = logging.getLogger(__name__)

DEMO_PREFIX = "88"
DEMO_DOMAIN = "demo.mirra.example"
RNG_SEED = 20261219

CUSTOMERS = (
    "Nguyễn Thị Lan Anh",
    "Trần Minh Châu",
    "Lê Hoàng Yến",
    "Phạm Ngọc Hà",
    "Vũ Thu Trang",
    "Đặng Khánh Linh",
    "Bùi Phương Thảo",
    "Hoàng Mai Chi",
    "Ngô Bảo Ngọc",
    "Đỗ Thùy Dương",
    "Dương Quỳnh Như",
    "Lý Tuệ Mẫn",
    "Phan Diễm My",
    "Võ Hồng Nhung",
    "Trương Gia Hân",
    "Huỳnh Kim Ngân",
    "Đinh Thanh Vân",
    "Mai Thảo Vy",
    "Tạ Hải Yến",
    "Lâm Bích Phượng",
    "Cao Minh Thư",
    "Tô Ngọc Diệp",
    "Hà Thu Hiền",
    "Lương Nhật Lệ",
)

# Reviews by stars; some lines are left without text, as real customers do.
TEXTS: dict[int, tuple[str, ...]] = {
    5: (
        "Mặc vừa vặn, vải đẹp hơn mình nghĩ. Sẽ ủng hộ shop tiếp.",
        "Form chuẩn, lên người rất tôn dáng. Giao hàng nhanh.",
        "Chất vải mềm, mát, màu ngoài đẹp y như hình. Rất hài lòng!",
        "Đường may gọn gàng, mặc đi làm hay đi chơi đều xinh.",
        "Đóng gói cẩn thận, shop tư vấn size đúng. Cho 5 sao.",
        "Mình cao 1m60, nặng 50kg mặc size S vừa đẹp.",
        "Xinh lắm luôn, bạn bè khen nhiều. Chắc chắn sẽ mua thêm màu khác.",
    ),
    4: (
        "Sản phẩm đẹp, đúng mô tả. Vải hơi mỏng một chút nhưng vẫn ổn.",
        "Form đẹp, giao hàng hơi chậm một ngày. Nhìn chung hài lòng.",
        "Màu thực tế đậm hơn hình một chút, còn lại đều tốt.",
        "Mặc thoải mái, đường may ổn. Trừ 1 sao vì có vài chỉ thừa.",
        "Vừa người, chất vải ổn trong tầm giá.",
    ),
    3: (
        "Tạm ổn, vải không dày như mình mong đợi.",
        "Form hơi rộng so với bảng size, bạn nào mặc ôm nên lấy nhỏ hơn.",
        "Màu đẹp nhưng chất vải bình thường.",
    ),
    2: (
        "Size hơi nhỏ so với bảng size, phải đổi lại.",
        "Vải nhăn nhiều, cần ủi kỹ trước khi mặc.",
    ),
    1: ("Không vừa với dáng của mình, hơi thất vọng.",),
}
STAR_WEIGHTS = {5: 64, 4: 36}  # only 4 and 5 stars: the owner wants no low ratings in the demo
STREETS = ("12 Nguyễn Trãi", "45 Lê Lợi", "8 Trần Phú", "103 Hai Bà Trưng", "27 Võ Thị Sáu")
SHIPPING_FEE = 30000

# --------------------------------------------------------------------------- the recent days

ORDERS_PER_PRODUCT_DAY = 0.17  # what the first batch comes to: 24 orders in 142 days
MIN_ORDERS_PER_DAY = 8
WEEKDAY = (0.9, 0.85, 0.95, 1.0, 1.15, 1.3, 1.25)  # Monday first: weekends sell more
OPENS, CLOSES = time(8), time(23)  # orders come in between these, Vietnam time
FRESH = timedelta(hours=1)  # a shop with a demo order this new has nothing to fill
SETTLE_AFTER = timedelta(days=4)  # an order still open by then has been delivered
KEEP_IN_STOCK = 5  # open orders never bring a variant near the low-stock threshold
VIETQR_SHARE = 0.3

_S = OrderStatus
OPEN = (_S.AWAITING_CONFIRMATION, _S.CONFIRMED, _S.SHIPPING)
HOLDS_STOCK = frozenset({*OPEN, _S.DELIVERY_FAILED})
# How the orders of a day stand, by the days since; the last row is every older day.
STATUS_BY_AGE: tuple[dict[OrderStatus, int], ...] = (
    {
        _S.AWAITING_CONFIRMATION: 45,
        _S.CONFIRMED: 25,
        _S.SHIPPING: 18,
        _S.DELIVERED: 8,
        _S.CANCELLED: 4,
    },
    {
        _S.AWAITING_CONFIRMATION: 10,
        _S.CONFIRMED: 22,
        _S.SHIPPING: 40,
        _S.DELIVERED: 23,
        _S.CANCELLED: 5,
    },
    {_S.CONFIRMED: 5, _S.SHIPPING: 35, _S.DELIVERED: 50, _S.DELIVERY_FAILED: 5, _S.CANCELLED: 5},
    {_S.SHIPPING: 15, _S.DELIVERED: 74, _S.DELIVERY_FAILED: 5, _S.CANCELLED: 6},
    {_S.DELIVERED: 91, _S.CANCELLED: 6, _S.RETURNED: 3},
)
# The statuses an order went through, for its timeline (B6 3-3-1).
_ROAD = (_S.AWAITING_CONFIRMATION, _S.CONFIRMED, _S.SHIPPING)
STEPS: dict[OrderStatus, tuple[OrderStatus, ...]] = {
    _S.AWAITING_CONFIRMATION: _ROAD[:1],
    _S.CONFIRMED: _ROAD[:2],
    _S.SHIPPING: _ROAD,
    _S.DELIVERED: (*_ROAD, _S.DELIVERED),
    _S.DELIVERY_FAILED: (*_ROAD, _S.DELIVERY_FAILED),
    _S.RETURNED: (*_ROAD, _S.DELIVERY_FAILED, _S.RETURNED),
    _S.CANCELLED: (_S.AWAITING_CONFIRMATION, _S.CANCELLED),
}
REASONS: dict[OrderStatus, tuple[str, ...]] = {
    _S.CANCELLED: ("Khách đổi ý", "Khách muốn đổi size", "Khách đặt nhầm màu"),
    _S.DELIVERY_FAILED: ("Không liên lạc được khách", "Khách hẹn giao lại ngày khác"),
}


@dataclass
class DemoReport:
    customers: int = 0
    orders: int = 0
    reviews: int = 0
    settled: int = 0  # open orders of an earlier run, delivered by this one


@dataclass(frozen=True)
class Sellable:
    """A variant on sale, read once."""

    variant_id: UUID
    product_name: str
    color: str
    size: str
    price: int
    stock: int


@dataclass(frozen=True)
class DemoLine:  # a `StockLine`
    variant_id: UUID
    quantity: int


class DemoShelf:
    """What the recent orders are made of: some products sell better than others, the same ones
    on every run, and orders that hold stock only take what the variant can spare."""

    def __init__(self, rng: random.Random, products: list[list[Sellable]]) -> None:
        self._rng = rng
        self._products = products
        taste = random.Random(RNG_SEED)
        self._weights = [taste.paretovariate(1.6) for _ in products]
        self._left = {v.variant_id: v.stock for variants in products for v in variants}

    def pick(self, status: OrderStatus, quantity: int) -> tuple[OrderStatus, Sellable]:
        """The variant of an order with this status; the order is cancelled instead when it
        needs stock and no variant has enough."""
        line = self._rng.choice(self._rng.choices(self._products, self._weights)[0])
        if status not in HOLDS_STOCK:
            return status, line
        needed = quantity + KEEP_IN_STOCK
        if self._left[line.variant_id] < needed:
            enough = [v for vs in self._products for v in vs if self._left[v.variant_id] >= needed]
            if not enough:
                return OrderStatus.CANCELLED, line
            line = self._rng.choice(enough)
        self._left[line.variant_id] -= quantity
        return status, line


def orders_between(
    rng: random.Random, after: datetime, now: datetime, products: int
) -> list[datetime]:
    """When the demo orders after `after` were placed, oldest first: every Vietnam day by its
    weekday, a day covered in part by that part, and always one a few minutes ago. Empty when
    `after` is less than an hour ago, so a second run adds nothing."""
    if now - after < FRESH:
        return []
    placed: list[datetime] = []
    day: date = after.astimezone(VIETNAM).date()
    last_day = now.astimezone(VIETNAM).date()
    usual = max(MIN_ORDERS_PER_DAY, products * ORDERS_PER_PRODUCT_DAY)
    while day <= last_day:
        opens = datetime.combine(day, OPENS, VIETNAM)
        closes = datetime.combine(day, CLOSES, VIETNAM)
        start, end = max(opens, after), min(closes, now)
        if start < end:
            covered = (end - start) / (closes - opens)
            count = round(usual * WEEKDAY[day.weekday()] * rng.uniform(0.8, 1.2) * covered)
            placed.extend(start + (end - start) * rng.random() for _ in range(count))
        day += timedelta(days=1)
    placed.append(now - timedelta(minutes=5))
    return sorted(placed)


def status_of(rng: random.Random, placed: datetime, now: datetime) -> OrderStatus:
    """How far an order placed then has come by now."""
    age = (now.astimezone(VIETNAM).date() - placed.astimezone(VIETNAM).date()).days
    weights = STATUS_BY_AGE[min(age, len(STATUS_BY_AGE) - 1)]
    if now - placed < timedelta(hours=2):
        return OrderStatus.AWAITING_CONFIRMATION
    return rng.choices(list(weights), list(weights.values()))[0]


def step_times(placed: datetime, now: datetime, steps: int) -> list[datetime]:
    """When each status was reached: a day apart, closer together when there was less time."""
    if steps == 1:
        return [placed]
    gap = min(timedelta(days=1), (now - placed) * 0.9 / (steps - 1))
    return [placed + gap * n for n in range(steps)]


class DemoDataService:
    def __init__(
        self, uow_factory: Callable[[], UnitOfWork], clock: Callable[[], datetime]
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    async def seed(self) -> DemoReport:
        report = DemoReport()
        now = self._clock()
        async with self._uow_factory() as uow:
            session = uow.session
            ward = await session.scalar(select(Ward.code).order_by(Ward.code).limit(1))
            if ward is None:
                raise RuntimeError("Load the provinces and wards first (workers seed)")
            by_product = await self._on_sale(session)
            if not by_product:
                raise RuntimeError("No published product to sell: run `workers seed` first")
            newest = await self._newest(session)
            if newest is None:
                await self._first_batch(session, by_product, ward, now, report)
                newest = await self._newest(session)
                if newest is None:
                    raise RuntimeError("the first batch of demo orders was not written")
            else:
                report.settled = await self._settle(session, now)
            await self._recent_days(uow, by_product, ward, newest, now, report)
            await uow.commit()
        logger.info("Demo data %s", report)
        return report

    @staticmethod
    async def _on_sale(session: AsyncSession) -> dict[UUID, list[Sellable]]:
        rows = await session.execute(
            select(ProductVariant, Product.price, Product.name)
            .join(Product, Product.id == ProductVariant.product_id)
            .where(Product.status == ProductStatus.PUBLISHED.value, Product.price.is_not(None))
            .order_by(ProductVariant.product_id, ProductVariant.color, ProductVariant.size)
        )
        by_product: dict[UUID, list[Sellable]] = {}
        for v, price, name in rows:
            by_product.setdefault(v.product_id, []).append(
                Sellable(v.id, name, v.color, v.size, int(price), v.stock)
            )
        return by_product

    @staticmethod
    async def _newest(session: AsyncSession) -> tuple[datetime, int] | None:
        """When the newest demo order was placed, and the highest number used in their codes."""
        placed, code = (
            await session.execute(
                select(func.max(Order.created_at), func.max(Order.code)).where(
                    Order.code.like(f"{DEMO_PREFIX}%")
                )
            )
        ).one()
        return None if placed is None else (placed, int(code[len(DEMO_PREFIX) :]))

    @staticmethod
    async def _first_batch(
        session: AsyncSession,
        by_product: dict[UUID, list[Sellable]],
        ward: str,
        now: datetime,
        report: DemoReport,
    ) -> None:
        """Delivered orders of the last five months up to a week ago (ADR 0038)."""
        rng = random.Random(RNG_SEED)
        customers = [
            User(
                email=f"customer{number:02d}@{DEMO_DOMAIN}",
                full_name=name,
                role="CUSTOMER",
                status="INVITED",  # no password: nobody signs in as them
                email_verified_at=now,
            )
            for number, name in enumerate(CUSTOMERS, start=1)
        ]
        session.add_all(customers)
        await session.flush()
        report.customers = len(customers)

        counter = 0
        for lines in by_product.values():
            for _ in range(rng.randint(6, 42)):
                counter += 1
                line = rng.choice(lines)
                quantity = rng.choice((1, 1, 1, 2, 2, 3))
                customer = rng.choice(customers)
                placed = now - timedelta(days=rng.randint(8, 150), hours=rng.randint(0, 23))
                order = Order(
                    created_at=placed,
                    updated_at=placed + timedelta(days=4),
                    code=f"{DEMO_PREFIX}{counter:08d}",
                    user_id=customer.id,
                    receiver_name=customer.full_name,
                    receiver_phone="0900000000",
                    ward_code=ward,
                    street=rng.choice(STREETS),
                    shipping_fee=SHIPPING_FEE,
                    status="DELIVERED",
                )
                session.add(order)
                await session.flush()
                session.add_all(
                    [
                        OrderItem(
                            order_id=order.id,
                            variant_id=line.variant_id,
                            product_name=line.product_name,
                            color=line.color,
                            size=line.size,
                            unit_price=line.price,
                            quantity=quantity,
                        ),
                        Payment(
                            order_id=order.id,
                            method="COD",
                            status="PAID",
                            amount=line.price * quantity + order.shipping_fee,
                            paid_at=placed + timedelta(days=4),
                        ),
                        OrderStatusHistory(
                            order_id=order.id,
                            created_at=placed + timedelta(days=4),
                            status="DELIVERED",
                            note="Demo data",
                        ),
                    ]
                )
                report.orders += 1
                if rng.random() < 0.55:
                    stars = rng.choices(list(STAR_WEIGHTS), list(STAR_WEIGHTS.values()))[0]
                    text = rng.choice(TEXTS[stars]) if rng.random() < 0.8 else None
                    session.add(
                        Review(
                            order_id=order.id,
                            variant_id=line.variant_id,
                            rating=stars,
                            content=text,
                            created_at=min(placed + timedelta(days=rng.randint(5, 14)), now),
                        )
                    )
                    report.reviews += 1

    @staticmethod
    async def _settle(session: AsyncSession, now: datetime) -> int:
        """Delivers the demo orders left open for `SETTLE_AFTER` or longer. Their stock was taken
        when they were placed; one that staff moved on by hand is no longer open."""
        rows = await session.execute(
            select(Order, Payment)
            .join(Payment, Payment.order_id == Order.id)
            .where(
                Order.code.like(f"{DEMO_PREFIX}%"),
                Order.status.in_([status.value for status in OPEN]),
                Order.created_at < now - SETTLE_AFTER,
            )
            .with_for_update()
        )
        settled = 0
        for order, payment in rows.all():
            left = STEPS[OrderStatus.DELIVERED]
            left = left[left.index(OrderStatus(order.status)) + 1 :]
            since = max(order.updated_at, order.created_at)
            times = step_times(since, now, len(left) + 1)[1:]
            for status, at in zip(left, times, strict=True):
                session.add(OrderStatusHistory(order_id=order.id, created_at=at, status=status))
            order.status = OrderStatus.DELIVERED.value
            order.tracking_no = order.tracking_no or f"MR{order.code}"
            order.updated_at = times[-1]
            if payment.status == PaymentStatus.UNPAID:
                payment.status, payment.paid_at = PaymentStatus.PAID.value, times[-1]
            settled += 1
        await session.flush()
        return settled

    @staticmethod
    async def _recent_days(
        uow: UnitOfWork,
        by_product: dict[UUID, list[Sellable]],
        ward: str,
        newest: tuple[datetime, int],
        now: datetime,
        report: DemoReport,
    ) -> None:
        """The orders from the newest demo order until now, each as far along as its age says."""
        session = uow.session
        after, counter = newest
        rng = random.Random(f"{RNG_SEED}:{counter}")
        customers = list(
            await session.scalars(
                select(User).where(User.email.like(f"%@{DEMO_DOMAIN}")).order_by(User.email)
            )
        )
        shelf = DemoShelf(rng, list(by_product.values()))
        held: list[tuple[UUID, DemoLine]] = []

        for placed in orders_between(rng, after, now, len(by_product)):
            quantity = rng.choice((1, 1, 1, 1, 2, 2))
            status, line = shelf.pick(status_of(rng, placed, now), quantity)
            counter += 1
            customer = rng.choice(customers)
            steps = STEPS[status]
            times = step_times(placed, now, len(steps))
            order = Order(
                created_at=placed,
                updated_at=times[-1],
                code=f"{DEMO_PREFIX}{counter:08d}",
                user_id=customer.id,
                receiver_name=customer.full_name,
                receiver_phone="0900000000",
                ward_code=ward,
                street=rng.choice(STREETS),
                shipping_fee=SHIPPING_FEE,
                status=status.value,
            )
            if OrderStatus.SHIPPING in steps:
                order.tracking_no = f"MR{order.code}"
            session.add(order)
            await session.flush()
            session.add(
                OrderItem(
                    order_id=order.id,
                    variant_id=line.variant_id,
                    product_name=line.product_name,
                    color=line.color,
                    size=line.size,
                    unit_price=line.price,
                    quantity=quantity,
                )
            )
            session.add(_payment(rng, order, line.price * quantity + SHIPPING_FEE, times, now))
            for step, at in zip(steps, times, strict=True):
                note = rng.choice(REASONS[step]) if step in REASONS else None
                session.add(
                    OrderStatusHistory(order_id=order.id, created_at=at, status=step, note=note)
                )
            if status in HOLDS_STOCK:
                held.append((order.id, DemoLine(line.variant_id, quantity)))
            report.orders += 1
            if status is OrderStatus.DELIVERED and rng.random() < 0.4:
                session.add(_review(rng, order, line.variant_id, times[-1], now))
                report.reviews += 1
        await session.flush()

        if held:
            locked = await VariantRepository(session).lock_many(
                list({line.variant_id for _, line in held})
            )
            variants = [variant for variant, _ in locked]
            stock = StockPolicy()
            for order_id, line in held:
                drafts = stock.take(variants, [line], order_id=order_id)
                await LedgerRepository(session).add_all(drafts)


def _payment(
    rng: random.Random, order: Order, amount: int, times: list[datetime], now: datetime
) -> Payment:
    """VietQR is paid when placed, COD on delivery. A paid order that did not go through waits
    for its refund (UC23.2) for four days, then has it."""
    payment = Payment(
        order_id=order.id,
        method=PaymentMethod.COD.value,
        status=PaymentStatus.UNPAID.value,
        amount=amount,
    )
    over = order.status in (OrderStatus.CANCELLED, OrderStatus.RETURNED)
    if rng.random() < VIETQR_SHARE:
        payment.method = PaymentMethod.VIETQR.value
        payment.status, payment.paid_at = PaymentStatus.PAID.value, times[0]
        if over and now - times[-1] < SETTLE_AFTER:
            payment.status = PaymentStatus.REFUND_REQUIRED.value
        elif over:
            payment.status = PaymentStatus.REFUNDED.value
            payment.refund_txn_ref = f"DEMO{order.code}"
            payment.refunded_at = times[-1] + timedelta(days=1)
    elif order.status == OrderStatus.DELIVERED:
        payment.status, payment.paid_at = PaymentStatus.PAID.value, times[-1]
    return payment


def _review(
    rng: random.Random, order: Order, variant_id: UUID, delivered: datetime, now: datetime
) -> Review:
    stars = rng.choices(list(STAR_WEIGHTS), list(STAR_WEIGHTS.values()))[0]
    return Review(
        order_id=order.id,
        variant_id=variant_id,
        rating=stars,
        content=rng.choice(TEXTS[stars]) if rng.random() < 0.8 else None,
        created_at=delivered + (now - delivered) * rng.random(),
    )
