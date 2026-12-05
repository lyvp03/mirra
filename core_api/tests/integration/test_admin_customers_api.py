"""ADM-03: /admin/customers (B5 3-4; UC24; plan C9 rule 2, D1, D9): the search with each
customer's orders, the detail, locking and unlocking, who may do what."""

from __future__ import annotations

import logging
import uuid

import pytest
from tests.integration.accounts import code
from tests.integration.orders import API, BAG, KEM_S, Checkout

pytestmark = pytest.mark.integration

CUSTOMERS = f"{API}/admin/customers"


async def ok(response, status: int = 200) -> dict:
    assert response.status_code == status, response.text
    return response.json()


async def user_id(checkout: Checkout, email: str) -> str:
    [(found,)] = await checkout.shop.sql("SELECT id FROM core.users WHERE email = :e", e=email)
    return str(found)


async def test_adm03_customers_with_their_orders_newest_first(checkout: Checkout) -> None:
    lan = checkout.headers
    first = await checkout.placed([(KEM_S, 1)], email=None, headers=lan)
    second = await checkout.placed([(BAG, 1)], email=None, headers=lan)
    await checkout.placed([(KEM_S, 1)], email=None, headers=lan)
    await checkout.set_status(first["order"]["code"], "DELIVERED")
    await checkout.set_status(second["order"]["code"], "DELIVERED")
    await checkout.other_customer("mai@example.com")
    await checkout.shop.sql(
        "UPDATE core.users SET created_at = created_at - interval '1 day', phone = '0987654321' "
        "WHERE email = 'lan@example.com'"
    )
    staff = await checkout.staff()

    page = await ok(await checkout.client.get(CUSTOMERS, headers=staff))

    assert [r["email"] for r in page["items"]] == ["mai@example.com", "lan@example.com"]
    assert (page["page"], page["page_size"], page["total"]) == (1, 20, 2)  # no staff, no admin
    lan_row = page["items"][1]
    assert lan_row == {
        "id": await user_id(checkout, "lan@example.com"),
        "email": "lan@example.com",
        "full_name": "Nguyễn Lan",
        "phone": "0987654321",
        "status": "ACTIVE",
        "locked_reason": None,
        "email_verified": False,
        "created_at": lan_row["created_at"],
        "order_count": 3,
        "total_spent": first["order"]["total"] + second["order"]["total"],  # delivered only
        "last_order_at": lan_row["last_order_at"],
    }
    assert lan_row["last_order_at"].endswith("Z")
    assert page["items"][0]["order_count"] == 0 and page["items"][0]["last_order_at"] is None


async def test_adm03_search_by_name_email_phone_and_status(checkout: Checkout) -> None:
    await checkout.other_customer("mai@example.com")
    await checkout.shop.sql("UPDATE core.users SET phone = '0912000111' WHERE email LIKE 'lan%'")
    await checkout.shop.sql(
        "UPDATE core.users SET full_name = 'Nguyễn Mai' WHERE email LIKE 'mai%'"
    )
    staff = await checkout.staff()

    async def emails(**params) -> list[str]:
        page = await ok(await checkout.client.get(CUSTOMERS, headers=staff, params=params))
        return sorted(r["email"] for r in page["items"])

    assert await emails(q="lan") == ["lan@example.com"]  # name and e-mail
    assert await emails(q="MAI@") == ["mai@example.com"]
    assert await emails(q="nguyễn") == ["lan@example.com", "mai@example.com"]
    assert await emails(q="0912") == ["lan@example.com"]  # the start of the phone
    assert await emails(q="000111") == []  # not the middle of it
    assert await emails(q="%") == []  # wildcards are literal
    assert await emails(status="LOCKED") == []
    assert await emails(status="ACTIVE") == ["lan@example.com", "mai@example.com"]
    for params in ({"status": "INVITED"}, {"q": "x" * 101}, {"page_size": 101}):
        response = await checkout.client.get(CUSTOMERS, headers=staff, params=params)
        assert code(response) == (422, "VALIDATION_ERROR")


