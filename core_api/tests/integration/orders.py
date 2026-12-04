"""The checkout and order routes as a buyer uses them, shared by the C5 tests (plan C5 section 2).

The small catalog of the cart tests plus two wards: NEAR sits on the warehouse (0 km, first tier),
FAR one degree north (about 144.6 km, third tier)."""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator, Sequence

import pytest
from sqlalchemy import text
from tests.integration.accounts import Shop
from tests.integration.test_cart_api import empty_catalog
from tests.integration.test_catalog_api import shop_catalog
from tests.integration.test_seed import Announcements, MemoryStorage

from core_api.adapters.email import TemplateRenderer
from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.accounts import EmailTemplate
from core_api.domain.seed import seed_id
from core_api.services.seed import SeedService

API = "/api/v1"
QUOTE = f"{API}/checkout/quote"
ORDERS = f"{API}/orders"

KEM_M = seed_id("variant", "lily-top-0")  # stock 0
KEM_S = seed_id("variant", "lily-top-1")  # stock 5, 300,000 on sale (list 400,000), 180 g
DEN_S = seed_id("variant", "lily-top-2")  # stock 2
PANTS = seed_id("variant", "mia-pants-0")  # stock 0
BAG = seed_id("variant", "nora-bag-0")  # stock 10, 500,000
SECRET = seed_id("variant", "secret-top-0")  # hidden product
UNKNOWN = uuid.UUID(int=7)

NEAR, FAR = "99001", "99002"
GUEST = "guest@example.com"
ADDRESS = {
    "receiver_name": "Nguyễn An",
    "receiver_phone": "0912345678",
    "ward_code": NEAR,
    "street": "12 ngõ 5 Giải Phóng",
}

Lines = Sequence[tuple[uuid.UUID, int]]


def lines_json(lines: Lines) -> list[dict]:
    return [{"variant_id": str(v), "quantity": q} for v, q in lines]


