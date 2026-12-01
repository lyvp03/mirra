"""ID-02..ID-08 (B9 A1, A2, B1-B3): accounts over HTTP with the real database and Redis."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import httpx
import jwt
import pytest
from sqlalchemy import text
from tests.conftest import build_settings

from core_api.api import deps
from core_api.core.uow import SqlAlchemyUnitOfWork
from core_api.domain.accounts import TokenKind
from core_api.domain.tokens import OneTimeTokenService
from core_api.main import create_app
from core_api.repositories.identity import AuthTokenRepository

pytestmark = pytest.mark.integration

AUTH = "/api/v1/auth"
PASSWORD = "mat-khau-1"


class Shop:
    def __init__(self, app, client: httpx.AsyncClient, redis, sessionmaker) -> None:
        self.app, self.client, self.redis, self.sessionmaker = app, client, redis, sessionmaker

    async def register(self, email: str = "lan@example.com", **changes):
        body = {
            "full_name": "Nguyễn Lan",
            "email": email,
            "password": PASSWORD,
            "accept_terms": True,
        } | changes
        return await self.client.post(f"{AUTH}/register", json=body)

    async def login(self, email: str = "lan@example.com", password: str = PASSWORD):
        return await self.client.post(f"{AUTH}/login", json={"email": email, "password": password})

    async def refresh(self, token: str):
        """With exactly this cookie."""
        self.client.cookies.clear()
        return await self.client.post(
            f"{AUTH}/refresh", headers={"Cookie": f"mirra_refresh={token}"}
        )

    async def session(self, email: str = "lan@example.com") -> tuple[dict[str, str], str]:
        """(bearer headers, refresh token) of a new sign-in."""
        response = await self.login(email)
        assert response.status_code == 200, response.text
        token = response.cookies["mirra_refresh"]
        self.client.cookies.clear()
        return {"Authorization": f"Bearer {response.json()['access_token']}"}, token

    async def mails(self) -> list[dict]:
        entries = await self.redis.xrange("mirra:jobs:email")
        return [json.loads(fields["data"]) for _, fields in entries]

    async def mailed_token(self) -> str:
        link = (await self.mails())[-1]["params"]["link"]
        return parse_qs(urlsplit(link).query)["token"][0]

    async def sql(self, statement: str, **values):
        async with self.sessionmaker() as session:
            result = await session.execute(text(statement), values)
            rows = result.fetchall() if result.returns_rows else []
            await session.commit()
        return [tuple(row) for row in rows]


async def clean(sessionmaker, redis) -> None:
    async with sessionmaker() as session:
        await session.execute(text("TRUNCATE core.users CASCADE"))
        await session.commit()
    for pattern in ("core:login:*", "core:rate:*"):
        async for key in redis.scan_iter(pattern):
            await redis.delete(key)
    await redis.delete("mirra:jobs:email")


@pytest.fixture
async def shop(signer, sessionmaker, redis) -> AsyncIterator[Shop]:
    await clean(sessionmaker, redis)
    app = create_app(build_settings(), signer=signer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        # https: the refresh cookie is Secure.
        async with httpx.AsyncClient(transport=transport, base_url="https://test") as client:
            yield Shop(app, client, redis, sessionmaker)


def lasts(left: timedelta, expected: timedelta) -> bool:
    """`left` is measured by the database, whose clock differs a little from the service's."""
    return abs(left - expected) < timedelta(minutes=1)


