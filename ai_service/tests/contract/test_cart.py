"""CON-07..CON-12: the customer's cart (B5 3-2; plan c4 sections 2, 3 and 7; ADR 0021).

The real core holds the fixture users and their carts (scripts/contract_core.py). Cases change
carts on it, so every case puts the fixture carts back when it ends, whatever happened.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import pytest

from ai_service.adapters.core_api import CoreApiClient
from ai_service.agent.state import AgentContext
from ai_service.agent.tools.base import ToolRuntime
from ai_service.agent.tools.writes import AddToCartArgs, AddToCartTool
from ai_service.core.errors import AppError
from ai_service.domain.roles import Role
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_store import FakeStore
from tests.catalog_data import user_id, variant_id
from tests.contract import comparable
from tests.contract.conftest import SignIn

pytestmark = pytest.mark.contract

CUSTOMERS = ("cus_lan", "cus_mai", "cus_new")
EMPTY = {"items": [], "subtotal": 0}
GRACE_S = variant_id("grace-top", "Trắng", "S")  # in cus_lan's cart, 1; stock 11
SKIRT_S = variant_id("daisy-skirt", "Kem hoa nhí", "S")  # in cus_mai's cart, 10
ON_SALE = variant_id("daisy-top", "Kem hoa nhí", "M")  # stock 19
HIDDEN = variant_id("ingrid-blazer", "Kem", "M")  # in stock: hidden is the only reason
SOLD_OUT = variant_id("fleur-top", "Kem", "L")


def item(variant: str) -> str:
    return f"/cart/items/{variant}"


async def cart_of(core: CoreApiClient, token: str) -> dict[str, Any]:
    return await core.request("GET", "/cart", token)


async def put(
    core: CoreApiClient, token: str | None, variant: str, quantity: int
) -> dict[str, Any]:
    return await core.request("PUT", item(variant), token, {"quantity": quantity})


async def refused(call) -> str:
    with pytest.raises(AppError) as caught:
        await call
    return caught.value.code


@pytest.fixture(autouse=True)
async def fixture_carts(core: CoreApiClient, sign_in: SignIn) -> AsyncIterator[None]:
    """Puts back the fixture carts the next case on the real core expects."""
    yield
    carts = FakeStore().carts
    for key in CUSTOMERS:
        token = await sign_in(key)
        wanted = {line["variant_id"]: line["quantity"] for line in carts.get(user_id(key), [])}
        for line in (await cart_of(core, token))["items"]:
            if line["variant_id"] not in wanted:
                await core.request("DELETE", item(line["variant_id"]), token)
        for variant, quantity in wanted.items():
            await put(core, token, variant, quantity)


async def same_as_reference(
    core: CoreApiClient, sign_in: SignIn, reference: FakeCoreApiClient, key: str
) -> None:
    answer = await cart_of(core, await sign_in(key))
    expected = await cart_of(reference, reference.token_for(key))
    assert comparable.cart(answer) == comparable.cart(expected)


# --------------------------------------------------------------------------- CON-07


@pytest.mark.parametrize("key", ["cus_lan", "cus_mai"])
async def test_con07_the_fixture_carts(core, sign_in, reference, key) -> None:
    await same_as_reference(core, sign_in, reference, key)


async def test_con07_the_line_fields(core, sign_in) -> None:
    [line] = (await cart_of(core, await sign_in("cus_lan")))["items"]

    assert (line["variant_id"], line["quantity"], line["unit_price"]) == (GRACE_S, 1, 370_000)
    assert (line["in_stock"], line["available"], line["purchasable"]) == (True, None, True)


async def test_con07_a_new_customer_has_an_empty_cart(core, sign_in) -> None:
    assert await cart_of(core, await sign_in("cus_new")) == EMPTY


async def test_con07_a_promotion_prices_the_line(core, sign_in, reference) -> None:
    answer = await put(core, await sign_in("cus_new"), ON_SALE, 2)
    expected = await put(reference, reference.token_for("cus_new"), ON_SALE, 2)

    assert comparable.cart(answer) == comparable.cart(expected)
    [line] = answer["items"]
    product = reference.store.slugs["daisy-top"]
    assert (line["unit_price"], line["original_price"]) == (product["sale_price"], product["price"])
    assert answer["subtotal"] == 2 * product["sale_price"]


# --------------------------------------------------------------------------- CON-08


async def test_con08_put_sets_and_answers_the_cart(core, sign_in, reference) -> None:
    token = await sign_in("cus_new")

    first = await put(core, token, GRACE_S, 1)
    answer = await put(core, token, GRACE_S, 3)

    assert [i["quantity"] for i in first["items"]] == [1]
    assert [(i["variant_id"], i["quantity"]) for i in answer["items"]] == [(GRACE_S, 3)]
    assert answer == await cart_of(core, token)
    assert answer["subtotal"] == 3 * 370_000
    await same_as_reference(core, sign_in, reference, "cus_lan")  # another customer's: unchanged


# --------------------------------------------------------------------------- CON-09


@pytest.mark.parametrize(
    ("variant", "quantity", "code"),
    [
        (GRACE_S, 0, "VALIDATION_ERROR"),
        (GRACE_S, 11, "VALIDATION_ERROR"),  # B7 4-6: PUT refuses above 10, it does not cap
        (str(uuid4()), 1, "NOT_FOUND"),
        (HIDDEN, 1, "PRODUCT_UNAVAILABLE"),
        (SOLD_OUT, 1, "OUT_OF_STOCK"),
    ],
)
async def test_con09_put_refusals(core, sign_in, variant, quantity, code) -> None:
    token = await sign_in("cus_new")

    assert await refused(put(core, token, variant, quantity)) == code
    assert await cart_of(core, token) == EMPTY


# --------------------------------------------------------------------------- CON-10


async def test_con10_no_token_is_unauthenticated(core) -> None:
    assert await refused(core.request("GET", "/cart", None)) == "UNAUTHENTICATED"
    assert await refused(put(core, None, GRACE_S, 1)) == "UNAUTHENTICATED"


@pytest.mark.parametrize("key", ["staff_hoa", "admin_minh"])
async def test_con10_staff_and_admin_have_no_cart(core, sign_in, key) -> None:
    token = await sign_in(key)

    assert await refused(cart_of(core, token)) == "FORBIDDEN"
    assert await refused(put(core, token, GRACE_S, 1)) == "FORBIDDEN"


# --------------------------------------------------------------------------- CON-11


async def test_con11_delete_removes_and_answers_the_cart(core, sign_in) -> None:
    token = await sign_in("cus_new")
    await put(core, token, GRACE_S, 2)

    assert await core.request("DELETE", item(GRACE_S), token) == EMPTY
    assert await core.request("DELETE", item(GRACE_S), token) == EMPTY  # absent: still the cart


async def test_con11_deleting_an_absent_line_keeps_the_others(core, sign_in, reference) -> None:
    answer = await core.request("DELETE", item(SOLD_OUT), await sign_in("cus_lan"))

    expected = await cart_of(reference, reference.token_for("cus_lan"))
    assert comparable.cart(answer) == comparable.cart(expected)


# --------------------------------------------------------------------------- CON-12


def runtime(token: str) -> ToolRuntime:
    context = AgentContext(
        conversation_id=uuid4(),
        role=Role.CUSTOMER,
        user_id=uuid4(),
        guest_session_id=None,
        access_token=token,
        trace_id="contract",
    )
    return ToolRuntime(context)


async def test_con12_add_to_cart_reads_then_sets_the_sum(core, sign_in) -> None:
    token = await sign_in("cus_lan")  # 1 Grace Top S already
    args = AddToCartArgs(slug="grace-top", color="Trắng", size="S", quantity=2)

    result = await AddToCartTool(core).run(args, runtime(token))

    assert "Trong giỏ hiện có 3 chiếc" in result.content
    [line] = (await cart_of(core, token))["items"]
    assert (line["variant_id"], line["quantity"]) == (GRACE_S, 3)


async def test_con12_a_line_at_10_cannot_take_one_more(core, sign_in, reference) -> None:
    token = await sign_in("cus_mai")
    args = AddToCartArgs(slug="daisy-skirt", color="Kem hoa nhí", size="S", quantity=1)

    with pytest.raises(AppError) as caught:
        await AddToCartTool(core).run(args, runtime(token))

    assert caught.value.code == "VALIDATION_ERROR"
    lines = (await cart_of(core, token))["items"]
    assert [(i["variant_id"], i["quantity"]) for i in lines] == [(SKIRT_S, 10)]
    await same_as_reference(core, sign_in, reference, "cus_mai")
