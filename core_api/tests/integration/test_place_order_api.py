"""ORD-06, ORD-07, ORD-08: POST /orders (UC07; B5 5-1; plan C5 rules 3-5, 7; ADR 0025 D4, D6,
D8, D10-D12): placing, idempotency and concurrency."""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from dataclasses import replace
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pytest
from tests.integration.accounts import code
from tests.integration.orders import (
    BAG,
    DEN_S,
    GUEST,
    KEM_M,
    KEM_S,
    NEAR,
    SECRET,
    UNKNOWN,
    Checkout,
)

from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.cart import CartLine
from core_api.domain.orders import Buyer, OrderCodeGenerator, PaymentMethod, PlaceOrderCmd
from core_api.domain.orders import ShippingAddress as Address
from core_api.services.cart import CartService
from core_api.services.orders import OrderService

pytestmark = pytest.mark.integration


def token_of(link: str) -> str:
    return parse_qs(urlsplit(link).query)["token"][0]


# --------------------------------------------------------------------------- ORD-06 placing


async def test_ord06_a_guest_places_a_cod_order(checkout: Checkout) -> None:
    response = await checkout.place([(KEM_S, 2), (DEN_S, 1)])

    assert response.status_code == 201, response.text
    body = response.json()
    order, token = body["order"], body["order_token"]
    today = OrderCodeGenerator.day_of(datetime.now(UTC)).strftime("%y%m%d")
    assert len(order["code"]) == 10 and order["code"].startswith(today)
    assert (order["status"], order["subtotal"], order["shipping_fee"], order["total"]) == (
        "AWAITING_CONFIRMATION",
        900_000,
        0,  # free: 900,000 within 30 km
        900_000,
    )
    assert order["created_at"].endswith("Z") and uuid.UUID(order["id"])
    assert body["payment"] == {  # COD answers the VietQR link fields as null (ADR 0026)
        "method": "COD",
        "status": "UNPAID",
        "amount": 900_000,
        "qr_code": None,
        "checkout_url": None,
        "expires_at": None,
        "account": None,
        "link_error": None,
    }
    assert token and len(token) >= 40

    user_id, guest_email, token_hash, status = await checkout.row(order["code"])
    assert (user_id, guest_email, status) == (None, GUEST, "AWAITING_CONFIRMATION")
    assert token_hash == hashlib.sha256(token.encode()).hexdigest()  # never the token (rule 4)

    items = await checkout.shop.sql(
        "SELECT variant_id, product_name, color, size, unit_price, quantity FROM core.order_items "
        "WHERE order_id = :id ORDER BY unit_price DESC, color",
        id=uuid.UUID(order["id"]),
    )
    assert items == [
        (DEN_S, "Lily Top", "Đen", "S", 300_000, 1),
        (KEM_S, "Lily Top", "Kem", "S", 300_000, 2),
    ]
    assert (await checkout.stock(KEM_S), await checkout.stock(DEN_S)) == (3, 1)
    assert await checkout.ledger(KEM_S) == [(-2, "ORDER_PLACED", uuid.UUID(order["id"]), None)]
    history = await checkout.shop.sql(
        "SELECT status, actor_id, note FROM core.order_status_history WHERE order_id = :id",
        id=uuid.UUID(order["id"]),
    )
    assert history == [("AWAITING_CONFIRMATION", None, None)]
    payments = await checkout.shop.sql(
        "SELECT method, status, amount, txn_id FROM core.payments WHERE order_id = :id",
        id=uuid.UUID(order["id"]),
    )
    assert payments == [("COD", "UNPAID", 900_000, None)]


async def test_ord06_the_guest_gets_a_mail_with_the_tracking_link(checkout: Checkout) -> None:
    body = await checkout.placed([(KEM_S, 1)])

    [mail] = await checkout.mails("ORDER_PLACED")
    assert mail["to"] == GUEST
    params = mail["params"]
    assert (
        params["link"]
        == f"http://localhost:3000/orders/{body['order']['code']}?token={body['order_token']}"
    )
    assert (params["name"], params["code"]) == ("Nguyễn An", body["order"]["code"])
    assert (params["subtotal"], params["shipping_fee"], params["total"]) == (
        300_000,
        18_000,
        318_000,
    )
    assert params["items"] == [
        {"name": "Lily Top", "color": "Kem", "size": "S", "quantity": 1, "unit_price": 300_000}
    ]
    assert params["payment_method"] == "COD"


