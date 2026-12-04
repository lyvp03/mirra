"""FC-01..FC-04, FC-10..FC-15: routing, auth and catalog routes of FakeCoreApiClient
(docs/plans/fixtures.md). The catalog behaves as core's does (docs/plans/c2-catalog.md section 3,
ADR 0016)."""

from __future__ import annotations

import unicodedata
from urllib.parse import quote

import pytest

from ai_service.adapters.core_api import CoreApiClient
from ai_service.core.errors import AppError
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_store import SETTINGS
from tests.catalog_data import VISIBLE_COUNT, product_id, user_id

DRESS = product_id("lily-mini-dress")
TOP = product_id("aurelia-top")


@pytest.fixture
def core() -> FakeCoreApiClient:
    return FakeCoreApiClient()


async def code_of(call) -> str:
    with pytest.raises(AppError) as exc:
        await call
    return exc.value.code


def test_fake_implements_the_interface(core: FakeCoreApiClient) -> None:
    assert isinstance(core, CoreApiClient)


async def test_fc01_unknown_calls_are_not_implemented(core: FakeCoreApiClient) -> None:
    for method, path in [("POST", "/cart/items"), ("GET", "/products/a/reviews"), ("PUT", "/me")]:
        with pytest.raises(NotImplementedError, match=f"{method} {path}"):
            await core.request(method, path, token=None)
    with pytest.raises(NotImplementedError, match="internal /variants"):
        await core.internal("/variants", {"ids": "a"})


@pytest.mark.parametrize(
    ("path", "token_key", "code"),
    [
        ("/cart", None, "UNAUTHENTICATED"),
        ("/cart", "staff_hoa", "FORBIDDEN"),
        ("/orders", None, "UNAUTHENTICATED"),
        ("/orders", "staff_hoa", "FORBIDDEN"),  # ADR 0025 D10
        ("/admin/orders", "cus_lan", "FORBIDDEN"),
        ("/admin/inventory/ledger", "cus_lan", "FORBIDDEN"),
        ("/admin/refunds", "staff_hoa", "FORBIDDEN"),  # B5 3-4: Admin
        ("/admin/reports/summary?from=2026-11-01&to=2026-11-30", "staff_hoa", "FORBIDDEN"),
    ],
)
async def test_fc02_protected_routes_check_the_role(core, path, token_key, code) -> None:
    token = core.token_for(token_key) if token_key else None
    assert await code_of(core.request("GET", path, token)) == code


async def test_fc02_an_unreadable_token_is_unauthenticated(core: FakeCoreApiClient) -> None:
    assert await code_of(core.request("GET", "/cart", "not-a-token")) == "UNAUTHENTICATED"


async def test_fc02_a_dev_jwt_identifies_the_fixture_user(core, make_token) -> None:
    token = make_token(sub=user_id("cus_lan"), role="CUSTOMER")
    cart = await core.request("GET", "/cart", token)
    assert [i["product_slug"] for i in cart["items"]] == ["grace-top"]


async def test_fc03_product_by_slug_is_the_public_view(core: FakeCoreApiClient) -> None:
    product = await core.request("GET", "/products/lily-mini-dress", token="anything")
    assert product["id"] == DRESS
    assert isinstance(product["price"], int)  # money is integer VND
    assert "status" not in product
    assert set(product["variants"][0]) == {
        "id", "color", "color_hex", "size", "in_stock", "effective_price", "low_stock",
    }  # fmt: skip
    assert product["size_chart"]["measurements"]["rows"]
    assert product["images"][0]["url"].startswith("http")
    assert core.calls == [("GET", "/products/lily-mini-dress", "anything")]


@pytest.mark.parametrize("slug", ["khong-ton-tai", "ingrid-blazer"])  # unknown, hidden
async def test_fc03_unknown_or_hidden_product_is_not_found(core, slug) -> None:
    assert await code_of(core.request("GET", f"/products/{slug}", None)) == "NOT_FOUND"


async def test_fc03_categories(core: FakeCoreApiClient) -> None:
    page = await core.request("GET", "/categories", None)
    assert {"slug": "chan-vay", "name": "Chân váy", "slot": "BOTTOM"} in page["items"]


async def test_fc04_ids_keep_order_and_skip_unknown_and_hidden(core) -> None:
    hidden = product_id("ingrid-blazer")
    page = await core.request("GET", f"/products?ids={TOP},missing,{hidden},{DRESS}", None)
    assert [p["id"] for p in page["items"]] == [TOP, DRESS]
    assert page["total"] == 2 and page["page"] == 1


