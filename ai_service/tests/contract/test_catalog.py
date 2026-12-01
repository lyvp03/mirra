"""CON-01..CON-03: the public catalog (B5 3-2; ADR 0016).

Both cores hold the fixture products under the same ids; the real one holds more, so lists are
narrowed to those ids. The default order is not compared (the fixtures have no creation dates).
"""

from __future__ import annotations

import unicodedata
from typing import Any
from urllib.parse import quote, urlencode
from uuid import uuid4

import pytest

from ai_service.adapters.core_api import CoreApiClient
from tests.catalog_data import product_id
from tests.contract import comparable
from tests.contract.comparable import PRODUCT_IDS, PUBLISHED_SLUGS, refusal

pytestmark = pytest.mark.contract

HIDDEN = product_id("ingrid-blazer")
TOP = product_id("aurelia-top")
DRESS = product_id("lily-mini-dress")


async def listed(core: CoreApiClient, ids: list[str] | None = None, **query: str) -> dict[str, Any]:
    """`GET /products` as the tools call it, narrowed to `ids` (default: the fixture products)."""
    wanted = PRODUCT_IDS if ids is None else ids
    params = {"ids": ",".join(wanted), "page_size": "30", **query}
    path = f"/products?{urlencode(params, quote_via=quote, safe=',')}"
    return await core.request("GET", path, None)


def ids_of(page: dict[str, Any]) -> list[str]:
    return [item["id"] for item in page["items"]]


def by_id(page: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["id"]: comparable.product(item) for item in page["items"]}


def paging(page: dict[str, Any]) -> tuple[int, int, int]:
    return page["page"], page["page_size"], page["total"]


# --------------------------------------------------------------------------- CON-01


async def test_con01_categories_in_menu_order(core, reference) -> None:
    answer = await core.request("GET", "/categories", None)

    assert answer == await reference.request("GET", "/categories", None)
    assert {"slug": "chan-vay", "name": "Chân váy", "slot": "BOTTOM"} in answer["items"]


async def test_con01_list_items_of_the_published_products(core, reference) -> None:
    page, expected = await listed(core), await listed(reference)

    assert by_id(page) == by_id(expected)
    assert paging(page) == paging(expected) == (1, 30, len(PUBLISHED_SLUGS))
    assert HIDDEN not in ids_of(page)


@pytest.mark.parametrize(
    "query",
    [
        {"category": "chan-vay"},
        {"category": "quan,chan-vay"},
        {"color": "Trắng"},
        {"color": "trắng", "in_stock": "true"},
        {"color": unicodedata.normalize("NFD", "Đỏ")},
        {"size": "l", "in_stock": "true"},
        {"price_min": "300000", "price_max": "500000"},
        {"on_sale": "true"},
        {"try_on": "true"},
        {"q": "mary jane"},
        {"q": "giay bup be"},
        {"q": "dam tre vai"},
    ],
    ids=lambda query: "&".join(f"{key}={value}" for key, value in query.items()),
)
async def test_con01_filters_find_the_same_products(core, reference, query) -> None:
    page, expected = await listed(core, **query), await listed(reference, **query)

    assert set(ids_of(page)) == set(ids_of(expected))
    assert 0 < page["total"] == expected["total"] < len(PUBLISHED_SLUGS)


@pytest.mark.parametrize("sort", ["price", "-price"])
async def test_con01_sorting_by_price(core, reference, sort: str) -> None:
    assert ids_of(await listed(core, sort=sort)) == ids_of(await listed(reference, sort=sort))


async def test_con01_pages(core, reference) -> None:
    query = {"sort": "price", "page": "2", "page_size": "10"}
    page, expected = await listed(core, **query), await listed(reference, **query)

    assert ids_of(page) == ids_of(expected)
    assert paging(page) == (2, 10, len(PUBLISHED_SLUGS))


async def test_con01_ids_once_each_and_only_visible_ones(core) -> None:
    page = await listed(core, [TOP, str(uuid4()), HIDDEN, DRESS, TOP])

    assert sorted(ids_of(page)) == sorted([TOP, DRESS])
    assert page["total"] == 2
    empty = await listed(core, [])
    assert (empty["items"], empty["total"]) == ([], 0)


# --------------------------------------------------------------------------- CON-02


@pytest.mark.parametrize("slug", PUBLISHED_SLUGS)
async def test_con02_product_page(core, reference, slug: str) -> None:
    path = f"/products/{slug}"
    answer = await core.request("GET", path, None)
    expected = await reference.request("GET", path, None)

    assert comparable.product(answer) == comparable.product(expected)


async def test_con02_stock_shows_only_as_availability_and_low_stock(core) -> None:
    top = await core.request("GET", "/products/fleur-top", None)
    sizes = {v["size"]: v for v in top["variants"]}

    assert sizes["L"]["in_stock"] is False and sizes["L"]["low_stock"] is None
    assert not any("stock" in v for v in top["variants"])
    bag = await core.request("GET", "/products/birdie-bag", None)
    assert bag["size_chart"] is None


# --------------------------------------------------------------------------- CON-03


@pytest.mark.parametrize("slug", ["khong-ton-tai", "ingrid-blazer", "UPPER", "a%20b"])
async def test_con03_no_such_product_page(core, slug: str) -> None:
    assert await refusal(core, f"/products/{slug}") == "NOT_FOUND"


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
        "page_size=0",
        "page_size=101",
        "sort=name",
        "q=" + "a" * 101,
        "ids=" + ",".join(str(uuid4()) for _ in range(31)),
    ],
    ids=lambda query: query[:30],
)
async def test_con03_bad_list_query(core, query: str) -> None:
    assert await refusal(core, f"/products?{query}") == "VALIDATION_ERROR"
