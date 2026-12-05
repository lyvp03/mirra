"""PRD-03, PRD-04, PRD-08: products and variants managed by Staff, and the `product.changed`
events they send (plan C8 sections 2, 3 rule 4 and 8)."""

from __future__ import annotations

import pytest
from tests.integration.accounts import claims
from tests.integration.orders import BAG, KEM_S
from tests.integration.products import LILY, MIA, NORA, SECRET, Studio, new_id, problem

pytestmark = pytest.mark.integration


# --------------------------------------------------------------------------- PRD-03 products


async def test_prd03_a_new_product_is_hidden_and_unpriced(studio: Studio) -> None:
    created = await studio.create(name_vi="Áo Lụa Hoa", material="Lụa", ai_generated=True)

    assert created | {"id": "", "updated_at": ""} == {
        "id": "",
        "slug": "fleur-top",
        "name": "Fleur Top",
        "name_vi": "Áo Lụa Hoa",
        "category": {"slug": "ao-thun-croptop", "name": "Áo thun", "slot": "TOP"},
        "status": "HIDDEN",
        "price": None,
        "sale_price": None,
        "try_on_enabled": False,
        "ai_generated": True,
        "variant_count": 0,
        "stock_total": 0,
        "thumbnail_url": None,
        "updated_at": "",
        "description": "Áo croptop vải lụa.",
        "material": "Lụa",
        "size_chart": None,
        "variants": [],
        "images": [],
        "colours": [],
        "publish_missing": ["PRICE", "VARIANT", "IMAGE"],
        "can_delete": True,
    }
    assert created["updated_at"].endswith("Z")
    assert await studio.product(created["id"]) == created


async def test_prd03_text_is_stored_composed(studio: Studio) -> None:
    decomposed = "Áo Lụa"  # typed with separate accents

    created = await studio.create(name=decomposed, name_vi=" ", material="")

    assert (created["name"], created["name_vi"], created["material"]) == ("Áo Lụa", None, None)
    assert created["slug"] == "ao-lua"


async def test_prd03_slugs(studio: Studio) -> None:
    first = await studio.create()
    second = await studio.create()
    typed = await studio.create(slug="ao-dep-2026")
    taken = await studio.call("POST", "/admin/products", json={**_body(), "slug": "ao-dep-2026"})
    malformed = await studio.call("POST", "/admin/products", json={**_body(), "slug": "Áo đẹp"})

    assert [first["slug"], second["slug"], typed["slug"]] == [
        "fleur-top",
        "fleur-top-2",
        "ao-dep-2026",
    ]
    assert problem(taken) == (409, "SLUG_TAKEN")
    assert problem(malformed) == (422, "VALIDATION_ERROR")


async def test_prd03_unknown_category_or_size_chart(studio: Studio) -> None:
    category = await studio.call("POST", "/admin/products", json={**_body(), "category": "x"})
    chart = await studio.call(
        "POST", "/admin/products", json={**_body(), "size_chart_id": new_id()}
    )

    assert problem(category) == (422, "VALIDATION_ERROR")
    assert category.json()["errors"][0]["field"] == "category"
    assert chart.json()["errors"][0]["field"] == "size_chart_id"


async def test_prd03_patch_changes_what_is_sent(studio: Studio) -> None:
    created = await studio.create()
    [(chart,)] = await studio.shop.sql("SELECT id FROM core.size_charts")

    patched = await studio.ok(
        "PATCH",
        f"/admin/products/{created['id']}",
        json={
            "name": "Fleur Top Mới",
            "material": "Cotton",
            "category": "quan",
            "size_chart_id": str(chart),
            "slug": "fleur-moi",
        },
    )

    assert (patched["name"], patched["material"], patched["slug"]) == (
        "Fleur Top Mới",
        "Cotton",
        "fleur-moi",
    )
    assert patched["category"]["slug"] == "quan"
    assert patched["size_chart"] == {"id": str(chart), "name": "Áo nữ"}
    assert patched["description"] == created["description"]
    cleared = await studio.ok(
        "PATCH", f"/admin/products/{created['id']}", json={"size_chart_id": None}
    )
    assert cleared["size_chart"] is None


