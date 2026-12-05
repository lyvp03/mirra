"""PRD-06: the try-on switch and publishing, row by row of plan C8 section 4 (D2, D3, D4)."""

from __future__ import annotations

import uuid

import pytest
from tests.integration.orders import BAG, KEM_S
from tests.integration.products import LILY, NORA, Studio, problem

pytestmark = pytest.mark.integration


def try_on(studio: Studio, id, enabled: bool):
    return studio.call("PUT", f"/admin/products/{id}/try-on", json={"enabled": enabled})


async def variant_infos(studio: Studio, *ids) -> list:
    """What ai_service reads at `/internal/v1/variants`."""
    catalog = studio.shop.app.state.catalog_service
    return await catalog.get_variants([uuid.UUID(str(i)) for i in ids])


# --------------------------------------------------------------------------- publishing


async def test_prd06_create_is_hidden_without_a_price(studio: Studio) -> None:
    created = await studio.create()

    assert (created["status"], created["price"]) == ("HIDDEN", None)


async def test_prd06_publishable_needs_price_variant_and_photo(studio: Studio) -> None:
    created = await studio.create()
    id = created["id"]
    await studio.shop.sql("UPDATE core.products SET price = 200000 WHERE id = :id", id=id)

    no_variant = await studio.call("PATCH", f"/admin/products/{id}", json={"status": "PUBLISHED"})
    await studio.variant(id)
    await studio.uploaded(id, color=None)  # a photo for every colour counts
    published = await studio.ok("PATCH", f"/admin/products/{id}", json={"status": "PUBLISHED"})

    assert problem(no_variant) == (409, "NOT_PUBLISHABLE")
    assert no_variant.json()["missing"] == ["VARIANT", "IMAGE"]
    assert (published["status"], published["publish_missing"]) == ("PUBLISHED", [])


async def test_prd06_a_photo_of_another_colour_does_not_count(studio: Studio) -> None:
    product = await studio.ready()
    id = product["id"]
    await studio.variant(id, color="Đen")
    [kem] = product["images"]
    await studio.ok("PATCH", f"/admin/images/{kem['id']}", json={"color": "Đen"})
    kem_variant = next(v for v in (await studio.product(id))["variants"] if v["color"] == "Kem")
    await studio.ok("DELETE", f"/admin/variants/{kem_variant['id']}", 204)
    assert (await studio.product(id))["publish_missing"] == []

    dark = next(v for v in (await studio.product(id))["variants"] if v["color"] == "Đen")
    await studio.variant(id, color="Kem")
    await studio.ok("DELETE", f"/admin/variants/{dark['id']}", 204)

    assert (await studio.product(id))["publish_missing"] == ["IMAGE"]


async def test_prd06_staff_hide_and_show_a_priced_product(studio: Studio) -> None:
    hidden = await studio.ok("PATCH", f"/admin/products/{LILY}", json={"status": "HIDDEN"})
    shown = await studio.ok("PATCH", f"/admin/products/{LILY}", json={"status": "PUBLISHED"})

    assert (hidden["status"], shown["status"]) == ("HIDDEN", "PUBLISHED")


async def test_prd06_staff_cannot_show_an_unpriced_product(studio: Studio) -> None:
    created = await studio.create()
    await studio.variant(created["id"])
    await studio.uploaded(created["id"], color="Kem")

    response = await studio.call(
        "PATCH", f"/admin/products/{created['id']}", json={"status": "PUBLISHED"}
    )

    assert problem(response) == (409, "NOT_PUBLISHABLE")
    assert response.json()["missing"] == ["PRICE"]


async def test_prd06_a_shown_product_keeps_its_last_variant_and_photo(studio: Studio) -> None:
    product = await studio.ready()
    id = product["id"]
    await studio.ok("PATCH", f"/admin/products/{id}", json={"status": "PUBLISHED"})
    [variant], [image] = product["variants"], product["images"]

    last_variant = await studio.call("DELETE", f"/admin/variants/{variant['id']}")
    last_photo = await studio.call("DELETE", f"/admin/images/{image['id']}")
    moved_away = await studio.call(
        "PATCH", f"/admin/variants/{variant['id']}", json={"color": "Đen"}
    )

    assert problem(last_variant) == (409, "NOT_PUBLISHABLE")
    assert last_variant.json()["missing"] == ["VARIANT", "IMAGE"]
    assert problem(last_photo) == (409, "NOT_PUBLISHABLE")
    assert last_photo.json()["missing"] == ["IMAGE"]
    assert problem(moved_away) == (409, "NOT_PUBLISHABLE")
    hidden = await studio.ok("PATCH", f"/admin/products/{id}", json={"status": "HIDDEN"})
    assert hidden["status"] == "HIDDEN"
    await studio.ok("DELETE", f"/admin/images/{image['id']}", 204)  # hidden: allowed


# --------------------------------------------------------------------------- try-on


async def test_prd06_an_accessory_is_never_tried_on(studio: Studio) -> None:
    response = await try_on(studio, NORA, True)

    assert problem(response) == (409, "FLAT_LAY_REQUIRED")
    assert (response.json()["reason"], response.json()["colors"]) == ("ACCESSORY", [])


async def test_prd06_every_colour_needs_a_reference(studio: Studio) -> None:
    product = await studio.ready()
    id = product["id"]
    await studio.variant(id, color="Đen")
    await studio.variant(id, color="Xanh")

    refused = await try_on(studio, id, True)
    await studio.uploaded(id, color="Đen", kind="FLAT_LAY")
    await studio.uploaded(id, color="Xanh")
    enabled = await studio.ok("PUT", f"/admin/products/{id}/try-on", json={"enabled": True})

    assert problem(refused) == (409, "FLAT_LAY_REQUIRED")
    assert refused.json() | {"type": "", "title": "", "detail": ""} == {
        "type": "",
        "title": "",
        "detail": "",
        "status": 409,
        "code": "FLAT_LAY_REQUIRED",
        "reason": "MISSING_REFERENCE",
        "colors": ["Đen", "Xanh"],
    }
    assert enabled["try_on_enabled"] is True
    assert [c["has_reference"] for c in enabled["colours"]] == [True, True, True]


