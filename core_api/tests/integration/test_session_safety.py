"""ID-05, ID-06: sessions and links when two things happen at once (plan C1 2.9-2.12)."""

from __future__ import annotations

import asyncio

import pytest
from tests.integration.accounts import AUTH, PASSWORD, Shop, code

pytestmark = pytest.mark.integration

LIVE_SESSIONS = (
    "SELECT count(*) FROM core.auth_tokens "
    "WHERE kind = 'REFRESH' AND used_at IS NULL AND expires_at > now()"
)


class Pause:
    """Holds a coroutine method after (or before) its real work until released."""

    def __init__(self, monkeypatch, target, name: str, *, after: bool) -> None:
        self.reached, self.release = asyncio.Event(), asyncio.Event()
        original = getattr(target, name)

        async def paused(*args, **kwargs):
            monkeypatch.setattr(target, name, original)  # only the first call waits
            if after:
                result = await original(*args, **kwargs)
            self.reached.set()
            await self.release.wait()
            return result if after else await original(*args, **kwargs)

        monkeypatch.setattr(target, name, paused)


async def waits_for_a_lock(shop: Shop) -> None:
    for _ in range(100):
        [(waiting,)] = await shop.sql("SELECT count(*) FROM pg_locks WHERE NOT granted")
        if waiting:
            return
        await asyncio.sleep(0.05)
    raise AssertionError("the second request never waited for the first")


async def reset_link(shop: Shop) -> str:
    await shop.client.post(f"{AUTH}/password/forgot", json={"email": "lan@example.com"})
    return await shop.mailed_token()


async def reset(shop: Shop, link: str, password: str = "mat-khau-moi"):
    return await shop.client.post(
        f"{AUTH}/password/reset", json={"token": link, "new_password": password}
    )


async def test_id06_a_sign_in_overtaken_by_a_reset_opens_no_session(
    shop: Shop, monkeypatch
) -> None:
    await shop.register()
    link = await reset_link(shop)
    hasher = shop.app.state.auth_service._deps.hasher
    checking = Pause(monkeypatch, hasher, "verify", after=True)  # the old password matched
    signing_in = asyncio.create_task(shop.login(password=PASSWORD))
    await checking.reached.wait()

    done = await reset(shop, link)
    checking.release.set()
    response = await signing_in

    assert done.status_code == 204, done.text
    assert code(response) == (401, "INVALID_CREDENTIALS")
    assert await shop.sql(LIVE_SESSIONS) == [(0,)]


@pytest.mark.parametrize("ending", ["reuse", "reset"])
async def test_id05_a_refresh_in_flight_does_not_survive_the_end_of_all_sessions(
    shop: Shop, monkeypatch, ending: str
) -> None:
    await shop.register()
    _, first = await shop.session()
    second = (await shop.refresh(first)).cookies["mirra_refresh"]
    link = await reset_link(shop)
    shop.client.cookies.clear()
    service = shop.app.state.auth_service
    rotating = Pause(monkeypatch, service, "_open_session", after=True)  # not committed yet
    refreshing = asyncio.create_task(
        shop.client.post(f"{AUTH}/refresh", headers={"Cookie": f"mirra_refresh={second}"})
    )
    await rotating.reached.wait()

    ending_all = asyncio.create_task(
        reset(shop, link)
        if ending == "reset"
        else shop.client.post(f"{AUTH}/refresh", headers={"Cookie": f"mirra_refresh={first}"})
    )
    await waits_for_a_lock(shop)
    rotating.release.set()
    await asyncio.gather(refreshing, ending_all)

    assert await shop.sql(LIVE_SESSIONS) == [(0,)]


async def test_id05_signing_out_with_a_rotated_token_ends_every_session(shop: Shop) -> None:
    await shop.register()
    headers, mine = await shop.session()
    _, other = await shop.session()
    stolen = (await shop.refresh(mine)).cookies["mirra_refresh"]  # someone else rotated it
    shop.client.cookies.clear()

    response = await shop.client.post(
        f"{AUTH}/logout", headers=headers | {"Cookie": f"mirra_refresh={mine}"}
    )

    assert response.status_code == 204
    assert (await shop.refresh(stolen)).status_code == 401
    assert (await shop.refresh(other)).status_code == 401


async def test_id06_a_reset_ends_the_older_links(shop: Shop) -> None:
    await shop.register()
    older = await reset_link(shop)
    newer = await reset_link(shop)

    done = await reset(shop, newer)

    assert done.status_code == 204, done.text
    assert code(await reset(shop, older, "mat-khau-khac")) == (400, "TOKEN_INVALID_OR_EXPIRED")


async def test_id04_signing_in_holds_no_connection_while_hashing(shop: Shop, monkeypatch) -> None:
    await shop.register()
    hasher = shop.app.state.auth_service._deps.hasher
    checking = Pause(monkeypatch, hasher, "verify", after=False)
    signing_in = asyncio.create_task(shop.login())
    await checking.reached.wait()

    held = shop.app.state.engine.pool.checkedout()
    checking.release.set()

    assert (await signing_in).status_code == 200
    assert held == 0