def code(response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


def claims(headers: dict[str, str]) -> dict:
    token = headers["Authorization"].removeprefix("Bearer ")
    return jwt.decode(token, options={"verify_signature": False})


# --------------------------------------------------------------------------- ID-02 register


async def test_id02_a1_a_new_account_is_unverified_and_gets_a_link(shop: Shop) -> None:
    response = await shop.register(email=" Lan@Example.com ", phone="0912345678")

    assert response.status_code == 201, response.text
    user = response.json()
    assert (user["email"], user["role"], user["email_verified"]) == (
        "lan@example.com",
        "CUSTOMER",
        False,
    )
    assert "mirra_refresh" not in response.cookies and "password" not in response.text
    [(stored,)] = await shop.sql("SELECT password_hash FROM core.users")
    assert stored.startswith("$argon2id$")
    [mail] = await shop.mails()
    assert (mail["template"], mail["to"]) == ("VERIFY_EMAIL", "lan@example.com")
    assert mail["params"]["link"].startswith("http://localhost:3000/verify-email?token=")
    token = await shop.mailed_token()
    rows = await shop.sql("SELECT kind, token_hash, expires_at - now() FROM core.auth_tokens")
    [(kind, token_hash, left)] = rows
    assert kind == "VERIFY_EMAIL" and token not in token_hash
    assert lasts(left, timedelta(hours=24))


async def test_id02_a_used_email_is_refused_even_in_other_case(shop: Shop) -> None:
    await shop.register()

    again = await shop.register(email="LAN@example.com")

    assert code(again) == (409, "EMAIL_TAKEN")
    assert len(await shop.mails()) == 1


async def test_id02_two_registrations_at_once_make_one_account(shop: Shop) -> None:
    responses = await asyncio.gather(shop.register(), shop.register())

    assert sorted(r.status_code for r in responses) == [201, 409]
    assert await shop.sql("SELECT count(*) FROM core.users") == [(1,)]
    assert len(await shop.mails()) == 1


async def test_id02_a2_seven_characters_are_too_few(shop: Shop) -> None:
    refused = await shop.register(password="1234567")

    assert code(refused) == (422, "WEAK_PASSWORD")
    assert await shop.sql("SELECT count(*) FROM core.users") == [(0,)]
    assert (await shop.register(password="12345678")).status_code == 201


@pytest.mark.parametrize(
    "changes",
    [
        {"accept_terms": False},
        {"email": "not-an-address"},
        {"full_name": "  "},
        {"full_name": "a\x00b"},
        {"password": "x" * 129},
        {"phone": "call me"},
    ],
)
async def test_id02_bad_input_is_refused(shop: Shop, changes: dict) -> None:
    assert code(await shop.register(**changes)) == (422, "VALIDATION_ERROR")


# --------------------------------------------------------------------------- ID-03 verification


async def test_id03_the_link_verifies_once_and_the_next_token_says_so(shop: Shop) -> None:
    await shop.register()
    link = await shop.mailed_token()
    before, refresh = await shop.session()
    assert claims(before)["email_verified"] is False

    verified = await shop.client.post(f"{AUTH}/verify-email", json={"token": link})

    assert verified.status_code == 204
    renewed = await shop.refresh(refresh)
    new = {"Authorization": f"Bearer {renewed.json()['access_token']}"}
    assert claims(new)["email_verified"] is True  # B5 2-2
    again = await shop.client.post(f"{AUTH}/verify-email", json={"token": link})
    assert code(again) == (400, "TOKEN_INVALID_OR_EXPIRED")


async def test_id03_an_expired_link_is_refused(shop: Shop) -> None:
    await shop.register()
    await shop.sql("UPDATE core.auth_tokens SET expires_at = now() - interval '1 second'")

    response = await shop.client.post(
        f"{AUTH}/verify-email", json={"token": await shop.mailed_token()}
    )

    assert code(response) == (400, "TOKEN_INVALID_OR_EXPIRED")


async def test_id03_a_new_link_while_unverified_and_none_afterwards(shop: Shop) -> None:
    await shop.register()
    headers, _ = await shop.session()

    resent = await shop.client.post(f"{AUTH}/resend-verification", headers=headers)

    assert resent.status_code == 202
    assert len(await shop.mails()) == 2
    verify = {"token": await shop.mailed_token()}
    assert (await shop.client.post(f"{AUTH}/verify-email", json=verify)).status_code == 204
    again = await shop.client.post(f"{AUTH}/resend-verification", headers=headers)
    assert again.status_code == 202 and len(await shop.mails()) == 2


async def test_id03_only_a_signed_in_customer_may_ask(shop: Shop) -> None:
    await shop.register()
    await shop.sql("UPDATE core.users SET role = 'STAFF'")
    staff, _ = await shop.session()

    anonymous = await shop.client.post(f"{AUTH}/resend-verification")
    refused = await shop.client.post(f"{AUTH}/resend-verification", headers=staff)

    assert code(anonymous) == (401, "UNAUTHENTICATED")
    assert code(refused) == (403, "FORBIDDEN")


# --------------------------------------------------------------------------- ID-04 sign in


async def test_id04_b1_signing_in_gives_a_token_and_a_protected_cookie(shop: Shop) -> None:
    user = (await shop.register()).json()

    response = await shop.login(email="LAN@example.com")

    body = response.json()
    assert (response.status_code, body["token_type"], body["expires_in"]) == (200, "Bearer", 900)
    assert set(body) == {"access_token", "token_type", "expires_in"}
    cookie = response.headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=strict", "path=/api/v1/auth", "max-age=604800"):
        assert flag in cookie
    assert response.headers["cache-control"] == "no-store"
    token = claims({"Authorization": f"Bearer {body['access_token']}"})
    assert (token["sub"], token["role"]) == (user["id"], "CUSTOMER")
    [(left,)] = await shop.sql(
        "SELECT expires_at - now() FROM core.auth_tokens WHERE kind = 'REFRESH'"
    )
    assert lasts(left, timedelta(days=7))


async def test_id04_b2_the_sixth_attempt_is_locked_out(shop: Shop) -> None:
    await shop.register()

    failures = [await shop.login(password="wrong-pass") for _ in range(5)]
    locked = await shop.login()  # even with the right password

    assert [code(r) for r in failures] == [(401, "INVALID_CREDENTIALS")] * 5
    assert [r.json()["attempts_remaining"] for r in failures] == [4, 3, 2, 1, 0]
    assert code(locked) == (429, "LOGIN_TEMPORARILY_LOCKED")
    assert 890 <= int(locked.headers["retry-after"]) <= 900
    until = datetime.fromisoformat(locked.json()["locked_until"])
    assert lasts(until - datetime.now(until.tzinfo), timedelta(minutes=15))


async def test_id04_a_correct_password_clears_the_count(shop: Shop) -> None:
    await shop.register()
    for _ in range(4):
        await shop.login(password="wrong-pass")
    assert (await shop.login()).status_code == 200

    after = await shop.login(password="wrong-pass")

    assert after.json()["attempts_remaining"] == 4


async def test_id04_an_unknown_address_answers_the_same(shop: Shop) -> None:
    responses = [await shop.login(email="nobody@example.com") for _ in range(6)]

    assert [r.status_code for r in responses] == [401] * 5 + [429]
    assert responses[0].json()["attempts_remaining"] == 4


async def test_id04_parallel_guesses_get_no_extra_attempts(shop: Shop) -> None:
    await shop.register()

    responses = await asyncio.gather(*(shop.login(password="wrong-pass") for _ in range(20)))

    assert sorted(r.status_code for r in responses).count(401) <= 5
    assert {r.status_code for r in responses} == {401, 429}


async def test_id04_a_locked_account_is_told_only_with_the_right_password(shop: Shop) -> None:
    await shop.register()
    await shop.sql("UPDATE core.users SET status = 'LOCKED'")

    assert code(await shop.login()) == (403, "ACCOUNT_LOCKED")
    assert code(await shop.login(password="wrong-pass")) == (401, "INVALID_CREDENTIALS")


async def test_id04_an_invited_account_cannot_sign_in_yet(shop: Shop) -> None:
    await shop.register()
    await shop.sql("UPDATE core.users SET status = 'INVITED', password_hash = NULL")

    assert code(await shop.login()) == (401, "INVALID_CREDENTIALS")


async def test_id04_sign_in_is_limited_per_address(
    signer, sessionmaker, redis, monkeypatch
) -> None:
    await clean(sessionmaker, redis)
    monkeypatch.setattr(deps, "_clock", lambda: 6000.0)  # all requests in one minute
    app = create_app(build_settings(auth_rate_limit_per_minute=3), signer=signer)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="https://test") as client:
            body = {"email": "a@example.com", "password": "whatever-1"}
            responses = [await client.post(f"{AUTH}/login", json=body) for _ in range(4)]
            refresh = await client.post(f"{AUTH}/refresh")

    assert [r.status_code for r in responses] == [401, 401, 401, 429]
    assert responses[3].json()["code"] == "RATE_LIMITED" and responses[3].headers["retry-after"]
    assert refresh.status_code == 401  # renewing a session is not limited this way