@pytest.mark.parametrize(
    "body",
    [{"price": 100_000}, {"name": None}, {"status": "DRAFT"}, {"try_on_enabled": True}],
)
async def test_prd03_staff_cannot_send_a_price_or_unknown_fields(studio: Studio, body) -> None:
    response = await studio.call("PATCH", f"/admin/products/{LILY}", json=body)

    assert problem(response) == (422, "VALIDATION_ERROR")
    [(price,)] = await studio.shop.sql("SELECT price FROM core.products WHERE id = :id", id=LILY)
    assert price == 400_000


async def test_prd03_the_slug_of_a_shown_product_stays(studio: Studio) -> None:
    response = await studio.call("PATCH", f"/admin/products/{LILY}", json={"slug": "lily-moi"})
    same = await studio.call("PATCH", f"/admin/products/{LILY}", json={"slug": "lily-top"})

    assert problem(response) == (422, "VALIDATION_ERROR")
    assert response.json()["errors"][0]["field"] == "slug"
    assert same.status_code == 200


async def test_prd03_a_slug_taken_by_another_product(studio: Studio) -> None:
    created = await studio.create()

    response = await studio.call(
        "PATCH", f"/admin/products/{created['id']}", json={"slug": "lily-top"}
    )

    assert problem(response) == (409, "SLUG_TAKEN")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/admin/products"),
        ("POST", "/admin/products"),
        ("GET", f"/admin/products/{LILY}"),
        ("PATCH", f"/admin/products/{LILY}"),
        ("DELETE", f"/admin/products/{LILY}"),
        ("POST", f"/admin/products/{LILY}/variants"),
        ("PATCH", f"/admin/variants/{KEM_S}"),
        ("DELETE", f"/admin/variants/{KEM_S}"),
        ("POST", f"/admin/products/{LILY}/images"),
        ("PATCH", f"/admin/images/{LILY}"),
        ("DELETE", f"/admin/images/{LILY}"),
        ("PUT", f"/admin/products/{LILY}/try-on"),
        ("GET", "/admin/size-charts"),
    ],
)
async def test_prd03_staff_routes_refuse_customers_and_guests(studio: Studio, method, path) -> None:
    customer = await studio.call(method, path, headers=studio.checkout.headers, json={})
    guest = await studio.call(method, path, headers={}, json={})

    assert problem(customer) == (403, "FORBIDDEN")
    assert problem(guest) == (401, "UNAUTHENTICATED")


async def test_prd03_an_admin_may_do_what_staff_do(studio: Studio) -> None:
    response = await studio.call("POST", "/admin/products", headers=studio.admin, json=_body())

    assert response.status_code == 201


async def test_prd03_the_list_and_a_row(studio: Studio) -> None:
    page = await studio.ok("GET", "/admin/products")

    lily = next(row for row in page["items"] if row["id"] == str(LILY))
    assert lily | {"updated_at": "", "thumbnail_url": ""} == {
        "id": str(LILY),
        "slug": "lily-top",
        "name": "Lily Top",
        "name_vi": "Áo Lụa Đỏ",
        "category": {"slug": "ao-thun-croptop", "name": "Áo thun", "slot": "TOP"},
        "status": "PUBLISHED",
        "price": 400_000,
        "sale_price": 300_000,
        "try_on_enabled": True,
        "ai_generated": False,
        "variant_count": 3,
        "stock_total": 7,
        "thumbnail_url": "",
        "updated_at": "",
    }
    assert lily["thumbnail_url"] == "http://media.test/products/lily-top/1.webp"  # Kem first
    assert (page["page"], page["page_size"], page["total"]) == (1, 20, 4)


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"status": "HIDDEN"}, {"new", SECRET}),
        ({"priced": "false"}, {"new"}),
        ({"priced": "true", "status": "PUBLISHED"}, {LILY, MIA, NORA}),
        ({"category": "quan,tui-xach"}, {MIA, NORA}),
        ({"q": "Lụa"}, {LILY}),
        ({"q": "LILY-TOP-2"}, {LILY}),  # a SKU
        ({"q": "fleur"}, {"new"}),
        ({"q": "100%"}, set()),
    ],
)
async def test_prd03_list_filters(studio: Studio, params: dict, expected: set) -> None:
    new = await studio.create()

    page = await studio.ok("GET", "/admin/products", params=params)

    wanted = {new["id"] if item == "new" else str(item) for item in expected}
    assert {row["id"] for row in page["items"]} == wanted


