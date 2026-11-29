"""FC-01..FC-04: routing, auth and catalog routes of FakeCoreApiClient (docs/plans/fixtures.md)."""

from __future__ import annotations

import pytest

from ai_service.adapters.core_api import CoreApiClient
from ai_service.core.errors import AppError
from ai_service.eval.fake_core_api import FakeCoreApiClient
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
        ("/admin/orders", "cus_lan", "FORBIDDEN"),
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
        "id", "color", "color_hex", "size", "in_stock", "effective_price",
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
