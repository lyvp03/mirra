"""The product, photo and price routes as Staff and Admin use them, shared by the C8 tests (plan C8
section 8). On the small shop of the checkout tests: lily-top (TOP, Kem and Đen, 400,000 on sale
at 300,000), mia-pants (BOTTOM), nora-bag (ACCESSORY), secret-top (hidden).

The services are rebuilt with a recording publisher, so events are checked as sent, and with
photos kept in memory unless a test brings the real store (PRD-05)."""

from __future__ import annotations

import io
import uuid
from collections.abc import AsyncIterator

import pytest
from PIL import Image
from sqlalchemy import text
from tests.integration.orders import Checkout
from tests.integration.test_seed import MemoryStorage

from core_api.composition import create_catalog_services
from core_api.core.jobs import EventPublisher
from core_api.core.storage import ObjectStorage
from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.catalog import PRODUCTS_BUCKET
from core_api.domain.seed import seed_id

API = "/api/v1"
LILY = seed_id("product", "lily-top")
MIA = seed_id("product", "mia-pants")
NORA = seed_id("product", "nora-bag")
SECRET = seed_id("product", "secret-top")


def photo(width: int = 480, height: int = 600, fmt: str = "PNG", **save) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (180, 140, 120)).save(out, fmt, **save)
    return out.getvalue()


class Recorder(EventPublisher):
    """Records each event with the product's status as another connection sees it when the
    event goes out: a status there proves the write was committed first."""

    def __init__(self, sessionmaker) -> None:
        self.sessionmaker = sessionmaker
        self.sent: list[tuple[str, str, str, str, str | None]] = []

    async def publish(self, stream: str, type: str, data: dict) -> None:
        async with self.sessionmaker() as session:
            status = await session.scalar(
                text("SELECT status FROM core.products WHERE id = :id"),
                {"id": data["product_id"]},
            )
        self.sent.append((stream, type, data["product_id"], data["change"], status))

    def changes(self) -> list[tuple[str, str]]:
        """(product id, change) in order."""
        return [(product, change) for _, _, product, change, _ in self.sent]

    def clear(self) -> None:
        self.sent.clear()


class Studio:
    def __init__(self, checkout: Checkout, staff, admin, events: Recorder) -> None:
        self.checkout, self.shop, self.client = checkout, checkout.shop, checkout.shop.client
        self.staff, self.admin, self.events = staff, admin, events

    def use(self, storage: ObjectStorage, bucket: str = PRODUCTS_BUCKET) -> None:
        """Rebuild the catalog and pricing services on this store."""
        factory = lambda: SqlAlchemyUnitOfWork(self.shop.sessionmaker)  # noqa: E731
        state = self.shop.app.state
        state.catalog_service, state.pricing_service, _ = create_catalog_services(
            factory, storage, self.events, bucket
        )

    async def call(self, method: str, path: str, headers=None, **kwargs):
        sent = self.staff if headers is None else headers
        return await self.client.request(method, f"{API}{path}", headers=sent, **kwargs)

    async def ok(self, method: str, path: str, status: int = 200, **kwargs) -> dict:
        response = await self.call(method, path, **kwargs)
        assert response.status_code == status, response.text
        return response.json() if response.content else {}

    async def create(self, **changes) -> dict:
        body = {
            "name": "Fleur Top",
            "category": "ao-thun-croptop",
            "description": "Áo croptop vải lụa.",
        } | changes
        return await self.ok("POST", "/admin/products", 201, json=body)

    async def product(self, id) -> dict:
        return await self.ok("GET", f"/admin/products/{id}")

    async def variant(self, product_id, status: int = 201, **body) -> dict:
        body = {"color": "Kem", "size": "M"} | body
        return await self.ok("POST", f"/admin/products/{product_id}/variants", status, json=body)

    async def upload(
        self,
        product_id,
        data: bytes | None = None,
        *,
        content_type="image/png",
        kind="MODEL",
        color: str | None = None,
        position: int | None = None,
    ):
        form = {"kind": kind}
        if color is not None:
            form["color"] = color
        if position is not None:
            form["position"] = str(position)
        files = {"file": ("a.png", data if data is not None else photo(), content_type)}
        return await self.call(
            "POST", f"/admin/products/{product_id}/images", data=form, files=files
        )

    async def uploaded(self, product_id, **options) -> dict:
        response = await self.upload(product_id, **options)
        assert response.status_code == 201, response.text
        return response.json()

    async def price(self, product_id, price: int, publish: bool = False, headers=None):
        return await self.call(
            "PUT",
            f"/admin/products/{product_id}/price",
            headers=self.admin if headers is None else headers,
            json={"price": price, "publish": publish},
        )

    async def ready(self, **changes) -> dict:
        """A hidden product with a price, a variant Kem/M and a photo of it: publishable."""
        product = await self.create(**changes)
        await self.variant(product["id"])
        await self.uploaded(product["id"], color="Kem")
        await self.shop.sql(
            "UPDATE core.products SET price = 250000 WHERE id = :id", id=product["id"]
        )
        return await self.product(product["id"])


def problem(response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


@pytest.fixture
async def studio(checkout: Checkout) -> AsyncIterator[Studio]:
    staff = await checkout.staff()
    admin = await checkout.admin()
    studio = Studio(checkout, staff, admin, Recorder(checkout.shop.sessionmaker))
    studio.use(MemoryStorage())
    yield studio


def new_id() -> str:
    return str(uuid.uuid4())
