"""CAT-06..09: the public catalog and settings over HTTP, on a small seeded shop."""

from __future__ import annotations

import unicodedata
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text
from tests.conftest import build_settings
from tests.integration.test_seed import TABLES, Announcements, MemoryStorage

from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.catalog import Slot
from core_api.domain.pricing import PriceCalculator
from core_api.domain.seed import (
    SeedCatalog,
    SeedCategory,
    SeedImage,
    SeedProduct,
    SeedSizeChart,
    SeedVariant,
    seed_id,
)
from core_api.main import create_app
from core_api.repositories.catalog import PromotionRepository
from core_api.services.pricing import PricingService
from core_api.services.seed import SeedService

pytestmark = pytest.mark.integration

API = "/api/v1"
MEDIA = "http://127.0.0.1:9000/products"
CHART = {"measures": ["bust"], "rows": [{"size": "S", "bust": "82-85"}]}


def item(slug: str, category: str, price: int, variants, *, sale=None, name_vi=None, images=()):
    return SeedProduct(
        slug=slug,
        name=slug.replace("-", " ").title(),
        name_vi=name_vi,
        category=category,
        size_chart="chart" if category != "tui-xach" else None,
        description=f"Mô tả của {slug}.",
        material="Cotton" if sale else None,
        price=price,
        sale_price=sale,
        variants=tuple(
            SeedVariant(f"{slug}-{n}", color, "#112233", size, stock)
            for n, (color, size, stock) in enumerate(variants)
        ),
        images=tuple(SeedImage(color, f"{slug}/{n}.webp") for n, color in enumerate(images)),
    )


def shop_catalog() -> SeedCatalog:
    products = (
        item(
            "lily-top",
            "ao-thun-croptop",
            400_000,
            [("Kem", "M", 0), ("Kem", "S", 5), ("Đen", "S", 2)],
            sale=300_000,
            name_vi="Áo Lụa Đỏ",
            images=("Đen", "Kem", "Kem"),
        ),
        item(
            "mia-pants",
            "quan",
            350_000,
            [("Đen", "S", 0)],
            name_vi="Quần Ống Rộng",
            images=("Đen",),
        ),
        item("nora-bag", "tui-xach", 500_000, [("Nâu", "Freesize", 10)], images=("Nâu",)),
        item("secret-top", "ao-thun-croptop", 100_000, [("Kem", "S", 9)], images=("Kem",)),
    )
    return SeedCatalog(
        categories=(
            SeedCategory("ao-thun-croptop", "Áo thun", Slot.TOP),
            SeedCategory("quan", "Quần", Slot.BOTTOM),
            SeedCategory("tui-xach", "Túi xách", Slot.ACCESSORY),
        ),
        size_charts=(SeedSizeChart("chart", "Áo nữ", CHART),),
        products=products,
        photos={},
    )


class Shop:
    def __init__(self, client: httpx.AsyncClient, sessionmaker) -> None:
        self.client, self.sessionmaker = client, sessionmaker

    async def sql(self, statement: str, **values) -> None:
        async with self.sessionmaker() as session:
            await session.execute(text(statement), values)
            await session.commit()

    async def get(self, path: str, **params):
        return await self.client.get(f"{API}{path}", params=params)

    async def slugs(self, **params) -> list[str]:
        response = await self.get("/products", **params)
        assert response.status_code == 200, response.text
        return [p["slug"] for p in response.json()["items"]]

    async def promote(self, slug: str, price: int, start_days: float, end_days: float) -> None:
        now = datetime.now(UTC)
        await self.sql(
            "INSERT INTO core.promotions (product_id, sale_price, starts_at, ends_at) "
            "VALUES (:product, :price, :start, :end)",
            product=seed_id("product", slug),
            price=price,
            start=now + timedelta(days=start_days),
            end=now + timedelta(days=end_days),
        )


