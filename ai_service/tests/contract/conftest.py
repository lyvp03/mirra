"""`core` is the core under test, once per target; `reference` holds the fixtures both are
compared with. A case of a later milestone asks for `fake_core` instead, and moves to `core`
when core serves it. Nothing is skipped.

`sign_in` gives a fixture user's access token on the core under test: the fake's own token, or a
real sign-in with the password scripts/contract_core.py gave the fixture users (roadmap C4)."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator, Awaitable, Callable

import pytest

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.core_http import HttpCoreApiClient
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_store import FakeStore
from tests.contract.targets import KEY_VAR, PASSWORD_VAR, URL_VAR, contract_targets

REAL_TIMEOUT_SECONDS = 15.0  # a core that has just started

SignIn = Callable[[str], Awaitable[str]]


@pytest.fixture(params=contract_targets(os.environ))
async def core(request: pytest.FixtureRequest) -> AsyncIterator[CoreApiClient]:
    # In the JUnit report, so the script can tell that the real core was asked.
    # Not `record_property`, which warns about the report format it works in.
    request.node.user_properties.append(("contract_target", request.param))
    if request.param == "fake":
        yield FakeCoreApiClient()
        return
    client = HttpCoreApiClient(
        os.environ[URL_VAR], os.environ[KEY_VAR], timeout=REAL_TIMEOUT_SECONDS
    )
    try:
        yield client
    finally:
        await client.aclose()


@pytest.fixture
def reference() -> FakeCoreApiClient:
    return FakeCoreApiClient()


@pytest.fixture
def fake_core() -> FakeCoreApiClient:
    return FakeCoreApiClient()


@pytest.fixture(scope="session")
def real_tokens() -> dict[str, str]:
    """Access tokens of the real core by fixture user: one sign-in each per run (15 minutes)."""
    return {}


@pytest.fixture
def sign_in(core: CoreApiClient, real_tokens: dict[str, str]) -> SignIn:
    async def token(key: str) -> str:
        if isinstance(core, FakeCoreApiClient):
            return core.token_for(key)
        if key not in real_tokens:
            password = os.environ.get(PASSWORD_VAR)
            if not password:
                pytest.fail(f"{PASSWORD_VAR} is not set: scripts/contract_core.py sets it")
            email = FakeStore().user_by_key(key)["email"]
            body = {"email": email, "password": password}
            answer = await core.request("POST", "/auth/login", None, body)
            real_tokens[key] = answer["access_token"]
        return real_tokens[key]

    return token
