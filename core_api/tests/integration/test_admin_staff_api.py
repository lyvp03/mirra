"""ADM-04: /admin/staff (B5 3-4; UC25; plan C9 rules 3, 4, D3-D8): invitations by e-mail and the
`/set-password` link, resending, changes of name, phone and role, locks and unlocks, the SELF
and LAST_ADMIN refusals, also when two Admins lock each other at once."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from tests.integration.accounts import AUTH, PASSWORD, Shop, code

pytestmark = pytest.mark.integration

STAFF = "/api/v1/admin/staff"


async def make(shop: Shop, email: str, role: str) -> dict[str, str]:
    """A signed-in account of this role."""
    await shop.register(email=email)
    await shop.sql("UPDATE core.users SET role = :r WHERE email = :e", r=role, e=email)
    headers, _ = await shop.session(email)
    return headers


async def admin(shop: Shop) -> dict[str, str]:
    return await make(shop, "boss@example.com", "ADMIN")


async def user_id(shop: Shop, email: str) -> str:
    [(found,)] = await shop.sql("SELECT id FROM core.users WHERE email = :e", e=email)
    return str(found)


async def ok(response, status: int = 200) -> dict:
    assert response.status_code == status, response.text
    return response.json() if response.content else {}


async def invite(shop: Shop, headers, email: str = "an@example.com", **body):
    body = {"email": email, "full_name": "Trần An", "role": "STAFF"} | body
    return await shop.client.post(STAFF, json=body, headers=headers)


async def invitations(shop: Shop, to: str) -> list[str]:
    """The tokens of the STAFF_INVITE mails sent to `to`, oldest first."""
    found = []
    for mail in await shop.mails():
        if mail["template"] == "STAFF_INVITE" and mail["to"] == to:
            link = urlsplit(mail["params"]["link"])
            assert link.path == "/set-password"
            found.append(parse_qs(link.query)["token"][0])
    return found


async def set_password(shop: Shop, token: str):
    return await shop.client.post(
        f"{AUTH}/password/set", json={"token": token, "password": PASSWORD}
    )


async def test_adm04_an_invited_member_sets_a_password_and_signs_in(shop: Shop, caplog) -> None:
    caplog.set_level(logging.INFO, logger="core_api.services.account_admin")
    boss = await admin(shop)

    row = await ok(await invite(shop, boss, " An@Example.com ", phone="0912345678"), 201)

    expires = datetime.fromisoformat(row["invitation"]["expires_at"])
    assert row == {
        "id": row["id"],
        "email": "an@example.com",
        "full_name": "Trần An",
        "phone": "0912345678",
        "role": "STAFF",
        "status": "INVITED",
        "locked_reason": None,
        "created_at": row["created_at"],
        "is_self": False,
        "invitation": {"expires_at": row["invitation"]["expires_at"], "expired": False},
    }
    assert abs(expires - datetime.now(UTC) - timedelta(hours=24)) < timedelta(minutes=1)
    [mail] = [m for m in await shop.mails() if m["template"] == "STAFF_INVITE"]
    assert (mail["params"]["name"], mail["params"]["email"]) == ("Trần An", "an@example.com")
    assert code(await shop.login("an@example.com")) == (401, "INVALID_CREDENTIALS")
    [token] = await invitations(shop, "an@example.com")
    assert (await set_password(shop, token)).status_code == 204
    assert (await shop.login("an@example.com")).status_code == 200
    listed = await ok(await shop.client.get(STAFF, headers=boss))
    rows = {r["email"]: r for r in listed["items"]}
    assert (rows["an@example.com"]["status"], rows["an@example.com"]["invitation"]) == (
        "ACTIVE",
        None,
    )
    assert rows["boss@example.com"]["is_self"] is True
    assert "lan@example.com" not in rows  # customers are not staff
    assert '"action": "staff.invite"' in caplog.text


async def test_adm04_an_invitation_needs_an_unused_email_and_a_staff_role(shop: Shop) -> None:
    await shop.register()  # a customer: lan@example.com
    boss = await admin(shop)
    await ok(await invite(shop, boss, role="ADMIN"), 201)

    assert code(await invite(shop, boss, "lan@example.com")) == (409, "EMAIL_TAKEN")  # D6
    assert code(await invite(shop, boss, "AN@example.com")) == (409, "EMAIL_TAKEN")
    for body in (
        {"role": "CUSTOMER"},
        {"full_name": ""},
        {"full_name": "x" * 101},
        {"phone": "12"},
        {"password": "x"},
    ):
        assert code(await invite(shop, boss, "new@example.com", **body)) == (
            422,
            "VALIDATION_ERROR",
        )
    assert code(await invite(shop, boss, "not-an-email")) == (422, "VALIDATION_ERROR")


async def test_adm04_two_invitations_of_one_email_at_once_make_one_account(shop: Shop) -> None:
    boss = await admin(shop)

    first, second = await asyncio.gather(invite(shop, boss), invite(shop, boss))

    assert sorted([first.status_code, second.status_code]) == [201, 409]
    assert await shop.sql("SELECT count(*) FROM core.users WHERE email = 'an@example.com'") == [
        (1,)
    ]


async def test_adm04_resending_replaces_the_link(shop: Shop) -> None:
    boss = await admin(shop)
    row = await ok(await invite(shop, boss), 201)

    await ok(await shop.client.post(f"{STAFF}/{row['id']}/invitation", headers=boss), 202)

    old, new = await invitations(shop, "an@example.com")
    assert code(await set_password(shop, old)) == (400, "TOKEN_INVALID_OR_EXPIRED")
    assert (await set_password(shop, new)).status_code == 204
    again = await shop.client.post(f"{STAFF}/{row['id']}/invitation", headers=boss)
    assert code(again) == (422, "VALIDATION_ERROR")
    assert again.json()["reason"] == "NOT_INVITED"


async def test_adm04_changing_name_phone_and_role(shop: Shop) -> None:
    boss = await admin(shop)
    await make(shop, "staff@example.com", "STAFF")
    _, refresh = await shop.session("staff@example.com")
    staff_id = await user_id(shop, "staff@example.com")
    path = f"{STAFF}/{staff_id}"

    named = await ok(
        await shop.client.patch(
            path, json={"full_name": "Lê Bình", "phone": "0987654321"}, headers=boss
        )
    )
    promoted = await ok(await shop.client.patch(path, json={"role": "ADMIN"}, headers=boss))
    cleared = await ok(await shop.client.patch(path, json={"phone": None}, headers=boss))

    assert (named["full_name"], named["phone"], named["role"]) == ("Lê Bình", "0987654321", "STAFF")
    assert promoted["role"] == "ADMIN"
    assert cleared["phone"] is None and cleared["full_name"] == "Lê Bình"
    assert code(await shop.refresh(refresh)) == (401, "UNAUTHENTICATED")  # D8
    for body in ({"email": "x@example.com"}, {"full_name": None}, {"role": None}, {"role": "X"}):
        assert code(await shop.client.patch(path, json=body, headers=boss)) == (
            422,
            "VALIDATION_ERROR",
        )


async def test_adm04_no_one_changes_their_own_role_or_lock(shop: Shop) -> None:
    boss = await admin(shop)
    path = f"{STAFF}/{await user_id(shop, 'boss@example.com')}"

    demoted = await shop.client.patch(path, json={"role": "STAFF"}, headers=boss)
    locked = await shop.client.post(f"{path}/lock", json={}, headers=boss)
    renamed = await shop.client.patch(path, json={"full_name": "Sếp"}, headers=boss)

    for response in (demoted, locked):
        assert code(response) == (422, "VALIDATION_ERROR")
        assert response.json()["reason"] == "SELF"
    assert renamed.status_code == 200  # the own name may change
    assert await shop.sql(
        "SELECT role, status FROM core.users WHERE email = 'boss@example.com'"
    ) == [("ADMIN", "ACTIVE")]


async def test_adm04_locking_and_unlocking_an_active_member(shop: Shop) -> None:
    boss = await admin(shop)
    await make(shop, "staff@example.com", "STAFF")
    _, refresh = await shop.session("staff@example.com")
    path = f"{STAFF}/{await user_id(shop, 'staff@example.com')}"

    locked = await ok(await shop.client.post(f"{path}/lock", json={"reason": "Nghỉ"}, headers=boss))

    assert (locked["status"], locked["locked_reason"]) == ("LOCKED", "Nghỉ")
    assert code(await shop.login("staff@example.com")) == (403, "ACCOUNT_LOCKED")
    assert code(await shop.refresh(refresh)) == (401, "UNAUTHENTICATED")
    unlocked = await ok(await shop.client.post(f"{path}/unlock", headers=boss))
    assert (unlocked["status"], unlocked["locked_reason"]) == ("ACTIVE", None)
    assert (await shop.login("staff@example.com")).status_code == 200
    plain = await ok(await shop.client.post(f"{path}/lock", headers=boss))
    assert plain["locked_reason"] is None  # the reason is optional


async def test_adm04_locking_revokes_an_invitation_and_unlocking_sends_a_new_one(
    shop: Shop,
) -> None:
    boss = await admin(shop)
    row = await ok(await invite(shop, boss), 201)
    path = f"{STAFF}/{row['id']}"

    await ok(await shop.client.post(f"{path}/lock", json={}, headers=boss))
    [first] = await invitations(shop, "an@example.com")
    assert code(await set_password(shop, first)) == (400, "TOKEN_INVALID_OR_EXPIRED")

    unlocked = await ok(await shop.client.post(f"{path}/unlock", json={}, headers=boss))

    assert unlocked["status"] == "INVITED"  # never chose a password (D5)
    assert unlocked["invitation"]["expired"] is False
    _, second = await invitations(shop, "an@example.com")
    assert (await set_password(shop, second)).status_code == 204


async def test_adm04_an_expired_invitation_shows_as_expired(shop: Shop) -> None:
    boss = await admin(shop)
    row = await ok(await invite(shop, boss), 201)
    await shop.sql(
        "UPDATE core.auth_tokens SET expires_at = now() - interval '1 minute' WHERE user_id = :u",
        u=row["id"],
    )

    listed = await ok(await shop.client.get(STAFF, headers=boss))

    [an] = [r for r in listed["items"] if r["id"] == row["id"]]
    assert an["invitation"]["expired"] is True


async def test_adm04_two_admins_locking_each_other_leave_one_admin(shop: Shop) -> None:
    first = await make(shop, "a@example.com", "ADMIN")
    second = await make(shop, "b@example.com", "ADMIN")
    a_id, b_id = await user_id(shop, "a@example.com"), await user_id(shop, "b@example.com")

    one, two = await asyncio.gather(
        shop.client.post(f"{STAFF}/{b_id}/lock", json={}, headers=first),
        shop.client.post(f"{STAFF}/{a_id}/lock", json={}, headers=second),
    )

    assert sorted([one.status_code, two.status_code]) == [200, 422]
    refused = one if one.status_code == 422 else two
    assert refused.json()["reason"] == "LAST_ADMIN"
    assert await shop.sql(
        "SELECT count(*) FROM core.users WHERE role = 'ADMIN' AND status = 'ACTIVE'"
    ) == [(1,)]


async def test_adm04_two_admins_demoting_each_other_leave_one_admin(shop: Shop) -> None:
    first = await make(shop, "a@example.com", "ADMIN")
    second = await make(shop, "b@example.com", "ADMIN")
    a_id, b_id = await user_id(shop, "a@example.com"), await user_id(shop, "b@example.com")

    one, two = await asyncio.gather(
        shop.client.patch(f"{STAFF}/{b_id}", json={"role": "STAFF"}, headers=first),
        shop.client.patch(f"{STAFF}/{a_id}", json={"role": "STAFF"}, headers=second),
    )

    assert sorted([one.status_code, two.status_code]) == [200, 422]
    assert await shop.sql(
        "SELECT count(*) FROM core.users WHERE role = 'ADMIN' AND status = 'ACTIVE'"
    ) == [(1,)]


async def test_adm04_a_locked_admin_can_no_longer_manage_staff(shop: Shop) -> None:
    first = await make(shop, "a@example.com", "ADMIN")
    await make(shop, "b@example.com", "ADMIN")
    await make(shop, "c@example.com", "ADMIN")
    await shop.sql("UPDATE core.users SET status = 'LOCKED' WHERE email = 'a@example.com'")

    response = await shop.client.post(
        f"{STAFF}/{await user_id(shop, 'b@example.com')}/lock", json={}, headers=first
    )  # its access token is still valid

    assert code(response) == (403, "ACCOUNT_LOCKED")


async def test_adm04_staff_management_is_the_admins(shop: Shop) -> None:
    staff = await make(shop, "staff@example.com", "STAFF")
    boss = await admin(shop)
    staff_id = await user_id(shop, "staff@example.com")
    await shop.register()  # a customer

    assert code(await shop.client.get(STAFF, headers=staff)) == (403, "FORBIDDEN")
    assert code(await invite(shop, staff)) == (403, "FORBIDDEN")
    assert code(await shop.client.post(f"{STAFF}/{staff_id}/lock", headers=staff)) == (
        403,
        "FORBIDDEN",
    )
    assert code(await shop.client.get(STAFF)) == (401, "UNAUTHENTICATED")
    customer = await user_id(shop, "lan@example.com")
    for response in (
        await shop.client.patch(f"{STAFF}/{customer}", json={"full_name": "X"}, headers=boss),
        await shop.client.post(f"{STAFF}/{customer}/lock", headers=boss),
        await shop.client.post(f"{STAFF}/{customer}/invitation", headers=boss),
    ):
        assert code(response) == (404, "NOT_FOUND")