@pytest.fixture
async def shop(sessionmaker) -> AsyncIterator[Shop]:
    empty = "TRUNCATE " + ", ".join(f"core.{t}" for t in TABLES) + " CASCADE"

    async def clear() -> None:
        async with sessionmaker() as session:
            await session.execute(text(empty))
            await session.commit()

    await clear()
    service = SeedService(
        lambda: SqlAlchemyUnitOfWork(sessionmaker), MemoryStorage(), Announcements()
    )
    await service.seed(shop_catalog())
    app = create_app(build_settings())
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            shop = Shop(client, sessionmaker)
            await shop.sql("UPDATE core.products SET status = 'HIDDEN' WHERE slug = 'secret-top'")
            # The seeded promotion starts on the catalog date; make it active whatever the clock.
            await shop.sql("UPDATE core.promotions SET starts_at = now() - interval '1 day'")
            yield shop
    await clear()


# --------------------------------------------------------------------------- CAT-08 shapes


async def test_cat08_categories_in_menu_order(shop: Shop) -> None:
    response = await shop.get("/categories")

    assert response.json() == {
        "items": [
            {"slug": "ao-thun-croptop", "name": "Áo thun", "slot": "TOP"},
            {"slug": "quan", "name": "Quần", "slot": "BOTTOM"},
            {"slug": "tui-xach", "name": "Túi xách", "slot": "ACCESSORY"},
        ]
    }


async def test_cat08_a_card(shop: Shop) -> None:
    body = (await shop.get("/products", page_size=1)).json()
    [card] = body["items"]

    assert (body["page"], body["page_size"], body["total"]) == (1, 1, 3)
    variant_ids = [str(seed_id("variant", f"lily-top-{n}")) for n in (1, 0, 2)]
    shown = [("Kem", "S", True), ("Kem", "M", False), ("Đen", "S", True)]
    assert card == {
        "id": str(seed_id("product", "lily-top")),
        "slug": "lily-top",
        "name": "Lily Top",
        "name_vi": "Áo Lụa Đỏ",
        "category": "ao-thun-croptop",
        "description": "Mô tả của lily-top.",
        "material": "Cotton",
        "price": 400_000,
        "sale_price": 300_000,
        "try_on_enabled": True,
        "rating_avg": None,
        "rating_count": 0,
        "sold_count": 0,
        "variants": [
            {
                "id": variant_id,
                "color": color,
                "color_hex": "#112233",
                "size": size,
                "in_stock": in_stock,
                "effective_price": 300_000,
            }
            # Colours in the order of their SKUs, sizes small to large.
            for variant_id, (color, size, in_stock) in zip(variant_ids, shown, strict=True)
        ],
        "images": [
            {"url": f"{MEDIA}/lily-top/1.webp", "color": "Kem", "kind": "MODEL", "position": 0},
            {"url": f"{MEDIA}/lily-top/2.webp", "color": "Kem", "kind": "MODEL", "position": 1},
            {"url": f"{MEDIA}/lily-top/0.webp", "color": "Đen", "kind": "MODEL", "position": 0},
        ],
    }


async def test_cat08_a_product_page_adds_the_size_chart_and_low_stock(shop: Shop) -> None:
    response = await shop.get("/products/lily-top")

    body = response.json()
    assert response.status_code == 200
    assert body["size_chart"] == {"name": "Áo nữ", "measurements": CHART}
    # 5 is plenty, 0 is sold out, 2 is "only 2 left" (threshold 3).
    assert [v["low_stock"] for v in body["variants"]] == [None, None, 2]
    assert "stock" not in body["variants"][0]
    assert (await shop.get("/products/nora-bag")).json()["size_chart"] is None


async def test_cat08_the_low_stock_threshold_is_a_setting(shop: Shop) -> None:
    await shop.sql(
        "UPDATE core.settings SET value = '0' WHERE key = 'inventory.low_stock_threshold'"
    )

    body = (await shop.get("/products/lily-top")).json()

    assert [v["low_stock"] for v in body["variants"]] == [None, None, None]


@pytest.mark.parametrize("slug", ["secret-top", "no-such-top", "UPPER", "a b"])
async def test_cat08_a_hidden_or_unknown_product_is_not_found(shop: Shop, slug: str) -> None:
    response = await shop.get(f"/products/{slug}")

    assert (response.status_code, response.json()["code"]) == (404, "NOT_FOUND")


