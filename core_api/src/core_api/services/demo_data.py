"""DemoDataService: delivered orders and reviews for the published products, so a fresh shop shows
ratings and units sold (ADR 0038). Only for development and the thesis demo: `workers seed-demo`.

Everything is made of real rows: invited customers (they cannot sign in), delivered orders with one
line each, a paid COD payment, and a review on about half of the lines. Orders carry codes that
start with `88`, which the real generator (`yymmdd` + 4 digits) never produces, so a second run
finds them and adds nothing.
"""

from __future__ import annotations

import logging
import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from core_api.core.uow import UnitOfWork
from core_api.domain.catalog import ProductStatus
from core_api.models.admin_units import Ward
from core_api.models.catalog import Product, ProductVariant
from core_api.models.identity import User
from core_api.models.orders import Order, OrderItem, OrderStatusHistory, Payment
from core_api.models.reviews import Review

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


@dataclass
class DemoReport:
    customers: int = 0
    orders: int = 0
    reviews: int = 0


class DemoDataService:
    def __init__(
        self, uow_factory: Callable[[], UnitOfWork], clock: Callable[[], datetime]
    ) -> None:
        self._uow_factory = uow_factory
        self._clock = clock

    async def seed(self) -> DemoReport:
        report = DemoReport()
        rng = random.Random(RNG_SEED)
        now = self._clock()
        async with self._uow_factory() as uow:
            session = uow.session
            done = await session.scalar(
                select(Order.id).where(Order.code.like(f"{DEMO_PREFIX}%")).limit(1)
            )
            if done is not None:
                logger.info("Demo orders are already there; nothing added")
                return report
            ward = await session.scalar(select(Ward.code).order_by(Ward.code).limit(1))
            if ward is None:
                raise RuntimeError("Load the provinces and wards first (workers seed)")
            variants = await session.execute(
                select(ProductVariant, Product.price, Product.name)
                .join(Product, Product.id == ProductVariant.product_id)
                .where(Product.status == ProductStatus.PUBLISHED.value, Product.price.is_not(None))
                .order_by(ProductVariant.product_id, ProductVariant.color, ProductVariant.size)
            )
            by_product: dict[UUID, list[tuple[ProductVariant, int]]] = {}
            names: dict[UUID, str] = {}
            for variant, price, name in variants:
                by_product.setdefault(variant.product_id, []).append((variant, int(price)))
                names[variant.product_id] = name
            if not by_product:
                raise RuntimeError("No published product to sell: run `workers seed` first")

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
            for product_id, lines in by_product.items():
                for _ in range(rng.randint(6, 42)):
                    counter += 1
                    variant, price = rng.choice(lines)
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
                        shipping_fee=30000,
                        status="DELIVERED",
                    )
                    session.add(order)
                    await session.flush()
                    session.add_all(
                        [
                            OrderItem(
                                order_id=order.id,
                                variant_id=variant.id,
                                product_name=names[product_id],
                                color=variant.color,
                                size=variant.size,
                                unit_price=price,
                                quantity=quantity,
                            ),
                            Payment(
                                order_id=order.id,
                                method="COD",
                                status="PAID",
                                amount=price * quantity + order.shipping_fee,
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
                                variant_id=variant.id,
                                rating=stars,
                                content=text,
                                created_at=min(placed + timedelta(days=rng.randint(5, 14)), now),
                            )
                        )
                        report.reviews += 1
            await uow.commit()
        logger.info("Demo data added %s", report)
        return report