# --------------------------------------------------------------------------- ID-05 refresh


async def test_id05_b3_refreshing_replaces_the_token(shop: Shop) -> None:
    await shop.register()
    _, first = await shop.session()

    response = await shop.refresh(first)

    second = response.cookies["mirra_refresh"]
    assert response.status_code == 200 and second != first
    assert response.json()["access_token"]
    used = await shop.sql(
        "SELECT count(*) FROM core.auth_tokens WHERE kind = 'REFRESH' AND used_at IS NOT NULL"
    )
    assert used == [(1,)]


async def test_id05_reusing_a_token_ends_every_session(shop: Shop) -> None:
    await shop.register()
    _, first = await shop.session()
    _, other_device = await shop.session()
    second = (await shop.refresh(first)).cookies["mirra_refresh"]

    replay = await shop.refresh(first)

    assert code(replay) == (401, "UNAUTHENTICATED")
    assert 'mirra_refresh=""' in replay.headers["set-cookie"]
    assert (await shop.refresh(second)).status_code == 401
    assert (await shop.refresh(other_device)).status_code == 401
    # The replay cannot end the sessions opened afterwards.
    _, fresh = await shop.session()
    assert (await shop.refresh(first)).status_code == 401
    assert (await shop.refresh(fresh)).status_code == 200


