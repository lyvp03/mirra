"""AOC-04..07: the internal API for the AI service (B5 4-2; ADR 0004, 0017)."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import text
from tests.conftest import build_settings
from tests.integration.test_catalog_api import MEDIA, shop_catalog
from tests.integration.test_seed import TABLES, Announcements, MemoryStorage

from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.events import FaqKind
from core_api.domain.seed import SeedFaq, seed_id
from core_api.main import create_app
from core_api.services.seed import SeedService

pytestmark = pytest.mark.integration

KEY = "test-service-key"
INTERNAL = "/internal/v1"
FAQ = SeedFaq("faq-1", FaqKind.FAQ, "Đổi trả?", "Trong 7 ngày.")


def variant(slug: str, number: int) -> str:
    return str(seed_id("variant", f"{slug}-{number}"))


def product(slug: str) -> str:
    return str(seed_id("product", slug))


class Core:
    def __init__(self, client: httpx.AsyncClient, sessionmaker, signer) -> None:
        self.client, self.sessionmaker, self.signer = client, sessionmaker, signer

    async def get(self, path: str, key: str | None = KEY, **params):
        headers = {} if key is None else {"X-Service-Key": key}
        return await self.client.get(f"{INTERNAL}{path}", headers=headers, params=params)

    async def variants(self, *ids: str) -> list[dict]:
        response = await self.get("/variants", ids=",".join(ids))
        assert response.status_code == 200, response.text
        return response.json()["items"]

    async def sql(self, statement: str) -> None:
        async with self.sessionmaker() as session:
            await session.execute(text(statement))
            await session.commit()


@pytest.fixture
async def core(sessionmaker, signer) -> AsyncIterator[Core]:
    empty = "TRUNCATE " + ", ".join(f"core.{t}" for t in TABLES) + " CASCADE"

    async def clear() -> None:
        async with sessionmaker() as session:
            await session.execute(text(empty))
            await session.commit()

    await clear()
    catalog = shop_catalog()
    catalog = type(catalog)(**{**vars(catalog), "faqs": (FAQ,)})
    seeder = SeedService(
        lambda: SqlAlchemyUnitOfWork(sessionmaker), MemoryStorage(), Announcements()
    )
    await seeder.seed(catalog)
    app = create_app(build_settings(internal_service_key=KEY), signer=signer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            core = Core(client, sessionmaker, signer)
            await core.sql("UPDATE core.products SET status = 'HIDDEN' WHERE slug = 'secret-top'")
            await core.sql("UPDATE core.promotions SET starts_at = now() - interval '1 day'")
            yield core
    await clear()


# --------------------------------------------------------------------------- AOC-04 key

ROUTES = (
    "/settings",
    "/variants?ids=",
    "/index-documents/PRODUCT",
    f"/index-documents/FAQ/{uuid.uuid4()}",
)


@pytest.mark.parametrize("path", ROUTES)
@pytest.mark.parametrize("key", [None, "", "wrong", KEY + "x", "khoá"])
async def test_aoc04_only_the_service_key_opens_internal_routes(
    core: Core, path: str, key: str | None
) -> None:
    headers = {} if key is None else {"X-Service-Key": key.encode()}

    response = await core.client.get(f"{INTERNAL}{path}", headers=headers)

    assert (response.status_code, response.json()["code"]) == (401, "UNAUTHENTICATED")


async def test_aoc04_a_user_token_grants_nothing(core: Core) -> None:
    admin = SimpleNamespace(id=uuid.uuid4(), role="ADMIN", email_verified_at=None)
    headers = {"Authorization": f"Bearer {core.signer.sign_access(admin)}"}

    response = await core.client.get(f"{INTERNAL}/settings", headers=headers)

    assert response.status_code == 401


async def test_aoc04_without_a_configured_key_nothing_opens(signer) -> None:
    app = create_app(build_settings(), signer=signer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            response = await client.get(f"{INTERNAL}/settings", headers={"X-Service-Key": ""})

    assert response.status_code == 401


def test_aoc04_production_needs_a_service_key(signer) -> None:
    settings = build_settings(env="prod", public_web_url="https://mirra.example")

    with pytest.raises(RuntimeError, match="INTERNAL_SERVICE_KEY"):
        create_app(settings, signer=signer)


# --------------------------------------------------------------------------- AOC-05 settings


async def test_aoc05_every_setting_with_stored_values_over_defaults(core: Core) -> None:
    await core.sql("UPDATE core.settings SET value = '7' WHERE key = 'chat.action_ttl_minutes'")
    await core.sql("DELETE FROM core.setting_history WHERE setting_key = 'shipping.road_factor'")
    await core.sql("DELETE FROM core.settings WHERE key = 'shipping.road_factor'")

    settings = (await core.get("/settings")).json()["settings"]

    assert len(settings) == 23 + 4  # B5 7-2, plus support.* (ADR 0046)
    assert settings["chat.action_ttl_minutes"] == 7
    assert settings["shipping.road_factor"] == 1.3
    assert "shipping.tiers" in settings and "ai.budget_usd_month" in settings


# --------------------------------------------------------------------------- AOC-06 variants


async def test_aoc06_variants_in_the_order_asked(core: Core) -> None:
    lily, mia = variant("lily-top", 0), variant("mia-pants", 0)

    items = await core.variants(mia, str(uuid.uuid4()), lily, mia)

    assert [item["variant_id"] for item in items] == [mia, lily]
    assert items[1] == {
        "variant_id": lily,
        "product_id": product("lily-top"),
        "product_name": "Lily Top",
        "slot": "TOP",
        "color": "Kem",
        "size": "M",
        "effective_price": 300_000,
        "in_stock": False,
        "published": True,
        "try_on_enabled": True,
        "tryon_image_url": f"{MEDIA}/lily-top/1.webp",
    }


async def test_aoc06_hidden_products_say_so_and_accessories_have_no_photo(core: Core) -> None:
    items = await core.variants(variant("secret-top", 0), variant("nora-bag", 0))

    hidden, bag = items
    assert (hidden["published"], hidden["in_stock"]) == (False, True)
    assert (bag["slot"], bag["tryon_image_url"], bag["try_on_enabled"]) == (
        "ACCESSORY",
        None,
        False,
    )


async def test_aoc06_a_flat_lay_photo_comes_first(core: Core) -> None:
    await core.sql(
        "INSERT INTO core.product_images (product_id, color, kind, object_key, position) "
        f"VALUES ('{product('lily-top')}', NULL, 'FLAT_LAY', 'lily-top/flat.webp', 9)"
    )

    [item] = await core.variants(variant("lily-top", 2))

    assert item["tryon_image_url"] == f"{MEDIA}/lily-top/flat.webp"


async def test_aoc06_a_product_without_a_price_is_left_out(core: Core) -> None:
    await core.sql(
        "UPDATE core.products SET status = 'HIDDEN', price = NULL WHERE slug = 'mia-pants'"
    )

    assert await core.variants(variant("mia-pants", 0)) == []


async def test_aoc06_no_ids_no_items(core: Core) -> None:
    assert await core.variants() == []


@pytest.mark.parametrize(
    "ids", ["abc", ",".join(str(uuid.uuid4()) for _ in range(31))], ids=["not a uuid", "31"]
)
async def test_aoc06_bad_ids_are_refused(core: Core, ids: str) -> None:
    response = await core.get("/variants", ids=ids)

    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_ERROR")


# --------------------------------------------------------------------------- AOC-07 documents


async def test_aoc07_every_id_visible_or_not(core: Core) -> None:
    await core.sql("UPDATE core.faqs SET active = false")

    products = (await core.get("/index-documents/PRODUCT")).json()["ids"]
    faqs = (await core.get("/index-documents/FAQ")).json()["ids"]

    slugs = ("lily-top", "mia-pants", "nora-bag", "secret-top")
    assert sorted(products) == sorted(product(s) for s in slugs)
    assert faqs == [str(seed_id("faq", "faq-1"))]


async def test_aoc07_a_product_document(core: Core) -> None:
    lily = product("lily-top")

    body = (await core.get(f"/index-documents/PRODUCT/{lily}")).json()
    hidden = (await core.get(f"/index-documents/PRODUCT/{product('secret-top')}")).json()

    assert body == {
        "source_type": "PRODUCT",
        "id": lily,
        "visible": True,
        "name": "Lily Top",
        "name_vi": "Áo Lụa Đỏ",
        "category": "Áo thun",
        "material": "Cotton",
        "description": "Mô tả của lily-top.",
        "colors": ["Kem", "Đen"],
    }
    assert hidden["visible"] is False


async def test_aoc07_a_faq_document(core: Core) -> None:
    faq = str(seed_id("faq", "faq-1"))
    await core.sql("UPDATE core.faqs SET active = false")

    body = (await core.get(f"/index-documents/FAQ/{faq}")).json()

    assert body == {
        "source_type": "FAQ",
        "id": faq,
        "visible": False,
        "kind": "FAQ",
        "question": "Đổi trả?",
        "answer": "Trong 7 ngày.",
    }


@pytest.mark.parametrize("source", ["PRODUCT", "FAQ"])
async def test_aoc07_a_deleted_one_is_not_found(core: Core, source: str) -> None:
    response = await core.get(f"/index-documents/{source}/{uuid.uuid4()}")

    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")


@pytest.mark.parametrize("path", ["/index-documents/ORDER", "/index-documents/product"])
async def test_aoc07_other_types_are_refused(core: Core, path: str) -> None:
    response = await core.get(path)

    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_ERROR")
