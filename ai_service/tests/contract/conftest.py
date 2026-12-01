"""`core` is the core under test, once per target; `reference` holds the fixtures both are
compared with. A case of a later milestone asks for `fake_core` instead, and moves to `core`
when core serves it. Nothing is skipped."""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest

from ai_service.adapters.core_api import CoreApiClient
from ai_service.adapters.core_http import HttpCoreApiClient
from ai_service.eval.fake_core_api import FakeCoreApiClient
from tests.contract.targets import KEY_VAR, URL_VAR, contract_targets

REAL_TIMEOUT_SECONDS = 15.0  # a core that has just started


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
