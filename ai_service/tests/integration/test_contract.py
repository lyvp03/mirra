"""CT-01, CT-02: the API against its contract (B9).

CT-01: every endpoint of the B5 tables 4-1 and 4-3 exists. CT-02: schemathesis sends generated
requests to every operation of the app's OpenAPI document; no request may crash the service, and
successful answers must match their documented schema. The B5 OpenAPI file is not in the
repository, so the document the app generates is the one checked.
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Iterator

import pytest
import schemathesis
from hypothesis import HealthCheck
from hypothesis import settings as hypothesis_settings
from pydantic import SecretStr
from schemathesis.python import asgi
from schemathesis.specs.openapi.checks import response_schema_conformance

from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.eval.fake_tryon import (
    FakeImageFetcher,
    FakeImageModerator,
    FakePersonDetector,
    FakeRealtimeProvider,
    FakeTryOnProvider,
    InMemoryStorage,
)
from ai_service.main import create_app
from ai_service.models.search_document import EMBEDDING_DIMENSIONS
from tests.conftest import build_settings

pytestmark = pytest.mark.integration

SERVICE_KEY = "contract-key"
# A longer, random run: CONTRACT_EXAMPLES=500 uv run pytest tests/integration/test_contract.py
EXAMPLES = int(os.environ.get("CONTRACT_EXAMPLES", "0"))
# B5 4-1 (public, /ai/v1) and 4-3 (internal), plus the support code routes of ADR 0046.
B5_ENDPOINTS = """
POST /ai/v1/chat/guest-sessions
GET /ai/v1/chat/conversations
POST /ai/v1/chat/conversations
GET /ai/v1/chat/conversations/{}/messages
POST /ai/v1/chat/conversations/{}/messages
POST /ai/v1/chat/actions/{}/confirm
POST /ai/v1/chat/actions/{}/reject
GET /ai/v1/outfits/{}
GET /ai/v1/tryon/consent
POST /ai/v1/tryon/consent
GET /ai/v1/tryon/quota
GET /ai/v1/tryon/photos
POST /ai/v1/tryon/photos
DELETE /ai/v1/tryon/photos/{}
POST /ai/v1/tryon/jobs
POST /ai/v1/tryon/jobs/{}/video
GET /ai/v1/tryon/jobs/{}
GET /ai/v1/tryon/jobs/{}/stream
GET /ai/v1/tryon/history
GET /ai/v1/webcam/availability
POST /ai/v1/webcam/sessions
POST /ai/v1/webcam/sessions/{}/end
POST /ai/v1/webcam/sessions/{}/snapshots
POST /ai/v1/product-drafts
GET /ai/v1/admin/conversations
GET /ai/v1/admin/conversations/{}
POST /ai/v1/chat/conversations/{}/support-code
GET /ai/v1/support/conversations/{}
POST /ai/v1/webhooks/tryon
GET /internal/v1/usage/summary
"""


def _shape(path: str) -> str:
    """Path with its parameter names blanked: B5 writes {id}, the code {job_id}."""
    return "/".join("{}" if part.startswith("{") else part for part in path.split("/"))


def test_ct01_every_b5_endpoint_exists() -> None:
    document = create_app(build_settings()).openapi()
    served = {
        f"{method.upper()} {_shape(path)}"
        for path, operations in document["paths"].items()
        for method in operations
    }
    expected = set(B5_ENDPOINTS.strip().splitlines())
    assert expected - served == set()


# --------------------------------------------------------------------------- CT-02


@pytest.fixture(scope="module")
def tokens(signing_key) -> dict[str, str]:
    import dev_keys

    from tests.conftest import KID

    return {
        role: dev_keys.sign_token(signing_key, KID, role=role)
        for role in ("CUSTOMER", "STAFF", "ADMIN")
    }


@pytest.fixture(scope="module")
def api_schema(migrated_db_module, jwks_file) -> Iterator[schemathesis.BaseSchema]:
    settings = build_settings(
        jwks_url=jwks_file.as_uri(), internal_service_key=SecretStr(SERVICE_KEY)
    )
    app = create_app(
        settings,
        core=FakeCoreApiClient(),
        embedder=FakeEmbeddingProvider(dimensions=EMBEDDING_DIMENSIONS),
        storage=InMemoryStorage(),
        person_detector=FakePersonDetector(),
        tryon_provider=FakeTryOnProvider(),
        realtime_provider=FakeRealtimeProvider(),
        image_fetcher=FakeImageFetcher(),
        image_moderator=FakeImageModerator(),
    )
    # The application runs on schemathesis' own event loop thread; psycopg needs the selector loop.
    previous = asyncio.get_event_loop_policy()
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    try:
        schema = schemathesis.openapi.from_asgi("/ai/v1/openapi.json", app)
        yield schema
    finally:
        asgi.shutdown_lifespans()
        asyncio.set_event_loop_policy(previous)


schema = schemathesis.pytest.from_fixture("api_schema")


def _headers(path: str, tokens: dict[str, str]) -> dict[str, str]:
    if path.startswith("/internal/"):
        return {"X-Service-Key": SERVICE_KEY}
    if "/admin/" in path:
        return {"Authorization": f"Bearer {tokens['ADMIN']}"}
    role = "STAFF" if "/product-drafts" in path else "CUSTOMER"
    return {"Authorization": f"Bearer {tokens[role]}"}


@schema.parametrize()
@hypothesis_settings(
    max_examples=EXAMPLES or 25,
    deadline=None,
    derandomize=not EXAMPLES,  # by default the same requests every run: reproducible
    suppress_health_check=list(HealthCheck),
)
def test_ct02_no_crash_and_documented_answers(case, tokens) -> None:
    response = case.call(headers=_headers(case.operation.path, tokens))

    # 502 and 503 with a business code are answers; 500 is a bug.
    assert response.status_code != 500, response.text
    if response.status_code < 300:
        case.validate_response(response, checks=[response_schema_conformance])
