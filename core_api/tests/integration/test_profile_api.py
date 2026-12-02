"""PAC-04, PAC-05: editing the own account and changing the password (UC04.1; plan C4 rule 3)."""

from __future__ import annotations

import pytest
from tests.integration.accounts import AUTH, PASSWORD, Shop, code

pytestmark = pytest.mark.integration

ME = "/api/v1/me"
NEW = "mat-khau-moi-1"


async def signed_in(shop: Shop, **changes) -> tuple[dict[str, str], str]:
    await shop.register(**changes)
    return await shop.session()


# --------------------------------------------------------------------------- PAC-04 PATCH /me


async def test_pac04_name_and_phone_change_and_the_email_stays(shop: Shop) -> None:
    headers, _ = await signed_in(shop)

    response = await shop.client.patch(
        ME,
        headers=headers,
        json={"full_name": "  Trần Lan ", "phone": "0987654321", "email": "x@example.com"},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["full_name"], body["phone"], body["email"]) == (
        "Trần Lan",
        "0987654321",
        "lan@example.com",
    )
    assert (await shop.client.get(ME, headers=headers)).json() == body


async def test_pac04_fields_not_sent_stay_and_a_null_phone_clears(shop: Shop) -> None:
    headers, _ = await signed_in(shop, phone="0912345678")

    kept = await shop.client.patch(ME, headers=headers, json={"full_name": "Lan"})
    cleared = await shop.client.patch(ME, headers=headers, json={"phone": None})

    assert (kept.json()["full_name"], kept.json()["phone"]) == ("Lan", "0912345678")
    assert (cleared.json()["full_name"], cleared.json()["phone"]) == ("Lan", None)


@pytest.mark.parametrize(
    "body",
    [
        {"full_name": "   "},
        {"full_name": None},
        {"full_name": "x" * 101},
        {"phone": "12ab"},
        {"phone": "0" * 16},
    ],
)
async def test_pac04_registration_rules_apply(shop: Shop, body: dict) -> None:
    headers, _ = await signed_in(shop)

    assert code(await shop.client.patch(ME, headers=headers, json=body)) == (
        422,
        "VALIDATION_ERROR",
    )


async def test_pac04_staff_edit_their_own_account_too(shop: Shop) -> None:
    await shop.register()
    await shop.sql("UPDATE core.users SET role = 'STAFF'")
    headers, _ = await shop.session()

    response = await shop.client.patch(ME, headers=headers, json={"full_name": "Hoa"})

    assert (response.status_code, response.json()["role"]) == (200, "STAFF")


async def test_pac04_needs_a_token(shop: Shop) -> None:
    assert code(await shop.client.patch(ME, json={"full_name": "x"})) == (401, "UNAUTHENTICATED")


# --------------------------------------------------------------------------- PAC-05 password


async def change(shop: Shop, headers: dict[str, str], current: str = PASSWORD, new: str = NEW):
    return await shop.client.post(
        f"{ME}/password",
        headers=headers,
        json={"current_password": current, "new_password": new},
    )


async def test_pac05_a_change_answers_a_new_session_and_ends_the_others(shop: Shop) -> None:
    headers, old_refresh = await signed_in(shop)
    _, other_device = await shop.session()

    response = await change(shop, headers)

    assert response.status_code == 200, response.text
    assert response.json()["token_type"] == "Bearer"
    assert response.headers["cache-control"] == "no-store"
    new_refresh = response.cookies["mirra_refresh"]
    new_headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert (await shop.client.get(ME, headers=new_headers)).status_code == 200
    # The old sessions end without counting as reuse: the new one survives their replay.
    assert code(await shop.refresh(old_refresh)) == (401, "UNAUTHENTICATED")
    assert code(await shop.refresh(other_device)) == (401, "UNAUTHENTICATED")
    assert (await shop.refresh(new_refresh)).status_code == 200
    assert (await shop.login(password=NEW)).status_code == 200
    assert code(await shop.login()) == (401, "INVALID_CREDENTIALS")


async def test_pac05_a_reset_link_sent_before_is_ended(shop: Shop) -> None:
    headers, _ = await signed_in(shop)
    await shop.client.post(f"{AUTH}/password/forgot", json={"email": "lan@example.com"})
    link = await shop.mailed_token()

    assert (await change(shop, headers)).status_code == 200

    reset = await shop.client.post(
        f"{AUTH}/password/reset", json={"token": link, "new_password": "mat-khau-khac"}
    )
    assert code(reset) == (400, "TOKEN_INVALID_OR_EXPIRED")


async def test_pac05_a_weak_new_password_changes_nothing(shop: Shop) -> None:
    headers, refresh = await signed_in(shop)

    assert code(await change(shop, headers, new="short")) == (422, "WEAK_PASSWORD")
    assert (await shop.refresh(refresh)).status_code == 200
    assert (await shop.login()).status_code == 200


async def test_pac05_wrong_current_passwords_count_towards_the_lock(shop: Shop) -> None:
    headers, refresh = await signed_in(shop)

    first = await change(shop, headers, current="sai-mat-khau")
    for _ in range(4):
        await change(shop, headers, current="sai-mat-khau")
    locked = await change(shop, headers)

    assert code(first) == (401, "INVALID_CREDENTIALS")
    assert first.json()["attempts_remaining"] == 4
    assert code(locked) == (429, "LOGIN_TEMPORARILY_LOCKED")
    assert code(await shop.login()) == (429, "LOGIN_TEMPORARILY_LOCKED")
    assert (await shop.refresh(refresh)).status_code == 200  # the session is not ended


async def test_pac05_a_wrong_password_does_not_sign_the_user_out(shop: Shop) -> None:
    headers, _ = await signed_in(shop)

    await change(shop, headers, current="sai-mat-khau")

    assert (await shop.client.get(ME, headers=headers)).status_code == 200


async def test_pac05_needs_a_token_and_both_fields(shop: Shop) -> None:
    headers, _ = await signed_in(shop)

    assert code(await change(shop, {})) == (401, "UNAUTHENTICATED")
    missing = await shop.client.post(f"{ME}/password", headers=headers, json={"new_password": NEW})
    assert code(missing) == (422, "VALIDATION_ERROR")