async def test_prd03_the_last_changed_comes_first_and_pages(studio: Studio) -> None:
    new = await studio.create()
    await studio.ok("PATCH", f"/admin/products/{MIA}", json={"material": "Kaki"})

    page = await studio.ok("GET", "/admin/products", params={"page_size": 2})
    second = await studio.ok("GET", "/admin/products", params={"page_size": 2, "page": 2})

    assert [row["id"] for row in page["items"]] == [str(MIA), new["id"]]
    assert (page["total"], len(second["items"])) == (5, 2)


async def test_prd03_a_product_without_history_is_deleted(studio: Studio) -> None:
    created = await studio.create()
    await studio.variant(created["id"])

    await studio.ok("DELETE", f"/admin/products/{created['id']}", 204)

    assert problem(await studio.call("GET", f"/admin/products/{created['id']}")) == (
        404,
        "NOT_FOUND",
    )


async def test_prd03_a_product_with_orders_or_ledger_rows_stays(studio: Studio) -> None:
    await studio.checkout.placed([(KEM_S, 1)])
    stocked = await studio.create()
    await studio.variant(stocked["id"], stock=3)

    sold = await studio.call("DELETE", f"/admin/products/{LILY}")
    received = await studio.call("DELETE", f"/admin/products/{stocked['id']}")

    assert problem(sold) == (409, "PRODUCT_HAS_ORDERS")
    assert problem(received) == (409, "PRODUCT_HAS_ORDERS")
    assert (await studio.product(LILY))["can_delete"] is False
    assert (await studio.product(MIA))["can_delete"] is True


async def test_prd03_an_unpriced_product_is_not_publishable(studio: Studio) -> None:
    created = await studio.create()

    response = await studio.call(
        "PATCH", f"/admin/products/{created['id']}", json={"status": "PUBLISHED"}
    )

    assert problem(response) == (409, "NOT_PUBLISHABLE")
    assert response.json()["missing"] == ["PRICE", "VARIANT", "IMAGE"]


async def test_prd03_size_charts(studio: Studio) -> None:
    charts = await studio.ok("GET", "/admin/size-charts")

    assert [c["name"] for c in charts["items"]] == ["Áo nữ"]


async def test_prd03_unknown_ids_are_not_found(studio: Studio) -> None:
    for method, path in [
        ("GET", f"/admin/products/{new_id()}"),
        ("PATCH", f"/admin/products/{new_id()}"),
        ("DELETE", f"/admin/products/{new_id()}"),
        ("PATCH", f"/admin/variants/{new_id()}"),
        ("DELETE", f"/admin/images/{new_id()}"),
    ]:
        assert problem(await studio.call(method, path, json={})) == (404, "NOT_FOUND")


# --------------------------------------------------------------------------- PRD-04 variants


async def test_prd04_generated_skus_number_products_and_colours(studio: Studio) -> None:
    first = await studio.create()
    second = await studio.create()

    skus = [
        (await studio.variant(first["id"], color="Kem", size="M"))["sku"],
        (await studio.variant(first["id"], color="Kem", size="s"))["sku"],
        (await studio.variant(first["id"], color="Đen", size="Free size"))["sku"],
        (await studio.variant(second["id"], color="Kem", size="M"))["sku"],
        (await studio.variant(first["id"], color="Kem", size="L"))["sku"],
    ]

    assert skus == ["MR001-C1-M", "MR001-C1-S", "MR001-C2-FREESIZE", "MR002-C1-M", "MR001-C1-L"]