async def test_adm03_the_detail_has_orders_by_status_and_the_last_ten(checkout: Checkout) -> None:
    lan = checkout.headers
    await checkout.shop.sql("UPDATE core.product_variants SET stock = 50 WHERE id = :v", v=BAG)
    placed = [await checkout.placed([(BAG, 1)], email=None, headers=lan) for _ in range(11)]
    await checkout.set_status(placed[0]["order"]["code"], "CANCELLED")
    for n, order in enumerate(placed):  # distinct times, whatever the database clock does
        await checkout.shop.sql(
            f"UPDATE core.orders SET created_at = now() - interval '{20 - n} minutes' "
            "WHERE code = :c",
            c=order["order"]["code"],
        )
    staff = await checkout.staff()
    lan_id = await user_id(checkout, "lan@example.com")

    detail = await ok(await checkout.client.get(f"{CUSTOMERS}/{lan_id}", headers=staff))

    assert detail["order_count"] == 11 and detail["total_spent"] == 0
    assert detail["orders_by_status"] == {"AWAITING_CONFIRMATION": 10, "CANCELLED": 1}
    assert [o["code"] for o in detail["recent_orders"]] == [
        p["order"]["code"] for p in reversed(placed[1:])
    ]
    assert detail["recent_orders"][0] == {
        "id": placed[-1]["order"]["id"],
        "code": placed[-1]["order"]["code"],
        "status": "AWAITING_CONFIRMATION",
        "total": placed[-1]["order"]["total"],
        "created_at": detail["recent_orders"][0]["created_at"],
    }
    for other in (await user_id(checkout, "staff@example.com"), str(uuid.uuid4())):
        response = await checkout.client.get(f"{CUSTOMERS}/{other}", headers=staff)
        assert code(response) == (404, "NOT_FOUND")


async def test_adm03_an_admin_locks_and_unlocks_a_customer(checkout: Checkout, caplog) -> None:
    caplog.set_level(logging.INFO, logger="core_api.services.account_admin")
    shop = checkout.shop
    placed = await checkout.placed([(KEM_S, 1)], email=None, headers=checkout.headers)
    _, refresh = await shop.session()
    await shop.client.post(f"{API}/auth/password/forgot", json={"email": "lan@example.com"})
    admin = await checkout.admin()
    lan_id = await user_id(checkout, "lan@example.com")
    path = f"{CUSTOMERS}/{lan_id}"

    locked = await ok(
        await shop.client.post(f"{path}/lock", json={"reason": " Gian lận "}, headers=admin)
    )
    again = await ok(
        await shop.client.post(f"{path}/lock", json={"reason": "Gian lận"}, headers=admin)
    )

    assert (locked["status"], locked["locked_reason"]) == ("LOCKED", "Gian lận")
    assert locked["order_count"] == 1 and again == locked  # idempotent
    assert code(await shop.login()) == (403, "ACCOUNT_LOCKED")
    assert code(await shop.refresh(refresh)) == (401, "UNAUTHENTICATED")  # sessions ended
    live = await shop.sql(
        "SELECT count(*) FROM core.auth_tokens WHERE user_id = :u AND kind <> 'VERIFY_EMAIL' "
        "AND used_at IS NULL AND expires_at > now()",
        u=lan_id,
    )
    assert live == [(0,)]  # refresh tokens and password links revoked
    assert await checkout.status(placed["order"]["code"]) == "AWAITING_CONFIRMATION"
    assert '"action": "customer.lock"' in caplog.text

    unlocked = await ok(await shop.client.post(f"{path}/unlock", json={}, headers=admin))
    assert (unlocked["status"], unlocked["locked_reason"]) == ("ACTIVE", None)
    assert (await shop.login()).status_code == 200
    assert (await shop.client.post(f"{path}/unlock", headers=admin)).status_code == 200


async def test_adm03_who_may_read_and_lock_customers(checkout: Checkout) -> None:
    shop = checkout.shop
    staff = await checkout.staff()
    admin = await checkout.admin()
    lan_id = await user_id(checkout, "lan@example.com")
    path = f"{CUSTOMERS}/{lan_id}"
    reason = {"reason": "Spam"}

    assert code(await shop.client.get(CUSTOMERS, headers=checkout.headers)) == (403, "FORBIDDEN")
    assert code(await shop.client.get(CUSTOMERS)) == (401, "UNAUTHENTICATED")
    assert (await shop.client.get(CUSTOMERS, headers=admin)).status_code == 200
    assert code(await shop.client.post(f"{path}/lock", json=reason, headers=staff)) == (
        403,
        "FORBIDDEN",
    )  # D1: Staff read, Admin locks
    assert code(await shop.client.post(f"{path}/unlock", json={}, headers=staff)) == (
        403,
        "FORBIDDEN",
    )
    staff_id = await user_id(checkout, "staff@example.com")
    staff_lock = await shop.client.post(f"{CUSTOMERS}/{staff_id}/lock", json=reason, headers=admin)
    assert code(staff_lock) == (404, "NOT_FOUND")  # staff are managed in /admin/staff
    for body in ({}, {"reason": ""}, {"reason": "x" * 256}, {"reason": "a", "note": "b"}):
        response = await shop.client.post(f"{path}/lock", json=body, headers=admin)
        assert code(response) == (422, "VALIDATION_ERROR")
    response = await shop.client.post(f"{path}/unlock", json={"reason": "a"}, headers=admin)
    assert code(response) == (422, "VALIDATION_ERROR")