async def test_fc04_more_than_30_ids_is_a_validation_error(core: FakeCoreApiClient) -> None:
    ids = ",".join(f"id-{n}" for n in range(31))
    assert await code_of(core.request("GET", f"/products?ids={ids}", None)) == "VALIDATION_ERROR"


async def test_fc04_pages_follow_b5(core: FakeCoreApiClient) -> None:
    first = await core.request("GET", "/products", None)
    assert (first["page"], first["page_size"], first["total"]) == (1, 20, VISIBLE_COUNT)
    assert len(first["items"]) == 20
    second = await core.request("GET", "/products?page=2", None)
    assert len(second["items"]) == VISIBLE_COUNT - 20
    too_big = core.request("GET", "/products?page_size=101", None)
    assert await code_of(too_big) == "VALIDATION_ERROR"


async def test_fc04_filters(core: FakeCoreApiClient) -> None:
    async def slugs(query: str) -> set[str]:
        page = await core.request("GET", f"/products?page_size=100&{query}", None)
        return {p["slug"] for p in page["items"]}

    assert await slugs("category=chan-vay") == {"florence-skirt", "daisy-skirt"}
    # Every L of the Fleur top is sold out.
    assert "fleur-top" in await slugs("size=L")
    assert "fleur-top" not in await slugs("size=L&in_stock=true")
    cheap = await core.request("GET", "/products?price_max=400000&page_size=100", None)
    effective = [p["sale_price"] or p["price"] for p in cheap["items"]]
    assert effective and max(effective) <= 400_000
    # The filters compare the effective price, not the list price.
    assert any(p["price"] > 400_000 for p in cheap["items"])


async def listed(core: FakeCoreApiClient, query: str = "") -> list[dict]:
    page = await core.request("GET", f"/products?page_size=100&{query}", None)
    return page["items"]


async def slugs_of(core: FakeCoreApiClient, query: str = "") -> list[str]:
    return [p["slug"] for p in await listed(core, query)]


def published(core: FakeCoreApiClient) -> list[dict]:
    return [p for p in core.store.products.values() if p["status"] == "PUBLISHED"]


async def test_fc10_list_items_have_no_size_chart_and_no_low_stock(core) -> None:
    for item in await listed(core):
        assert "size_chart" not in item and "status" not in item
        for variant in item["variants"]:
            assert set(variant) == {
                "id", "color", "color_hex", "size", "in_stock", "effective_price",
            }  # fmt: skip


async def test_fc10_a_product_page_without_a_chart_says_null(core: FakeCoreApiClient) -> None:
    bag = await core.request("GET", "/products/birdie-bag", None)
    assert bag["size_chart"] is None


@pytest.mark.parametrize("slug", ["aurelia-top", "daisy-top", "adele-midi-dress"])
async def test_fc11_low_stock_is_the_stock_from_1_to_the_threshold(core, slug) -> None:
    stocks = [v["stock"] for v in core.store.slugs[slug]["variants"]]
    product = await core.request("GET", f"/products/{slug}", None)
    expected = [stock if 1 <= stock <= 3 else None for stock in stocks]
    assert [v["low_stock"] for v in product["variants"]] == expected
    assert not any("stock" in v for v in product["variants"])


async def test_fc11_low_stock_follows_the_setting(core, monkeypatch) -> None:
    monkeypatch.setitem(SETTINGS, "inventory.low_stock_threshold", 0)
    product = await core.request("GET", "/products/aurelia-top", None)
    assert {v["low_stock"] for v in product["variants"]} == {None}


async def test_fc12_on_sale_keeps_products_a_promotion_makes_cheaper(core) -> None:
    expected = [
        p["slug"]
        for p in published(core)
        if p["sale_price"] is not None and p["sale_price"] < p["price"]
    ]
    assert "florence-skirt" in expected
    assert await slugs_of(core, "on_sale=true") == expected
    assert await slugs_of(core, "on_sale=false") == await slugs_of(core)


async def test_fc12_try_on_keeps_products_with_try_on_enabled(core) -> None:
    found = await slugs_of(core, "try_on=true")
    assert found == [p["slug"] for p in published(core) if p["try_on_enabled"]]
    assert "ophelia-blouse" not in found and "birdie-bag" not in found
    assert await slugs_of(core, "try_on=false") == await slugs_of(core)