async def test_prd04_a_variant(studio: Studio) -> None:
    created = await studio.create()

    variant = await studio.variant(
        created["id"], color="Kem", color_hex="#AABBCC", size="M", sku="fl-kem-m"
    )

    assert variant | {"id": ""} == {
        "id": "",
        "sku": "FL-KEM-M",
        "color": "Kem",
        "color_hex": "#aabbcc",
        "size": "M",
        "weight_gram": 180,  # the category's default (D10)
        "stock": 0,
        "has_history": False,
    }


async def test_prd04_weight_is_prefilled_per_category(studio: Studio) -> None:
    pants = await studio.create(category="quan")

    default = await studio.variant(pants["id"], size="S")
    typed = await studio.variant(pants["id"], size="M", weight_gram=420)

    assert (default["weight_gram"], typed["weight_gram"]) == (400, 420)


async def test_prd04_an_existing_colour_gives_its_hex(studio: Studio) -> None:
    created = await studio.create()
    await studio.variant(created["id"], color="Kem", color_hex="#aabbcc", size="M")

    same = await studio.variant(created["id"], color="kem", color_hex="#000000", size="S")

    assert (same["color"], same["color_hex"]) == ("Kem", "#aabbcc")
    product = await studio.product(created["id"])
    assert product["colours"] == [{"color": "Kem", "color_hex": "#aabbcc", "has_reference": False}]


@pytest.mark.parametrize(("color", "size"), [("Kem", "M"), ("kem", "m")])
async def test_prd04_one_variant_per_colour_and_size(studio: Studio, color, size) -> None:
    created = await studio.create()
    await studio.variant(created["id"])

    response = await studio.call(
        "POST", f"/admin/products/{created['id']}/variants", json={"color": color, "size": size}
    )

    assert problem(response) == (422, "VALIDATION_ERROR")
    assert response.json()["errors"] == [
        {"field": "size", "message": "Đã có biến thể cùng màu và size"}
    ]


async def test_prd04_a_typed_sku_must_be_free(studio: Studio) -> None:
    created = await studio.create()
    await studio.variant(created["id"], sku="FL-1")

    taken = await studio.call(
        "POST",
        f"/admin/products/{created['id']}/variants",
        json={"color": "Đen", "size": "M", "sku": "fl-1"},
    )
    malformed = await studio.call(
        "POST",
        f"/admin/products/{created['id']}/variants",
        json={"color": "Đen", "size": "M", "sku": "FL 1"},
    )

    assert problem(taken) == (409, "SKU_TAKEN")
    assert problem(malformed) == (422, "VALIDATION_ERROR")


async def test_prd04_initial_stock_is_a_receipt_by_the_actor(studio: Studio) -> None:
    created = await studio.create()

    stocked = await studio.variant(created["id"], stock=5)
    empty = await studio.variant(created["id"], size="S")

    rows = await studio.shop.sql(
        "SELECT variant_id, delta, reason, order_id, actor_id, note FROM core.inventory_ledger "
        "WHERE variant_id IN (:a, :b)",
        a=stocked["id"],
        b=empty["id"],
    )
    staff_id = claims(studio.staff)["sub"]
    assert [(str(v), d, r, o, str(a), n) for v, d, r, o, a, n in rows] == [
        (stocked["id"], 5, "RECEIVE", None, staff_id, "Nhập ban đầu")
    ]
    assert (stocked["stock"], stocked["has_history"], empty["has_history"]) == (5, True, False)


async def test_prd04_the_stock_is_not_changed_here(studio: Studio) -> None:
    response = await studio.call("PATCH", f"/admin/variants/{KEM_S}", json={"stock": 50})

    assert problem(response) == (422, "VALIDATION_ERROR")