async def test_id05_two_refreshes_at_once_do_not_both_win(shop: Shop) -> None:
    await shop.register()
    _, token = await shop.session()
    shop.client.cookies.clear()
    headers = {"Cookie": f"mirra_refresh={token}"}

    responses = await asyncio.gather(
        *(shop.client.post(f"{AUTH}/refresh", headers=headers) for _ in range(2))
    )

    assert sorted(r.status_code for r in responses) == [200, 401]
    winner = next(r for r in responses if r.status_code == 200).cookies["mirra_refresh"]
    assert (await shop.refresh(winner)).status_code == 401  # reuse was detected (B5 2-1)


async def test_id05_signing_out_ends_this_session_only(shop: Shop) -> None:
    await shop.register()
    headers, mine = await shop.session()
    _, other = await shop.session()
    shop.client.cookies.clear()

    response = await shop.client.post(
        f"{AUTH}/logout", headers=headers | {"Cookie": f"mirra_refresh={mine}"}
    )

    assert response.status_code == 204
    assert 'mirra_refresh=""' in response.headers["set-cookie"]
    assert (await shop.refresh(mine)).status_code == 401
    assert (await shop.refresh(other)).status_code == 200  # replaying a revoked token is no reuse


async def test_id05_signing_out_needs_a_token(shop: Shop) -> None:
    assert code(await shop.client.post(f"{AUTH}/logout")) == (401, "UNAUTHENTICATED")


async def test_id05_an_expired_or_missing_refresh_token(shop: Shop) -> None:
    await shop.register()
    _, token = await shop.session()
    await shop.sql(
        "UPDATE core.auth_tokens SET expires_at = now() - interval '1 second' "
        "WHERE kind = 'REFRESH'"
    )

    assert code(await shop.refresh(token)) == (401, "UNAUTHENTICATED")
    shop.client.cookies.clear()
    assert code(await shop.client.post(f"{AUTH}/refresh")) == (401, "UNAUTHENTICATED")


async def test_id05_an_account_locked_meanwhile_gets_no_new_token(shop: Shop) -> None:
    await shop.register()
    _, token = await shop.session()
    await shop.sql("UPDATE core.users SET status = 'LOCKED'")

    assert code(await shop.refresh(token)) == (403, "ACCOUNT_LOCKED")
    assert (await shop.refresh(token)).status_code == 401


# --------------------------------------------------------------------------- ID-06 forgot