async def test_ord06_a_customer_orders_from_the_cart_and_the_lines_leave_it(
    checkout: Checkout,
) -> None:
    headers = checkout.headers
    for variant, quantity in ((KEM_S, 2), (BAG, 1)):
        put = await checkout.client.put(
            f"/api/v1/cart/items/{variant}", headers=headers, json={"quantity": quantity}
        )
        assert put.status_code == 200, put.text

    body = await checkout.placed([(KEM_S, 2)], email=None, headers=headers)

    assert body["order_token"] is None  # the link is in the mail (rule 4)
    user_id, guest_email, token_hash, _ = await checkout.row(body["order"]["code"])
    assert (guest_email, token_hash) == (None, None) and user_id is not None
    cart = (await checkout.client.get("/api/v1/cart", headers=headers)).json()
    assert [line["variant_id"] for line in cart["items"]] == [str(BAG)]  # D8
    assert await checkout.ledger(KEM_S) == [
        (-2, "ORDER_PLACED", uuid.UUID(body["order"]["id"]), user_id)
    ]
    [mail] = await checkout.mails("ORDER_PLACED")
    assert mail["to"] == "lan@example.com"
    assert mail["params"]["link"] == f"http://localhost:3000/account/orders/{body['order']['code']}"


async def test_ord06_price_changed_when_the_total_differs(checkout: Checkout) -> None:
    response = await checkout.place([(KEM_S, 1)], total=317_999)

    assert code(response) == (409, "PRICE_CHANGED")
    assert response.json()["total"] == 318_000
    assert await checkout.stock(KEM_S) == 5 and await checkout.mails() == []


async def test_ord06_out_of_stock_names_the_line(checkout: Checkout) -> None:
    response = await checkout.place([(BAG, 1), (KEM_S, 6)])

    assert code(response) == (409, "OUT_OF_STOCK")
    body = response.json()
    assert body["errors"] == [{"field": "lines.1", "message": "only 5 left"}]
    assert body["available"] == 5
    assert (await checkout.stock(BAG), await checkout.stock(KEM_S)) == (10, 5)  # nothing taken
    assert await checkout.ledger(BAG) == []


async def test_ord06_a_sold_out_or_hidden_or_unknown_variant_cannot_be_ordered(
    checkout: Checkout,
) -> None:
    sold_out = await checkout.place([(KEM_M, 1)], total=318_000)  # the price check comes first
    hidden = await checkout.place([(KEM_S, 1), (SECRET, 1)], total=100)
    unknown = await checkout.place([(UNKNOWN, 1)], total=100)

    assert code(sold_out) == (409, "OUT_OF_STOCK")
    assert code(hidden) == (409, "PRODUCT_UNAVAILABLE")
    assert hidden.json()["errors"][0]["field"] == "lines.1"
    assert code(unknown) == (409, "PRODUCT_UNAVAILABLE")


async def test_ord06_an_unknown_ward_is_refused(checkout: Checkout) -> None:
    response = await checkout.place([(KEM_S, 1)], total=318_000, ward="00000")

    assert code(response) == (422, "INVALID_WARD")


async def test_ord06_vietqr_waits_for_the_payment_instead_of_the_shop(checkout: Checkout) -> None:
    """The second "(new)" row of B6 3-3-1; the link itself is PAY-04's business."""
    response = await checkout.place([(KEM_S, 1)], method="VIETQR")

    assert response.status_code == 201, response.text
    assert response.json()["order"]["status"] == "AWAITING_PAYMENT"
    assert await checkout.stock(KEM_S) == 4  # stock is taken at once (B9 D1)


@pytest.mark.parametrize(
    ("options", "field"),
    [
        ({"key": None}, "Idempotency-Key"),  # D12
        ({"key": "not-a-uuid"}, "Idempotency-Key"),
        ({"email": None}, "guest_email"),  # a guest needs one
        ({"raw_lines": [{"variant_id": str(KEM_S), "quantity": 1}] * 2}, "lines"),
        (
            {
                "address": {
                    "receiver_name": "",
                    "receiver_phone": "0912345678",
                    "ward_code": NEAR,
                    "street": "x",
                }
            },
            "address.receiver_name",
        ),
        (
            {
                "address": {
                    "receiver_name": "An",
                    "receiver_phone": "abc",
                    "ward_code": NEAR,
                    "street": "x",
                }
            },
            "address.receiver_phone",
        ),
        ({"payment_method": "CASH"}, "payment_method"),
        ({"expected_total": "318000"}, "expected_total"),
        ({"email": "not-an-email"}, "guest_email"),
    ],
)
async def test_ord06_bad_requests_are_validation_errors(checkout: Checkout, options, field) -> None:
    response = await checkout.place([(KEM_S, 1)], total=318_000, **options)

    assert code(response) == (422, "VALIDATION_ERROR"), response.text
    assert any(field in error["field"] for error in response.json()["errors"]), response.text
    assert await checkout.stock(KEM_S) == 5


async def test_ord06_a_customer_does_not_send_a_guest_email(checkout: Checkout) -> None:
    response = await checkout.place([(KEM_S, 1)], total=318_000, headers=checkout.headers)

    assert code(response) == (422, "VALIDATION_ERROR")
    assert response.json()["errors"][0]["field"] == "guest_email"