@pytest.mark.parametrize("category", ["quan,chan-vay", "quan,,chan-vay,", "chan-vay,quan,mu"])
async def test_fc12_category_takes_several_slugs(core, category) -> None:
    assert set(await slugs_of(core, f"category={category}")) == {
        "aurelia-pants", "blair-shorts", "florence-skirt", "daisy-skirt",
    }  # fmt: skip


async def test_fc12_unknown_category_is_empty_and_no_slug_is_no_filter(core) -> None:
    assert await slugs_of(core, "category=mu") == []
    assert await slugs_of(core, "category=,") == await slugs_of(core)


async def test_fc12_colour_and_stock_hold_for_one_variant(core: FakeCoreApiClient) -> None:
    # Adele is sold out in "Trắng" but not in its other colour.
    assert "adele-midi-dress" in await slugs_of(core, "color=Trắng")
    assert "adele-midi-dress" in await slugs_of(core, "in_stock=true")
    assert "adele-midi-dress" not in await slugs_of(core, "color=Trắng&in_stock=1")


@pytest.mark.parametrize("sort", ["price", "-price"])
async def test_fc13_sort_by_effective_price_with_ties_by_id(core, sort) -> None:
    sign = -1 if sort == "-price" else 1
    expected = sorted(
        published(core), key=lambda p: (sign * (p["sale_price"] or p["price"]), p["id"])
    )
    assert await slugs_of(core, f"sort={sort}") == [p["slug"] for p in expected]


async def test_fc13_newest_keeps_the_given_order(core: FakeCoreApiClient) -> None:
    # The fixtures have no creation dates.
    assert await slugs_of(core, "sort=-created_at") == await slugs_of(core)
    page = await listed(core, f"ids={TOP},{DRESS}&sort=-created_at")
    assert [p["id"] for p in page] == [TOP, DRESS]


@pytest.mark.parametrize(
    ("q", "slug"),
    [
        ("mary jane", "clara-flats"),
        ("MAR jan", "clara-flats"),  # word prefixes, case ignored
        ("giay bup be", "clara-flats"),  # accents ignored, the Vietnamese name
        ("dam tre vai", "aria-maxi-dress"),  # "đ" matches "d"
        ("Đầm trễ", "aria-maxi-dress"),
    ],
)
async def test_fc14_q_matches_word_prefixes_without_accents(core, q, slug) -> None:
    assert slug in await slugs_of(core, f"q={quote(q)}")


async def test_fc14_every_word_of_q_must_match(core: FakeCoreApiClient) -> None:
    assert await slugs_of(core, "q=mary+tweed") == []
    assert await slugs_of(core, "q=ary") == []  # not inside a word
    assert await slugs_of(core, f"q={quote('   ')}") == await slugs_of(core)
    assert await slugs_of(core, f"q={quote(' !? ')}") == []  # nothing to search for


async def test_fc15_an_empty_ids_list_matches_nothing(core: FakeCoreApiClient) -> None:
    assert await slugs_of(core, "ids=") == []


async def test_fc15_a_repeated_id_is_listed_once(core: FakeCoreApiClient) -> None:
    page = await listed(core, f"ids={TOP},{DRESS},{TOP}")
    assert [p["id"] for p in page] == [TOP, DRESS]


@pytest.mark.parametrize(
    "query",
    [
        "in_stock=perhaps",
        "on_sale=2",
        "try_on=x",
        "price_min=abc",
        "price_min=-1",
        "price_max=2000000001",
        "page=abc",
        "page=0",
        "page=10001",
        "page_size=x",
        "page_size=0",
        "sort=name",
        "q=" + "a" * 101,
    ],
)
async def test_fc15_bad_input_is_a_validation_error(core, query) -> None:
    call = core.request("GET", f"/products?{query}", None)
    assert await code_of(call) == "VALIDATION_ERROR"


@pytest.mark.parametrize("slug", ["UPPER", "a%20b", "-x"])
async def test_fc15_a_malformed_slug_is_not_found(core, slug) -> None:
    assert await code_of(core.request("GET", f"/products/{slug}", None)) == "NOT_FOUND"


async def test_fc14_colours_typed_with_separate_accents(core: FakeCoreApiClient) -> None:
    composed = await slugs_of(core, f"color={quote('Đỏ')}")
    separate = await slugs_of(core, f"color={quote(unicodedata.normalize('NFD', 'Đỏ'))}")

    assert composed and separate == composed