# --------------------------------------------------------------------------- CAT-06 list


@pytest.mark.parametrize(
    ("params", "slugs"),
    [
        ({}, ["lily-top", "mia-pants", "nora-bag"]),
        ({"category": "quan"}, ["mia-pants"]),
        ({"category": "quan,tui-xach"}, ["mia-pants", "nora-bag"]),
        ({"category": "mu"}, []),
        ({"category": "Đầm"}, []),
        ({"category": "a b,quan"}, ["mia-pants"]),
        ({"color": "ĐEN"}, ["lily-top", "mia-pants"]),
        ({"size": "m"}, ["lily-top"]),
        ({"in_stock": "true"}, ["lily-top", "nora-bag"]),
        ({"color": "Đen", "in_stock": "true"}, ["lily-top"]),
        # Colour, size and stock hold for one variant: Kem in M is sold out.
        ({"color": "Kem", "size": "M", "in_stock": "true"}, []),
        ({"price_min": 320_000}, ["mia-pants", "nora-bag"]),
        ({"price_max": 300_000}, ["lily-top"]),
        ({"price_min": 300_000, "price_max": 350_000}, ["lily-top", "mia-pants"]),
        ({"on_sale": "true"}, ["lily-top"]),
        ({"try_on": "true"}, ["lily-top", "mia-pants"]),
        ({"q": "ao lua do"}, ["lily-top"]),
        ({"q": "LỤA"}, ["lily-top"]),
        ({"q": "qua rong"}, ["mia-pants"]),
        ({"q": "nora"}, ["nora-bag"]),
        ({"q": "mo ta"}, ["lily-top", "mia-pants", "nora-bag"]),
        ({"q": "ao quan"}, []),
        ({"q": "secret"}, []),
        ({"q": "   "}, ["lily-top", "mia-pants", "nora-bag"]),
        ({"q": " !? "}, []),
        ({"q": "___"}, []),
        ({"q": "lua lua lụa"}, ["lily-top"]),
        ({"q": "o'neil:* & | !( _"}, []),
        ({"sort": "price"}, ["lily-top", "mia-pants", "nora-bag"]),
        ({"sort": "-price"}, ["nora-bag", "mia-pants", "lily-top"]),
        ({"sort": "-created_at", "page": 2, "page_size": 2}, ["nora-bag"]),
        ({"page": 9}, []),
    ],
    ids=str,
)
async def test_cat06_filters_and_order(shop: Shop, params: dict, slugs: list[str]) -> None:
    assert await shop.slugs(**params) == slugs


async def test_cat06_a_search_typed_with_separate_accents(shop: Shop) -> None:
    decomposed = "lu" + "̣" + "a"  # "lụa" with the dot as its own character

    assert await shop.slugs(q=decomposed) == ["lily-top"]


async def test_cat06_by_ids(shop: Shop) -> None:
    wanted = [seed_id("product", s) for s in ("nora-bag", "secret-top", "lily-top")]
    ids = ",".join(str(i) for i in [*wanted, uuid.uuid4()])

    assert await shop.slugs(ids=ids) == ["lily-top", "nora-bag"]  # unknown and hidden skipped
    assert await shop.slugs(ids="") == []


@pytest.mark.parametrize(
    "params",
    [
        {"page": 0},
        {"page": 10_001},
        {"page_size": 101},
        {"page_size": 0},
        {"sort": "name"},
        {"ids": "abc"},
        {"ids": ",".join(str(uuid.uuid4()) for _ in range(31))},
        {"price_min": -1},
        {"price_max": 10**12},
        {"price_min": "rẻ"},
        {"q": "a" * 101},
        {"q": "a\x00b"},
        {"color": "a\x00b"},
        {"category": "a\x00b"},
        {"category": "a" * 501},
        {"size": "X" * 11},
        {"in_stock": "perhaps"},
    ],
    ids=lambda p: next(iter(p)),
)
async def test_cat06_bad_input_is_refused(shop: Shop, params: dict) -> None:
    response = await shop.get("/products", **params)

    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_ERROR")