async def test_ord06_staff_and_admin_do_not_shop(checkout: Checkout) -> None:
    response = await checkout.place(
        [(KEM_S, 1)], total=318_000, email=None, headers=await checkout.staff()
    )

    assert code(response) == (403, "FORBIDDEN")  # D10


async def test_ord06_a_guest_email_that_has_an_account_is_still_a_guest_order(
    checkout: Checkout,
) -> None:
    body = await checkout.placed([(KEM_S, 1)], email="lan@example.com")

    user_id, guest_email, _, _ = await checkout.row(body["order"]["code"])
    assert (user_id, guest_email, body["order_token"] is not None) == (
        None,
        "lan@example.com",
        True,
    )


# --------------------------------------------------------------------------- ORD-07 idempotency


async def test_ord07_the_same_key_answers_the_same_order(checkout: Checkout) -> None:
    key = str(uuid.uuid4())

    first = await checkout.place([(KEM_S, 1)], key=key)
    again = await checkout.place([(KEM_S, 1)], key=key)

    assert first.status_code == again.status_code == 201
    assert first.json() == again.json()  # the token included: the first answer is kept whole
    assert await checkout.stock(KEM_S) == 4 and len(await checkout.mails()) == 1
    assert await checkout.shop.redis.ttl(f"core:idem:orders:guest:{GUEST}:{key}") > 0


async def test_ord07_another_buyer_with_the_same_key_is_not_served(checkout: Checkout) -> None:
    key = str(uuid.uuid4())

    mine = await checkout.placed([(KEM_S, 1)], key=key)
    theirs = await checkout.placed([(KEM_S, 1)], key=key, email="other@example.com")
    customer = await checkout.placed([(KEM_S, 1)], key=key, email=None, headers=checkout.headers)

    assert len({mine["order"]["code"], theirs["order"]["code"], customer["order"]["code"]}) == 3
    assert await checkout.stock(KEM_S) == 2


async def test_ord07_a_placeholder_left_after_the_commit_answers_the_existing_order(
    checkout: Checkout,
) -> None:
    """The first attempt committed and died before replacing its placeholder (rule 5)."""
    first = await checkout.placed([(KEM_S, 1)])
    key = str(uuid.uuid4())
    await checkout.shop.redis.set(
        f"core:idem:orders:guest:{GUEST}:{key}",
        json.dumps({"pending_code": first["order"]["code"]}),
        ex=600,
    )

    retry = await checkout.place([(KEM_S, 1)], key=key)

    assert retry.status_code == 201, retry.text
    body = retry.json()
    assert body["order"] == first["order"] and body["payment"] == first["payment"]
    assert body["order_token"] is None  # cannot be answered twice: the mail has the link
    assert await checkout.stock(KEM_S) == 4  # placed once
    saved = json.loads(await checkout.shop.redis.get(f"core:idem:orders:guest:{GUEST}:{key}"))
    assert saved == body  # the placeholder is replaced by the answer


async def test_ord07_a_placeholder_of_an_attempt_that_never_committed_places_again(
    checkout: Checkout,
) -> None:
    key = str(uuid.uuid4())
    await checkout.shop.redis.set(
        f"core:idem:orders:guest:{GUEST}:{key}", json.dumps({"pending_code": "2612030000"}), ex=600
    )

    retry = await checkout.place([(KEM_S, 1)], key=key)

    assert retry.status_code == 201, retry.text
    assert retry.json()["order_token"] is not None
    assert await checkout.stock(KEM_S) == 4


class FailingUnitOfWork(SqlAlchemyUnitOfWork):
    """Commits fail until `failures` is used up; the transaction rolls back."""

    failures = 0

    async def commit(self) -> None:
        if FailingUnitOfWork.failures:
            FailingUnitOfWork.failures -= 1
            raise ConnectionError("the database went away at commit")
        await super().commit()


def cmd(lines) -> PlaceOrderCmd:
    return PlaceOrderCmd(
        lines=tuple(CartLine(v, q) for v, q in lines),
        address=Address("Nguyễn An", "0912345678", NEAR, "12 ngõ 5"),
        payment_method=PaymentMethod.COD,
        expected_total=318_000,
        guest_email=GUEST,
    )


