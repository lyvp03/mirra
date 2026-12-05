"""CON-21, CON-22: the categories the draft service reads, and a product's life through core's
admin routes as the index and the try-on pipeline see it (plan c8 sections 2 and 7, ADR 0028).

CON-21 writes through routes the fake core does not model (plan c8 section 6: no tool calls
them), so it runs on the real core only and is skipped on the fake half, with that reason.
"""

from __future__ import annotations

import os
from typing import Any
from uuid import uuid4

import httpx
import pytest

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.core_http import PUBLIC_PREFIX
from ai_service.core.errors import AppError
from ai_service.eval.fake_core_api import FakeCoreApiClient
from tests.contract.conftest import SignIn
from tests.contract.targets import KEY_VAR, URL_VAR
from tests.images import picture

pytestmark = pytest.mark.contract

CATEGORY = "dam-vay-lien"  # seeded (ADR 0003), slot ONE_PIECE
FAKE_ONLY_REASON = (
    "CON-21 writes through the admin product routes, which the fake core does not model "
    "(plan c8 section 6); it runs on the real core only"
)
DOCUMENTS = "/internal/v1/index-documents/PRODUCT"
VARIANTS = "/internal/v1/variants"


# --------------------------------------------------------------------------- CON-22


async def test_con22_categories_carry_slug_name_and_slot(core, reference) -> None:
    """What ProductDraftService lists for the model (slug: name) and the fake's slot rules."""
    answer = await core.request("GET", "/categories", None)
    expected = await reference.request("GET", "/categories", None)

    assert answer == expected
    assert answer["items"] and all({"slug", "name", "slot"} <= set(c) for c in answer["items"])
    assert all(
        isinstance(c["slug"], str) and isinstance(c["name"], str) and c["slug"] and c["name"]
        for c in answer["items"]
    )
    assert {c["slot"] for c in answer["items"]} <= {
        "TOP", "BOTTOM", "ONE_PIECE", "OTHER", "ACCESSORY",
    }  # fmt: skip
    assert CATEGORY in {c["slug"] for c in answer["items"]}


# --------------------------------------------------------------------------- CON-21


async def refused(call) -> str:
    with pytest.raises(AppError) as caught:
        await call
    return caught.value.code


async def upload_photo(token: str, product_id: str, color: str) -> dict[str, Any]:
    """POST /admin/products/{id}/images is multipart, which CoreApiClient.request does not carry:
    the one direct HTTP call of the contract tests (plan c8 section 2: `file`, `kind`, `color`)."""
    headers = {"Authorization": f"Bearer {token}", "X-Service-Key": os.environ[KEY_VAR]}
    async with httpx.AsyncClient(base_url=os.environ[URL_VAR], timeout=30) as client:
        response = await client.post(
            f"{PUBLIC_PREFIX}/admin/products/{product_id}/images",
            headers=headers,
            files={"file": ("photo.png", picture(kind="PNG", size=(720, 900)), "image/png")},
            data={"kind": "FLAT_LAY", "color": color},
        )
    assert response.status_code == 201, response.text
    return response.json()