# --------------------------------------------------------------------------- CAT-07 prices


async def test_cat07_filtering_and_sorting_use_the_price_shown(shop: Shop, sessionmaker) -> None:
    await shop.promote("mia-pants", 200_000, -1, 1)  # the lowest of two active ones wins
    await shop.promote("mia-pants", 250_000, -2, 2)
    await shop.promote("mia-pants", 1_000, 1, 2)  # not yet
    await shop.promote("mia-pants", 2_000, -3, -1)  # over
    await shop.promote("nora-bag", 900_000, -1, 1)  # above the price: no sale

    cards = (await shop.get("/products", sort="price")).json()["items"]

    now = datetime.now(UTC)
    async with sessionmaker() as session:
        active = await PromotionRepository(session).active_for(
            [uuid.UUID(c["id"]) for c in cards], now
        )
    for card in cards:
        mine = [p for p in active if str(p.product_id) == card["id"]]
        expected = PriceCalculator().effective_price(card["price"], mine, now)
        assert card["variants"][0]["effective_price"] == expected
        assert card["sale_price"] == (expected if expected < card["price"] else None)
        slug, price = card["slug"], expected
        assert slug in await shop.slugs(price_min=price, price_max=price)
        assert slug not in await shop.slugs(price_max=price - 1)
        assert slug not in await shop.slugs(price_min=price + 1)
    shown = [c["variants"][0]["effective_price"] for c in cards]
    assert shown == sorted(shown) == [200_000, 300_000, 500_000]
    assert await shop.slugs(on_sale="true", sort="price") == ["mia-pants", "lily-top"]


async def test_cat07_prices_by_variant(shop: Shop, sessionmaker) -> None:
    pricing = PricingService(lambda: SqlAlchemyUnitOfWork(sessionmaker))
    lily, mia = seed_id("variant", "lily-top-0"), seed_id("variant", "mia-pants-0")

    prices = await pricing.effective_prices([lily, mia, uuid.uuid4()], datetime.now(UTC))

    assert prices == {lily: 300_000, mia: 350_000}


# --------------------------------------------------------------------------- CAT-09 settings


async def test_cat09_the_web_reads_the_public_settings(shop: Shop) -> None:
    await shop.sql("UPDATE core.settings SET value = '7' WHERE key = 'tryon.daily_image_quota'")

    response = await shop.get("/settings/public")

    settings = response.json()["settings"]
    assert len(settings) == 12 + 4  # B5 7-2, plus the contact channels of ADR 0046
    assert settings["tryon.daily_image_quota"] == 7
    assert settings["support.phone"] == ""  # not set yet: the chat hides the channel
    assert settings["shipping.free_rules"][0] == {"min_subtotal": 499_000, "max_km": 30}
    assert "shipping.tiers" not in settings and "ai.budget_usd_month" not in settings


async def test_cat09_before_the_seed_the_defaults_apply(shop: Shop) -> None:
    await shop.sql("TRUNCATE core.settings CASCADE")

    settings = (await shop.get("/settings/public")).json()["settings"]

    assert (len(settings), settings["tryon.daily_image_quota"]) == (16, 5)


async def test_cat06_words_joined_by_punctuation_are_found(shop: Shop) -> None:
    await shop.sql(
        "UPDATE core.products SET description = 'Cotton/spandex, mềm mại.Thoáng' "
        "WHERE slug = 'nora-bag'"
    )

    assert await shop.slugs(q="spandex") == ["nora-bag"]
    assert await shop.slugs(q="thoang") == ["nora-bag"]


@pytest.mark.parametrize("color", ["Nâu", "NÂU"])
async def test_cat06_colours_typed_with_separate_accents(shop: Shop, color: str) -> None:
    decomposed = unicodedata.normalize("NFD", color)
    assert decomposed != color

    assert await shop.slugs(color=decomposed) == ["nora-bag"]


async def test_cat08_a_slug_the_database_cannot_hold_is_refused(shop: Shop) -> None:
    response = await shop.client.get(f"{API}/products/abc%00def")

    assert (response.status_code, response.json()["code"]) == (422, "VALIDATION_ERROR")