async def test_id06_asking_never_says_whether_the_account_exists(shop: Shop) -> None:
    await shop.register()

    known = await shop.client.post(f"{AUTH}/password/forgot", json={"email": "lan@example.com"})
    unknown = await shop.client.post(f"{AUTH}/password/forgot", json={"email": "x@example.com"})

    assert (known.status_code, known.content) == (unknown.status_code, unknown.content)
    assert known.status_code == 202
    mails = await shop.mails()
    assert [m["template"] for m in mails] == ["VERIFY_EMAIL", "RESET_PASSWORD"]
    assert "/reset-password?token=" in mails[1]["params"]["link"]


async def test_id06_a_reset_changes_the_password_and_ends_sessions(shop: Shop) -> None:
    await shop.register()
    _, old_session = await shop.session()
    for _ in range(5):
        await shop.login(password="wrong-pass")
    await shop.client.post(f"{AUTH}/password/forgot", json={"email": "lan@example.com"})
    link = await shop.mailed_token()
    url = f"{AUTH}/password/reset"

    weak = await shop.client.post(url, json={"token": link, "new_password": "short"})
    done = await shop.client.post(url, json={"token": link, "new_password": "mat-khau-moi"})
    again = await shop.client.post(url, json={"token": link, "new_password": "mat-khau-khac"})

    assert code(weak) == (422, "WEAK_PASSWORD")
    assert done.status_code == 204, done.text  # the weak try did not use the link up
    assert code(again) == (400, "TOKEN_INVALID_OR_EXPIRED")
    assert (await shop.refresh(old_session)).status_code == 401
    assert (await shop.login(password="mat-khau-moi")).status_code == 200  # the lock is gone
    assert code(await shop.login()) == (401, "INVALID_CREDENTIALS")


async def test_id06_the_link_lasts_thirty_minutes(shop: Shop) -> None:
    await shop.register()
    await shop.client.post(f"{AUTH}/password/forgot", json={"email": "lan@example.com"})
    [(left,)] = await shop.sql(
        "SELECT expires_at - now() FROM core.auth_tokens WHERE kind = 'RESET_PASSWORD'"
    )
    assert lasts(left, timedelta(minutes=30))


# --------------------------------------------------------------------------- ID-07 invitation


async def test_id07_invited_staff_choose_a_password(shop: Shop) -> None:
    [(user_id,)] = await shop.sql(
        "INSERT INTO core.users (email, full_name, role, status) "
        "VALUES ('hoa@example.com', 'Hoa', 'STAFF', 'INVITED') RETURNING id"
    )
    async with SqlAlchemyUnitOfWork(shop.sessionmaker) as uow:
        tokens = OneTimeTokenService(AuthTokenRepository(uow.session))
        raw = await tokens.issue(UUID(str(user_id)), TokenKind.SET_PASSWORD)
        await uow.commit()

    response = await shop.client.post(
        f"{AUTH}/password/set", json={"token": raw, "password": PASSWORD}
    )

    assert response.status_code == 204, response.text
    assert await shop.sql("SELECT status, email_verified_at IS NOT NULL FROM core.users") == [
        ("ACTIVE", True)
    ]
    headers, _ = await shop.session("hoa@example.com")
    assert claims(headers)["role"] == "STAFF"


# --------------------------------------------------------------------------- ID-08 own account


async def test_id08_me_and_the_published_keys(shop: Shop) -> None:
    registered = (await shop.register(phone="0912345678")).json()
    headers, _ = await shop.session()

    me = await shop.client.get("/api/v1/me", headers=headers)
    keys = await shop.client.get("/api/v1/.well-known/jwks.json")

    assert me.json() == registered
    assert keys.headers["cache-control"] == "public, max-age=600"
    header = jwt.get_unverified_header(headers["Authorization"].removeprefix("Bearer "))
    assert header["kid"] in [k["kid"] for k in keys.json()["keys"]]


async def test_id08_me_needs_a_valid_token_of_an_existing_account(shop: Shop) -> None:
    await shop.register()
    headers, _ = await shop.session()

    assert code(await shop.client.get("/api/v1/me")) == (401, "UNAUTHENTICATED")
    await shop.sql("TRUNCATE core.users CASCADE")
    assert code(await shop.client.get("/api/v1/me", headers=headers)) == (401, "UNAUTHENTICATED")
