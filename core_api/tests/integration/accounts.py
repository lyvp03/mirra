"""The accounts API as one customer sees it, shared by the identity tests."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from sqlalchemy import text
from tests.conftest import build_settings

from core_api.main import create_app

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