async def test_con21_a_product_from_draft_to_index_to_deletion(
    core: CoreApiClient, sign_in: SignIn
) -> None:
    if isinstance(core, FakeCoreApiClient):
        pytest.skip(FAKE_ONLY_REASON)
    staff, admin = await sign_in("staff_hoa"), await sign_in("admin_minh")
    suffix = uuid4().hex[:6]
    name, name_vi = f"Contract Dress {suffix}", f"Đầm Hợp Đồng {suffix}"
    body = {
        "name": name,
        "name_vi": name_vi,
        "category": CATEGORY,
        "description": "Đầm thử hợp đồng, dáng chữ A, dùng trong kiểm thử rồi xoá.",
        "material": "Lụa",
        "ai_generated": True,
    }
    product = await core.request("POST", "/admin/products", staff, body)
    product_id = product["id"]
    try:
        assert (product["status"], product["price"], product["name_vi"]) == (
            "HIDDEN",
            None,
            name_vi,
        )
        assert product["slug"].startswith("contract-dress-") and product["ai_generated"] is True

        # Stock 0: an initial stock is a ledger row (plan c8 rule 8), and a product with ledger
        # rows can never be deleted (D5), which this case ends with.
        variant = await core.request(
            "POST",
            f"/admin/products/{product_id}/variants",
            staff,
            {"color": "Hồng", "color_hex": "#f4c2c2", "size": "M", "stock": 0},
        )
        assert (variant["color"], variant["size"], variant["stock"]) == ("Hồng", "M", 0)
        assert variant["has_history"] is False
        assert variant["sku"]
        photo = await upload_photo(staff, product_id, "Hồng")
        assert (photo["kind"], photo["color"]) == ("FLAT_LAY", "Hồng") and photo["url"]

        # Not yet published: the index says invisible, the variant says unpublished.
        document = await core.internal(f"{DOCUMENTS}/{product_id}", {})
        assert (document["visible"], document["name"], document["name_vi"]) == (
            False,
            name,
            name_vi,
        )

        priced = await core.request(
            "PUT", f"/admin/products/{product_id}/price", admin, {"price": 790_000, "publish": True}
        )
        assert (priced["status"], priced["price"]) == ("PUBLISHED", 790_000)
        assert priced["publish_missing"] == []

        document = await core.internal(f"{DOCUMENTS}/{product_id}", {})
        assert document["visible"] is True
        assert (document["name"], document["name_vi"], document["material"]) == (
            name,
            name_vi,
            "Lụa",
        )
        assert document["colors"] == ["Hồng"] and document["source_type"] == "PRODUCT"
        [info] = (await core.internal(VARIANTS, {"ids": variant["id"]}))["items"]
        assert (info["published"], info["try_on_enabled"]) == (True, False)
        assert info["tryon_image_url"] and info["tryon_image_url"].endswith(".webp")  # FLAT_LAY
        assert (info["effective_price"], info["in_stock"]) == (790_000, False)
        page = await core.request("GET", f"/products/{product['slug']}", None)
        assert page["id"] == product_id and page["price"] == 790_000

        enabled = await core.request(
            "PUT", f"/admin/products/{product_id}/try-on", staff, {"enabled": True}
        )
        assert enabled["try_on_enabled"] is True
        [info] = (await core.internal(VARIANTS, {"ids": variant["id"]}))["items"]
        assert info["try_on_enabled"] is True

        hidden = await core.request(
            "PATCH", f"/admin/products/{product_id}", staff, {"status": "HIDDEN"}
        )
        assert hidden["status"] == "HIDDEN"
        document = await core.internal(f"{DOCUMENTS}/{product_id}", {})
        assert document["visible"] is False
        [info] = (await core.internal(VARIANTS, {"ids": variant["id"]}))["items"]
        assert info["published"] is False
        assert (
            await refused(core.request("GET", f"/products/{product['slug']}", None)) == "NOT_FOUND"
        )
    finally:
        await core.request("DELETE", f"/admin/products/{product_id}", staff)

    assert await refused(core.request("GET", f"/admin/products/{product_id}", staff)) == "NOT_FOUND"
    with pytest.raises(AppError) as caught:
        await core.internal(f"{DOCUMENTS}/{product_id}", {})
    assert caught.value.code == "NOT_FOUND"
    assert (await core.internal(VARIANTS, {"ids": variant["id"]}))["items"] == []


async def test_con21_roles_on_the_admin_product_routes(
    core: CoreApiClient, sign_in: SignIn
) -> None:
    if isinstance(core, FakeCoreApiClient):
        pytest.skip(FAKE_ONLY_REASON)
    body = {"name": "Nope", "category": CATEGORY, "description": "x"}

    assert await refused(core.request("POST", "/admin/products", None, body)) == "UNAUTHENTICATED"
    customer = await sign_in("cus_lan")
    assert await refused(core.request("POST", "/admin/products", customer, body)) == "FORBIDDEN"
    assert await refused(core.request("GET", "/admin/products", customer)) == "FORBIDDEN"