class Checkout:
    def __init__(self, shop: Shop, headers: dict[str, str]) -> None:
        self.shop, self.client, self.headers = shop, shop.client, headers  # a signed-in customer

    async def quote(self, lines: Lines, ward: str | None = NEAR, headers=None):
        body = {"lines": lines_json(lines)}
        if ward is not None:
            body["ward_code"] = ward
        return await self.client.post(QUOTE, json=body, headers=headers or {})

    async def total(self, lines: Lines, ward: str = NEAR) -> int:
        response = await self.quote(lines, ward)
        assert response.status_code == 200, response.text
        return response.json()["total"]

    async def place(
        self,
        lines: Lines,
        *,
        total: int | None = None,
        key: str | None = "new",
        email: str | None = GUEST,
        headers: dict[str, str] | None = None,
        ward: str = NEAR,
        method: str = "COD",
        **changes,
    ):
        """A guest order unless `headers` sign a customer in. `key="new"` mints a key."""
        raw_lines = changes.pop("raw_lines", None)  # the request lines as sent, unchecked
        body = {
            "lines": lines_json(lines) if raw_lines is None else raw_lines,
            "address": {**ADDRESS, "ward_code": ward},
            "payment_method": method,
            "expected_total": total if total is not None else await self.total(lines, ward),
        } | changes
        if email is not None:
            body["guest_email"] = email
        sent = dict(headers or {})
        if key is not None:
            sent["Idempotency-Key"] = str(uuid.uuid4()) if key == "new" else key
        return await self.client.post(ORDERS, json=body, headers=sent)

    async def placed(self, lines: Lines, **options) -> dict:
        response = await self.place(lines, **options)
        assert response.status_code == 201, response.text
        return response.json()

    async def order(
        self, code: str, headers: dict[str, str] | None = None, token: str | None = None
    ):
        sent = dict(headers or {})
        if token is not None:
            sent["X-Order-Token"] = token
        return await self.client.get(f"{ORDERS}/{code}", headers=sent)

    async def cancel(self, code: str, reason="Đổi ý", headers=None, token: str | None = None):
        sent = dict(headers or {})
        if token is not None:
            sent["X-Order-Token"] = token
        return await self.client.post(
            f"{ORDERS}/{code}/cancel", json={"reason": reason}, headers=sent
        )

    async def tracking_link(self, code: str, email: str):
        return await self.client.post(f"{ORDERS}/{code}/tracking-link", json={"email": email})

    async def stock(self, variant: uuid.UUID) -> int:
        [(stock,)] = await self.shop.sql(
            "SELECT stock FROM core.product_variants WHERE id = :id", id=variant
        )
        return stock

    async def ledger(self, variant: uuid.UUID) -> list[tuple]:
        """Ordered by reason, then delta: the database clock can step (Docker Desktop re-syncs
        it), so `created_at` is no order to assert on."""
        return await self.shop.sql(
            "SELECT delta, reason, order_id, actor_id FROM core.inventory_ledger "
            "WHERE variant_id = :id ORDER BY reason, delta",
            id=variant,
        )

    # ------------------------------------------------------------------ payments (C6)

    @property
    def fake(self):
        """The FakePaymentGateway of the app."""
        return self.shop.app.state.payment_service.gateway

    async def payment(self, code: str, headers: dict[str, str] | None = None, token=None):
        sent = dict(headers or {})
        if token is not None:
            sent["X-Order-Token"] = token
        return await self.client.get(f"{ORDERS}/{code}/payment", headers=sent)

    async def webhook(self, body: bytes):
        return await self.client.post(
            f"{API}/payments/payos/webhook",
            content=body,
            headers={"Content-Type": "application/json"},
        )

    async def pay(self, code: str, amount: int | None = None, reference: str | None = None):
        """The buyer's transfer as the fake payOS sees it, then its webhook through the API."""
        if amount is None:
            amount = (await self.payment_row(code))[4]
        return await self.webhook(await self.fake.pay(int(code), amount, reference))

    async def expire(self, now) -> int:
        return await self.shop.app.state.order_service.expire_unpaid(now)

    async def payment_row(self, code: str) -> tuple:
        """(status, txn_id, paid_at, gateway_ref, amount, method) of the order's payment."""
        [row] = await self.shop.sql(
            "SELECT p.status, p.txn_id, p.paid_at, p.gateway_ref, p.amount, p.method "
            "FROM core.payments p JOIN core.orders o ON o.id = p.order_id WHERE o.code = :code",
            code=code,
        )
        return row

    async def history(self, code: str) -> list[tuple]:
        """(status, note) rows of the order, oldest first."""
        return await self.shop.sql(
            "SELECT h.status, h.note FROM core.order_status_history h "
            "JOIN core.orders o ON o.id = h.order_id WHERE o.code = :code "
            "ORDER BY h.created_at, h.id",
            code=code,
        )

    async def status(self, code: str) -> str:
        return (await self.row(code))[3]

    async def row(self, code: str) -> tuple:
        [row] = await self.shop.sql(
            "SELECT user_id, guest_email, guest_token_hash, status FROM core.orders "
            "WHERE code = :code",
            code=code,
        )
        return row

    async def mails(self, template: str | None = None) -> list[dict]:
        """The order mails queued (the registration mail is left out), or one template's. Every
        mail is rendered here with the parameters it was queued with: a template variable the
        service forgot to pass fails the test instead of the worker (found by a click test)."""
        mails = await self.shop.mails()
        renderer = TemplateRenderer()
        for mail in mails:
            renderer.render(EmailTemplate(mail["template"]), mail["params"])
        if template is None:
            return [m for m in mails if m["template"].startswith("ORDER_")]
        return [m for m in mails if m["template"] == template]

    async def other_customer(self, email: str = "mai@example.com") -> dict[str, str]:
        await self.shop.register(email=email)
        headers, _ = await self.shop.session(email)
        return headers

    async def admin(self) -> dict[str, str]:
        await self.shop.register(email="admin@example.com")
        await self.shop.sql(
            "UPDATE core.users SET role = 'ADMIN' WHERE email = 'admin@example.com'"
        )
        headers, _ = await self.shop.session("admin@example.com")
        return headers

    # ------------------------------------------------------------------ staff (C7)

    async def act(self, order_id: str, action: str, headers: dict[str, str], body=None):
        return await self.client.post(
            f"{API}/admin/orders/{order_id}/{action}", headers=headers, json=body
        )

    async def admin_order(self, order_id: str, headers: dict[str, str]):
        return await self.client.get(f"{API}/admin/orders/{order_id}", headers=headers)

    async def admin_orders(self, headers: dict[str, str], **params):
        return await self.client.get(f"{API}/admin/orders", headers=headers, params=params)

    async def set_status(self, code: str, status: str) -> None:
        """Puts an order into a status directly (a test's starting point, not a transition)."""
        await self.shop.sql(
            "UPDATE core.orders SET status = :status WHERE code = :code", status=status, code=code
        )

    async def events(self, stream: str = "mirra:events:catalog") -> list[dict]:
        entries = await self.shop.redis.xrange(stream)
        return [{"type": fields["type"], **json.loads(fields["data"])} for _, fields in entries]

    async def staff(self) -> dict[str, str]:
        await self.shop.register(email="staff@example.com")
        await self.shop.sql(
            "UPDATE core.users SET role = 'STAFF' WHERE email = 'staff@example.com'"
        )
        headers, _ = await self.shop.session("staff@example.com")
        return headers


WARDS = (
    "INSERT INTO core.provinces (code, name) VALUES ('99', 'Thành phố Thử')",
    "INSERT INTO core.wards (code, province_code, name, lat, lng) VALUES "
    f"('{NEAR}', '99', 'Phường Gần', 20.975, 105.864), "
    f"('{FAR}', '99', 'Phường Xa', 21.975, 105.864)",
)


async def empty_wards(sessionmaker) -> None:
    async with sessionmaker() as session:
        await session.execute(text("TRUNCATE core.orders, core.inventory_ledger CASCADE"))
        await session.execute(text("TRUNCATE core.provinces CASCADE"))
        await session.commit()


@pytest.fixture
async def checkout(shop: Shop) -> AsyncIterator[Checkout]:
    await empty_wards(shop.sessionmaker)
    await empty_catalog(shop.sessionmaker)
    seeder = SeedService(
        lambda: SqlAlchemyUnitOfWork(shop.sessionmaker), MemoryStorage(), Announcements()
    )
    await seeder.seed(shop_catalog())
    await shop.sql("UPDATE core.products SET status = 'HIDDEN' WHERE slug = 'secret-top'")
    await shop.sql("UPDATE core.promotions SET starts_at = now() - interval '1 day'")
    for statement in WARDS:
        await shop.sql(statement)
    for pattern in ("core:idem:*", "core:payment:link:*", "core:fakepayos:*"):
        async for key in shop.redis.scan_iter(pattern):
            await shop.redis.delete(key)  # order codes repeat when the sequence is recreated
    await shop.register()
    headers, _ = await shop.session()
    yield Checkout(shop, headers)
    await empty_wards(shop.sessionmaker)
    await empty_catalog(shop.sessionmaker)