async def test_ord07_a_failed_commit_saves_nothing_and_the_retry_places(checkout: Checkout) -> None:
    deps = checkout.shop.app.state.order_service._deps
    service = OrderService(
        replace(deps, uow_factory=lambda: FailingUnitOfWork(checkout.shop.sessionmaker))
    )
    key, buyer = str(uuid.uuid4()), Buyer(None, GUEST)
    FailingUnitOfWork.failures = 1

    with pytest.raises(ConnectionError):
        await service.place(cmd([(KEM_S, 1)]), buyer, key)

    assert await checkout.shop.redis.get(f"core:idem:orders:guest:{GUEST}:{key}") is None
    assert await checkout.stock(KEM_S) == 5 and await checkout.mails() == []  # rolled back
    placed = await service.place(cmd([(KEM_S, 1)]), buyer, key)
    assert placed.order.total == 318_000 and await checkout.stock(KEM_S) == 4
    assert len(await checkout.mails("ORDER_PLACED")) == 1


async def test_ord07_a_merge_saves_its_answer_only_after_its_commit(checkout: Checkout) -> None:
    """D6: a merge whose commit fails leaves no saved answer, so a retry merges."""
    cart: CartService = checkout.shop.app.state.cart_service
    failing = CartService(
        lambda: FailingUnitOfWork(checkout.shop.sessionmaker),
        cart._pricing,
        cart._storage,
        cart._idempotency,
    )
    user_id = (
        await checkout.shop.sql("SELECT id FROM core.users WHERE email = 'lan@example.com'")
    )[0][0]
    user = checkout.shop.app.state.signer.verify_access(
        checkout.headers["Authorization"].removeprefix("Bearer ")
    )
    key = str(uuid.uuid4())
    FailingUnitOfWork.failures = 1

    with pytest.raises(ConnectionError):
        await failing.merge(user, [CartLine(KEM_S, 2)], key)

    assert await checkout.shop.redis.get(f"core:idem:cart-merge:{user_id}:{key}") is None
    merged = await failing.merge(user, [CartLine(KEM_S, 2)], key)
    assert [line.quantity for line in merged.items] == [2]
    assert await checkout.shop.redis.get(f"core:idem:cart-merge:{user_id}:{key}") is not None


# --------------------------------------------------------------------------- ORD-08 concurrency


async def test_ord08_twenty_buyers_for_the_last_five_units(checkout: Checkout) -> None:
    responses = await asyncio.gather(
        *(checkout.place([(KEM_S, 1)], total=318_000, email=f"g{n}@example.com") for n in range(20))
    )

    statuses = sorted(r.status_code for r in responses)
    assert statuses == [201] * 5 + [409] * 15, [r.text for r in responses if r.status_code >= 500]
    assert {r.json()["code"] for r in responses if r.status_code == 409} == {"OUT_OF_STOCK"}
    assert await checkout.stock(KEM_S) == 0
    ledger = await checkout.ledger(KEM_S)
    assert len(ledger) == 5 and sum(row[0] for row in ledger) == -5
    codes = {r.json()["order"]["code"] for r in responses if r.status_code == 201}
    assert len(codes) == 5
    assert len(await checkout.mails("ORDER_PLACED")) == 5


async def test_ord08_two_buyers_on_two_variants_in_opposite_order_never_deadlock(
    checkout: Checkout,
) -> None:
    """Rows are locked in id order (B6 7-2), whatever the order of the lines."""
    total = 300_000 + 500_000  # free shipping
    pairs = [
        checkout.place([(KEM_S, 1), (BAG, 1)], total=total, email=f"a{n}@example.com")
        for n in range(2)
    ] + [
        checkout.place([(BAG, 1), (KEM_S, 1)], total=total, email=f"b{n}@example.com")
        for n in range(2)
    ]

    responses = await asyncio.gather(*pairs)

    assert [r.status_code for r in responses] == [201] * 4, [r.text for r in responses]
    assert (await checkout.stock(KEM_S), await checkout.stock(BAG)) == (1, 6)


async def test_ord08_a_repeated_key_in_flight_places_once(checkout: Checkout) -> None:
    key = str(uuid.uuid4())

    responses = await asyncio.gather(
        *(checkout.place([(KEM_S, 1)], total=318_000, key=key) for _ in range(5))
    )

    assert [r.status_code for r in responses] == [201] * 5
    assert len({r.json()["order"]["code"] for r in responses}) == 1
    assert await checkout.stock(KEM_S) == 4


async def test_ord08_the_losers_of_a_race_learn_what_is_left(checkout: Checkout) -> None:
    """Six buyers want the last two units each: one wins, the others see OUT_OF_STOCK with
    the stock that remains, never a 500."""
    responses = await asyncio.gather(
        *(checkout.place([(DEN_S, 2)], total=600_000, email=f"d{n}@example.com") for n in range(6))
    )

    assert sorted(r.status_code for r in responses) == [201] + [409] * 5, [
        r.text for r in responses
    ]
    refused = [r.json() for r in responses if r.status_code == 409]
    assert {r["code"] for r in refused} == {"OUT_OF_STOCK"}
    assert {r["available"] for r in refused} == {0}
    assert await checkout.stock(DEN_S) == 0