async def test_prd06_switching_off_is_always_allowed(studio: Studio) -> None:
    off = await studio.ok("PUT", f"/admin/products/{LILY}/try-on", json={"enabled": False})
    off_again = await studio.ok("PUT", f"/admin/products/{NORA}/try-on", json={"enabled": False})

    assert (off["try_on_enabled"], off_again["try_on_enabled"]) == (False, False)


async def test_prd06_the_flat_lay_is_the_reference(studio: Studio) -> None:
    product = await studio.ready()
    id = product["id"]
    flat = await studio.uploaded(id, color="Kem", kind="FLAT_LAY")

    shown = await studio.product(id)
    [info] = await variant_infos(studio, shown["variants"][0]["id"])

    assert {i["id"]: i["is_tryon_reference"] for i in shown["images"]} == {
        product["images"][0]["id"]: False,
        flat["id"]: True,
    }
    assert info.tryon_image_url == flat["url"]


async def test_prd06_a_new_colour_while_on_is_allowed_but_not_tryable(studio: Studio) -> None:
    product = await studio.ready()
    id = product["id"]
    await studio.ok("PUT", f"/admin/products/{id}/try-on", json={"enabled": True})

    dark = await studio.variant(id, color="Đen")

    shown = await studio.product(id)
    assert shown["try_on_enabled"] is True
    assert [(c["color"], c["has_reference"]) for c in shown["colours"]] == [
        ("Kem", True),
        ("Đen", False),
    ]
    kem = shown["variants"][0]["id"]
    infos = {str(i.variant_id): i for i in await variant_infos(studio, kem, dark["id"])}
    await studio.ok("PATCH", f"/admin/products/{id}", json={"status": "PUBLISHED"})
    assert infos[kem].tryon_image_url is not None
    assert infos[dark["id"]].tryon_image_url is None


async def test_prd06_the_last_reference_of_a_colour_stays_while_on(studio: Studio) -> None:
    product = await studio.ready()
    id = product["id"]
    [first] = product["images"]
    second = await studio.uploaded(id, color="Kem")
    await studio.ok("PUT", f"/admin/products/{id}/try-on", json={"enabled": True})

    await studio.ok("DELETE", f"/admin/images/{first['id']}", 204)  # the second takes over
    last = await studio.call("DELETE", f"/admin/images/{second['id']}")
    moved = await studio.call("PATCH", f"/admin/images/{second['id']}", json={"color": None})

    assert problem(last) == (409, "FLAT_LAY_REQUIRED")
    assert (last.json()["reason"], last.json()["colors"]) == ("MISSING_REFERENCE", ["Kem"])
    assert moved.status_code == 200  # a photo for every colour still serves Kem
    await studio.ok("PUT", f"/admin/products/{id}/try-on", json={"enabled": False})
    await studio.ok("DELETE", f"/admin/images/{second['id']}", 204)


async def test_prd06_a_colour_already_missing_does_not_block_other_photos(studio: Studio) -> None:
    product = await studio.ready()
    id = product["id"]
    await studio.ok("PUT", f"/admin/products/{id}/try-on", json={"enabled": True})
    await studio.variant(id, color="Đen")  # no photo yet
    extra = await studio.uploaded(id, color="Kem")

    await studio.ok("DELETE", f"/admin/images/{extra['id']}", 204)


async def test_prd06_an_accessory_category_switches_try_on_off(studio: Studio) -> None:
    moved = await studio.ok("PATCH", f"/admin/products/{LILY}", json={"category": "tui-xach"})

    assert (moved["try_on_enabled"], moved["category"]["slot"]) == (False, "ACCESSORY")
    assert all(not c["has_reference"] for c in moved["colours"])


# --------------------------------------------------------------------------- hidden products


async def test_prd06_a_hidden_product_leaves_the_shop_carts_and_the_assistant(
    studio: Studio,
) -> None:
    cart = "/api/v1/cart"
    customer = studio.checkout.headers
    await studio.client.put(f"{cart}/items/{BAG}", headers=customer, json={"quantity": 1})

    await studio.ok("PATCH", f"/admin/products/{NORA}", json={"status": "HIDDEN"})

    page = await studio.client.get("/api/v1/products/nora-bag")
    lines = (await studio.client.get(cart, headers=customer)).json()["items"]
    add = await studio.client.put(f"{cart}/items/{BAG}", headers=customer, json={"quantity": 2})
    [info] = await variant_infos(studio, BAG)
    listed = await studio.client.get("/api/v1/products", params={"ids": str(NORA)})
    assert problem(page) == (404, "NOT_FOUND")
    assert [line["purchasable"] for line in lines] == [False]
    assert problem(add) == (409, "PRODUCT_UNAVAILABLE")
    assert info.published is False
    assert listed.json()["items"] == []


async def test_prd06_orders_keep_a_hidden_product(studio: Studio) -> None:
    placed = await studio.checkout.placed([(KEM_S, 1)])

    await studio.ok("PATCH", f"/admin/products/{LILY}", json={"status": "HIDDEN"})

    order = await studio.checkout.order(placed["order"]["code"], token=placed["order_token"])
    assert order.status_code == 200
    [item] = order.json()["items"]
    assert (item["product_name"], item["unit_price"]) == ("Lily Top", 300_000)