async def test_prd04_patch_a_variant(studio: Studio) -> None:
    created = await studio.create()
    kem_m = await studio.variant(created["id"], color_hex="#aabbcc")
    kem_s = await studio.variant(created["id"], size="S")

    patched = await studio.ok(
        "PATCH",
        f"/admin/variants/{kem_m['id']}",
        json={"color_hex": "#112233", "weight_gram": 210, "sku": "FL-NEW", "size": "XS"},
    )

    assert (patched["color_hex"], patched["weight_gram"], patched["sku"], patched["size"]) == (
        "#112233",
        210,
        "FL-NEW",
        "XS",
    )
    variants = {v["id"]: v for v in (await studio.product(created["id"]))["variants"]}
    assert variants[kem_s["id"]]["color_hex"] == "#112233"  # the whole colour
    clash = await studio.call("PATCH", f"/admin/variants/{kem_m['id']}", json={"size": "S"})
    assert problem(clash) == (422, "VALIDATION_ERROR")
    taken = await studio.call("PATCH", f"/admin/variants/{kem_m['id']}", json={"sku": "LILY-TOP-0"})
    assert taken.status_code == 200  # seeded SKUs are lower case: another SKU
    taken = await studio.call("PATCH", f"/admin/variants/{kem_s['id']}", json={"sku": "LILY-TOP-0"})
    assert problem(taken) == (409, "SKU_TAKEN")


async def test_prd04_colour_and_size_of_a_variant_with_history_stay(studio: Studio) -> None:
    created = await studio.create()
    stocked = await studio.variant(created["id"], stock=2)

    colour = await studio.call("PATCH", f"/admin/variants/{stocked['id']}", json={"color": "Đen"})
    size = await studio.call("PATCH", f"/admin/variants/{stocked['id']}", json={"size": "L"})
    weight = await studio.call("PATCH", f"/admin/variants/{stocked['id']}", json={"weight_gram": 9})

    assert problem(colour) == (409, "PRODUCT_HAS_ORDERS")
    assert problem(size) == (409, "PRODUCT_HAS_ORDERS")
    assert weight.status_code == 200


async def test_prd04_deleting_variants(studio: Studio) -> None:
    created = await studio.create()
    free = await studio.variant(created["id"])
    stocked = await studio.variant(created["id"], size="S", stock=1)

    await studio.ok("DELETE", f"/admin/variants/{free['id']}", 204)
    refused = await studio.call("DELETE", f"/admin/variants/{stocked['id']}")
    [nora] = (await studio.product(NORA))["variants"]
    last = await studio.call("DELETE", f"/admin/variants/{nora['id']}")

    assert problem(refused) == (409, "PRODUCT_HAS_ORDERS")
    assert problem(last) == (409, "NOT_PUBLISHABLE")
    assert last.json()["missing"] == ["VARIANT", "IMAGE"]
    assert [v["id"] for v in (await studio.product(created["id"]))["variants"]] == [stocked["id"]]


async def test_prd04_a_variant_needs_a_known_product(studio: Studio) -> None:
    response = await studio.call(
        "POST", f"/admin/products/{new_id()}/variants", json={"color": "Kem", "size": "M"}
    )

    assert problem(response) == (404, "NOT_FOUND")


# --------------------------------------------------------------------------- PRD-08 events


async def test_prd08_create_update_hide_and_delete(studio: Studio) -> None:
    created = await studio.create()
    id = created["id"]
    patch = f"/admin/products/{id}"
    await studio.ok("PATCH", patch, json={"name": "Fleur Top 2"})  # UPDATED
    await studio.ok("PATCH", patch, json={"name": "Fleur Top 2"})  # nothing changed
    await studio.ok("PATCH", patch, json={"name_vi": "Áo"})  # UPDATED
    await studio.ok("PATCH", patch, json={"description": "Mới."})  # UPDATED
    await studio.ok("PATCH", patch, json={"material": "Lụa"})  # UPDATED
    await studio.ok("PATCH", patch, json={"category": "quan"})  # UPDATED
    await studio.ok("PATCH", patch, json={"slug": "fleur-2", "ai_generated": True})  # nothing
    await studio.ok("PATCH", patch, json={"size_chart_id": None})  # nothing
    await studio.ok("DELETE", patch, 204)  # DELETED

    assert studio.events.changes() == [
        (id, "CREATED"),
        (id, "UPDATED"),
        (id, "UPDATED"),
        (id, "UPDATED"),
        (id, "UPDATED"),
        (id, "UPDATED"),
        (id, "DELETED"),
    ]
    assert {stream for stream, *_ in studio.events.sent} == {"mirra:events:catalog"}
    assert {type for _, type, *_ in studio.events.sent} == {"product.changed"}


