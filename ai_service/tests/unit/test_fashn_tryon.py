"""FT-01..FT-09: FashnTryOnProvider over a mocked transport, no network (ADR 0023), and the
webhook route passing the query string on."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from collections.abc import Callable, Mapping
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from ai_service.adapters.fashn_tryon import FashnTryOnProvider
from ai_service.adapters.tryon_provider import TryOnProvider
from ai_service.api.tryon import get_tryon_service
from ai_service.composition import create_tryon_provider
from ai_service.core.errors import AppError
from ai_service.domain.tryon import ProviderResult, ProviderState
from ai_service.main import create_app
from tests.conftest import build_settings

PERSON = b"\xff\xd8\xff\xe0person"
GARMENT = b"\x89PNG\r\n\x1a\ngarment"
RESULT = b"\xff\xd8\xff\xe0result"
SECRET = "whs_secret"
CALLBACK = "http://ai/ai/v1/webhooks/tryon"
Handler = Callable[[httpx.Request], httpx.Response]


def provider(handler: Handler, **kwargs) -> tuple[FashnTryOnProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    subject = FashnTryOnProvider("fa-key", SECRET, transport=httpx.MockTransport(record), **kwargs)
    return subject, seen


def accepted(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"id": "run-1", "error": None})


def sign(nonce: str, secret: str = SECRET) -> str:
    return hmac.new(secret.encode(), nonce.encode(), hashlib.sha256).hexdigest()


def status(state: str, **extra) -> bytes:
    return json.dumps(
        {"id": "run-1", "status": state, "output": [], "error": None, **extra}
    ).encode()


def signed_query(subject: FashnTryOnProvider) -> dict[str, str]:
    url = subject.signed_callback_url(CALLBACK)
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


# --------------------------------------------------------------------------- submit


async def test_ft01_an_image_run_sends_data_uris_and_a_signed_webhook_url() -> None:
    subject, seen = provider(accepted, mode="quality")
    assert isinstance(subject, TryOnProvider)
    assert (subject.model_id, subject.supports_webhook) == ("fashn:tryon-v1.6", True)

    assert await subject.submit_image(PERSON, GARMENT, CALLBACK) == "run-1"

    [request] = seen
    assert request.method == "POST"
    assert request.url.scheme + "://" + request.url.host + request.url.path == (
        "https://api.fashn.ai/v1/run"
    )
    assert request.headers["authorization"] == "Bearer fa-key"
    body = json.loads(request.content)
    assert body["model_name"] == "tryon-v1.6"
    inputs = body["inputs"]
    assert inputs["model_image"] == "data:image/jpeg;base64," + base64.b64encode(PERSON).decode()
    assert inputs["garment_image"] == "data:image/png;base64," + base64.b64encode(GARMENT).decode()
    assert {k: v for k, v in inputs.items() if not k.endswith("_image")} == {
        "category": "auto",
        "garment_photo_type": "model",
        "mode": "quality",
        "num_samples": 1,
        "output_format": "jpeg",
    }
    webhook = urlsplit(request.url.params["webhook_url"])
    assert f"{webhook.scheme}://{webhook.netloc}{webhook.path}" == CALLBACK
    query = {k: v[0] for k, v in parse_qs(webhook.query).items()}
    assert set(query) == {"nonce", "sig"}
    assert len(query["nonce"]) == 32 and query["sig"] == sign(query["nonce"])
    await subject.aclose()


async def test_ft01_every_run_gets_its_own_nonce() -> None:
    subject, seen = provider(accepted)
    await subject.submit_image(PERSON, GARMENT, CALLBACK)
    await subject.submit_image(PERSON, GARMENT, CALLBACK + "?x=1")
    first, second = (urlsplit(r.url.params["webhook_url"]) for r in seen)
    assert parse_qs(first.query)["nonce"] != parse_qs(second.query)["nonce"]
    assert parse_qs(second.query)["x"] == ["1"]  # an existing query is kept


async def test_ft02_a_video_run_asks_for_five_seconds_at_480p() -> None:
    subject, seen = provider(accepted, base_url="https://fashn.test/v1/")
    assert await subject.submit_video(RESULT, CALLBACK) == "run-1"
    [request] = seen
    assert str(request.url).startswith("https://fashn.test/v1/run?webhook_url=")
    body = json.loads(request.content)
    assert body["model_name"] == "image-to-video"
    assert body["inputs"] == {
        "image": "data:image/jpeg;base64," + base64.b64encode(RESULT).decode(),
        "duration": 5,
        "resolution": "480p",
    }


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(401, json={"error": {"name": "Unauthorized", "message": "bad key"}}),
        httpx.Response(429, json={"error": "rate limit"}),
        httpx.Response(200, json={"error": "no id"}),
        httpx.Response(200, content=b"<html>"),
        httpx.ReadTimeout("slow"),
    ],
)
async def test_ft03_a_refused_run_raises_so_the_runner_fails_the_job(answer) -> None:
    def handle(_: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        return answer

    subject, _ = provider(handle)
    with pytest.raises(AppError) as info:
        await subject.submit_image(PERSON, GARMENT, CALLBACK)
    assert info.value.code == "INTERNAL_ERROR"


# --------------------------------------------------------------------------- status mapping


@pytest.mark.parametrize("state", ["starting", "in_queue", "processing", "something_new"])
def test_ft04_running_states_are_pending(state: str) -> None:
    subject, _ = provider(accepted)
    result = subject.parse_callback(status(state), {}, signed_query(subject))
    assert result == ProviderResult("run-1", ProviderState.PENDING)


def test_ft04_completed_with_a_url_waits_for_resolve_and_inline_media_is_decoded() -> None:
    subject, _ = provider(accepted)
    query = signed_query(subject)
    by_url = subject.parse_callback(status("completed", output=["https://cdn/x.jpg"]), {}, query)
    assert by_url == ProviderResult("run-1", ProviderState.COMPLETED, media_url="https://cdn/x.jpg")
    inline = "data:image/jpeg;base64," + base64.b64encode(RESULT).decode()
    by_data = subject.parse_callback(status("completed", output=[inline]), {}, query)
    assert by_data == ProviderResult("run-1", ProviderState.COMPLETED, media=RESULT)
    empty = subject.parse_callback(status("completed", output=[]), {}, query)
    assert empty.state is ProviderState.FAILED


@pytest.mark.parametrize(
    ("error", "text"),
    [
        ({"name": "PoseError", "message": "No person found"}, "No person found"),
        ("quota", "quota"),
        (None, "failed"),
    ],
)
def test_ft04_failed_carries_the_providers_message(error, text: str) -> None:
    subject, _ = provider(accepted)
    result = subject.parse_callback(status("failed", error=error), {}, signed_query(subject))
    assert result == ProviderResult("run-1", ProviderState.FAILED, error=text)


@pytest.mark.parametrize(
    "query",
    [
        None,
        {},
        {"nonce": "abc"},
        {"nonce": "abc", "sig": "0" * 64},
        {"nonce": "abc", "sig": sign("abc", "other-secret")},
        {"nonce": "abd", "sig": sign("abc")},  # a signature of another nonce
    ],
)
def test_ft05_a_missing_or_wrong_secret_is_invalid_signature(query) -> None:
    subject, _ = provider(accepted)
    with pytest.raises(AppError) as info:
        subject.parse_callback(status("completed", output=["https://cdn/x.jpg"]), {}, query)
    assert info.value.code == "INVALID_SIGNATURE"


def test_ft05_a_good_secret_with_a_bad_body_is_not_a_signature_error() -> None:
    subject, _ = provider(accepted)
    query = {"nonce": "abc", "sig": sign("abc")}
    for body in (b"not json", b'{"status": "completed"}'):
        with pytest.raises(AppError) as info:
            subject.parse_callback(body, {}, query)
        assert info.value.code == "VALIDATION_ERROR"


# --------------------------------------------------------------------------- fetch and resolve


async def test_ft06_fetch_result_reads_the_status_and_downloads_the_file_without_the_key():
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/status/run-1":
            assert request.headers["authorization"] == "Bearer fa-key"
            return httpx.Response(
                200, json={"id": "run-1", "status": "completed", "output": ["https://cdn/x.jpg"]}
            )
        assert str(request.url) == "https://cdn/x.jpg"
        assert "authorization" not in request.headers
        return httpx.Response(200, content=RESULT)

    subject, seen = provider(handle)
    result = await subject.fetch_result("run-1")
    assert result == ProviderResult(
        "run-1", ProviderState.COMPLETED, media=RESULT, media_url="https://cdn/x.jpg"
    )
    assert [r.method for r in seen] == ["GET", "GET"]


async def test_ft06_a_pending_or_failed_status_downloads_nothing() -> None:
    subject, seen = provider(
        lambda _: httpx.Response(200, json={"id": "run-1", "status": "processing"})
    )
    assert await subject.fetch_result("run-1") == ProviderResult("run-1", ProviderState.PENDING)
    assert len(seen) == 1


async def test_ft07_resolve_leaves_inline_media_alone_and_reports_download_failures() -> None:
    subject, seen = provider(lambda _: httpx.Response(404))
    done = ProviderResult("run-1", ProviderState.COMPLETED, media=RESULT)
    assert await subject.resolve(done) is done
    with pytest.raises(AppError) as info:
        await subject.resolve(
            ProviderResult("run-1", ProviderState.COMPLETED, media_url="https://cdn/x")
        )
    assert info.value.code == "INTERNAL_ERROR"
    assert len(seen) == 1


# --------------------------------------------------------------------------- composition


def test_ft08_composition_requires_the_webhook_secret() -> None:
    assert create_tryon_provider(build_settings()) is None
    assert create_tryon_provider(build_settings(tryon_provider="fashn")) is None  # no key: off
    with pytest.raises(ValueError, match="FASHN_WEBHOOK_SECRET"):
        create_tryon_provider(build_settings(tryon_provider="fashn", fashn_api_key="k"))
    subject = create_tryon_provider(
        build_settings(
            tryon_provider="fashn",
            fashn_api_key="k",
            fashn_webhook_secret="s",
            fashn_mode="performance",
        )
    )
    assert isinstance(subject, FashnTryOnProvider)
    assert subject._mode == "performance"
    assert str(build_settings().ai_unit_prices["fashn:tryon-v1.6"]) == "0.075"
    with pytest.raises(ValueError):
        FashnTryOnProvider("k", "")


# --------------------------------------------------------------------------- the route


class StubService:
    def __init__(self) -> None:
        self.calls: list[tuple[bytes, Mapping[str, str], Mapping[str, str] | None]] = []

    async def handle_callback(self, body, headers, query=None) -> None:
        self.calls.append((body, headers, query))


def test_ft09_the_webhook_route_passes_the_query_string_on(jwks_file) -> None:
    app = create_app(build_settings(jwks_url=jwks_file.as_uri()))
    stub = StubService()
    app.dependency_overrides[get_tryon_service] = lambda: stub
    client = TestClient(app)  # no lifespan: the route needs neither Postgres nor Redis

    response = client.post("/ai/v1/webhooks/tryon?nonce=abc&sig=def", content=b'{"id": "1"}')

    assert response.status_code == 204
    [(body, headers, query)] = stub.calls
    assert body == b'{"id": "1"}'
    assert query == {"nonce": "abc", "sig": "def"}
    assert headers["content-length"] == str(len(body))


async def test_ft07_resolve_fetches_only_https_addresses() -> None:
    """The URL arrives in a webhook body: a plain-http or internal address is never fetched."""
    subject, seen = provider(lambda _: httpx.Response(200, content=RESULT))
    for url in ("http://cdn/x.jpg", "file:///etc/passwd", "ftp://cdn/x"):
        with pytest.raises(AppError) as info:
            await subject.resolve(ProviderResult("run-1", ProviderState.COMPLETED, media_url=url))
        assert info.value.code == "VALIDATION_ERROR"
    assert seen == []  # nothing was fetched