async def test_prd08_events_leave_after_the_commit(studio: Studio) -> None:
    created = await studio.create()
    await studio.ok("PATCH", f"/admin/products/{LILY}", json={"status": "HIDDEN"})
    await studio.ok("DELETE", f"/admin/products/{created['id']}", 204)

    # The status another connection saw when each event went out.
    assert [(change, status) for *_, change, status in studio.events.sent] == [
        ("CREATED", "HIDDEN"),
        ("VISIBILITY", "HIDDEN"),
        ("DELETED", None),
    ]


async def test_prd08_one_event_per_write(studio: Studio) -> None:
    await studio.ok("PATCH", f"/admin/products/{LILY}", json={"status": "HIDDEN", "name": "Lily 2"})
    await studio.ok("PATCH", f"/admin/products/{LILY}", json={"status": "PUBLISHED"})

    assert studio.events.changes() == [(str(LILY), "VISIBILITY"), (str(LILY), "VISIBILITY")]


async def test_prd08_variants_send_only_a_change_of_colours(studio: Studio) -> None:
    created = await studio.create()
    id = created["id"]
    studio.events.clear()
    kem_m = await studio.variant(id)  # new colour: UPDATED
    kem_s = await studio.variant(id, size="S")  # same colour: nothing
    await studio.ok("PATCH", f"/admin/variants/{kem_s['id']}", json={"sku": "X-1"})
    await studio.ok("PATCH", f"/admin/variants/{kem_s['id']}", json={"weight_gram": 99})
    await studio.ok("PATCH", f"/admin/variants/{kem_s['id']}", json={"color_hex": "#123456"})
    await studio.ok("PATCH", f"/admin/variants/{kem_s['id']}", json={"size": "L"})  # nothing
    await studio.ok("PATCH", f"/admin/variants/{kem_s['id']}", json={"color": "Đen"})  # UPDATED
    await studio.ok("DELETE", f"/admin/variants/{kem_m['id']}", 204)  # Kem gone: UPDATED
    other = await studio.variant(id, color="Đen", size="M")  # nothing
    await studio.ok("DELETE", f"/admin/variants/{other['id']}", 204)  # Đen stays: nothing

    assert studio.events.changes() == [(id, "UPDATED"), (id, "UPDATED"), (id, "UPDATED")]


async def test_prd08_photos_and_try_on_send_nothing(studio: Studio) -> None:
    created = await studio.create()
    await studio.variant(created["id"])
    studio.events.clear()
    image = await studio.uploaded(created["id"], color="Kem")
    await studio.ok("PATCH", f"/admin/images/{image['id']}", json={"kind": "FLAT_LAY"})
    await studio.ok("PUT", f"/admin/products/{created['id']}/try-on", json={"enabled": True})
    await studio.ok("PUT", f"/admin/products/{created['id']}/try-on", json={"enabled": False})
    await studio.ok("DELETE", f"/admin/images/{image['id']}", 204)

    assert studio.events.sent == []


async def test_prd08_refusals_send_nothing(studio: Studio) -> None:
    created = await studio.create()
    studio.events.clear()
    refusals = [
        await studio.call("POST", "/admin/products", json={**_body(), "slug": "lily-top"}),
        await studio.call(
            "PATCH", f"/admin/products/{created['id']}", json={"status": "PUBLISHED"}
        ),
        await studio.call("PATCH", f"/admin/products/{LILY}", json={"slug": "x", "name": "Y"}),
        await studio.call("DELETE", f"/admin/variants/{BAG}"),
        await studio.call("PATCH", f"/admin/products/{created['id']}", json={"category": "x"}),
    ]

    assert [r.status_code for r in refusals] == [409, 409, 422, 409, 422]
    assert studio.events.sent == []
    [(name,)] = await studio.shop.sql("SELECT name FROM core.products WHERE id = :id", id=LILY)
    assert name == "Lily Top"  # the whole request was rolled back


def _body() -> dict:
    return {"name": "Fleur Top", "category": "ao-thun-croptop", "description": "Áo."}
