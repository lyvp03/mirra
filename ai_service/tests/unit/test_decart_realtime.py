"""DR-01..DR-07: DecartRealtimeProvider over a mocked transport, no network (ADR 0023)."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from ai_service.adapters.decart_realtime import DecartRealtimeProvider
from ai_service.adapters.realtime_tryon import RealtimeTryOnProvider
from ai_service.composition import create_realtime_provider
from ai_service.core.errors import AppError
from ai_service.eval.fake_tryon import InMemoryStorage
from tests.conftest import build_settings

JPEG = b"\xff\xd8\xff\xe0jpeg-bytes"
PNG = b"\x89PNG\r\n\x1a\npng-bytes"
TOKEN = {"apiKey": "ek_test_123", "expiresAt": "2026-12-03T10:02:00Z"}
Handler = Callable[[httpx.Request], httpx.Response]


def provider(
    handler: Handler | None = None, **kwargs
) -> tuple[DecartRealtimeProvider, InMemoryStorage, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return (handler or (lambda _: httpx.Response(200, json=TOKEN)))(request)

    storage = InMemoryStorage()
    subject = DecartRealtimeProvider(
        "dct_secret",
        storage,
        web_origin="http://localhost:3000",
        transport=httpx.MockTransport(record),
        **kwargs,
    )
    return subject, storage, seen


async def test_dr01_the_token_request_carries_the_cap_origin_model_and_session() -> None:
    subject, _, seen = provider()
    assert isinstance(subject, RealtimeTryOnProvider)
    assert subject.model_id == "decart:lucy-vton-3.6"

    session = await subject.create_session(JPEG, 20, prompt="Substitute the top")

    [request] = seen
    assert str(request.url) == "https://api.decart.ai/v1/client/tokens"
    assert request.headers["x-api-key"] == "dct_secret"
    body = json.loads(request.content)
    assert body == {
        "expiresIn": 120,
        "allowedModels": ["lucy-vton-3.6"],
        "allowedOrigins": ["http://localhost:3000"],
        "constraints": {"realtime": {"maxSessionDuration": 20}},
        "metadata": {"session": session.ref},
    }
    await subject.aclose()


async def test_dr02_a_cap_below_decarts_minimum_is_raised_to_10_seconds() -> None:
    subject, _, seen = provider(token_seconds=60, base_url="https://decart.test/", tokens_path="/t")
    await subject.create_session(JPEG, 5)
    [request] = seen
    assert str(request.url) == "https://decart.test/t"
    body = json.loads(request.content)
    assert body["constraints"] == {"realtime": {"maxSessionDuration": 10}}
    assert body["expiresIn"] == 60


async def test_dr03_the_garment_is_stored_privately_and_presigned_for_the_session_plus_grace():
    subject, storage, _ = provider(bucket="private")
    session = await subject.create_session(PNG, 20, prompt="Substitute the top")

    [(bucket, key)] = storage.objects
    assert (bucket, key) == ("private", f"webcam/{session.ref}.png")
    assert storage.objects[bucket, key] == (PNG, "image/png")
    assert session.client == {
        "provider": "decart",
        "model": "lucy-vton-3.6",
        "token": "ek_test_123",
        "expires_at": "2026-12-03T10:02:00Z",
        "image_url": f"memory://private/webcam/{session.ref}.png?ttl=140",
        "prompt": "Substitute the top",
    }


async def test_dr03_a_jpeg_is_stored_as_jpeg() -> None:
    subject, storage, _ = provider()
    session = await subject.create_session(JPEG, 20)
    assert storage.objects["tryon", f"webcam/{session.ref}.jpg"] == (JPEG, "image/jpeg")


@pytest.mark.parametrize(
    "answer",
    [
        401,
        403,
        429,
        500,
        httpx.ConnectTimeout("slow"),
        httpx.Response(200, json={"token": "no apiKey here"}),
        httpx.Response(200, content=b"not json"),
    ],
)
async def test_dr04_every_failure_is_a_realtime_provider_error(answer) -> None:
    def handle(_: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            return httpx.Response(answer, json={"error": "no"})
        return answer

    subject, _, _ = provider(handle)
    with pytest.raises(AppError) as info:
        await subject.create_session(JPEG, 20)
    assert info.value.code == "REALTIME_PROVIDER_ERROR"


async def test_dr05_stop_is_a_noop_and_there_is_no_usage_figure(caplog) -> None:
    subject, _, seen = provider()
    with caplog.at_level("DEBUG", logger="ai_service.adapters.decart_realtime"):
        await subject.stop_session("abc")
    assert await subject.used_seconds("abc") is None
    assert seen == []  # neither call reaches Decart
    assert "abc" in caplog.text


def test_dr06_composition_wires_the_adapter_from_settings() -> None:
    storage = InMemoryStorage()
    settings = build_settings(
        realtime_provider="decart", decart_api_key="dct_x", decart_token_seconds=300
    )
    subject = create_realtime_provider(settings, storage)
    assert isinstance(subject, DecartRealtimeProvider)
    assert subject._token_seconds == 300
    assert subject._bucket == settings.minio_tryon_bucket
    assert create_realtime_provider(build_settings(), storage) is None  # off by default
    assert create_realtime_provider(build_settings(realtime_provider="decart"), storage) is None
    assert create_realtime_provider(settings, None) is None  # no MinIO, no presigned URL


def test_dr07_the_default_unit_price_is_two_cents_per_second() -> None:
    settings = build_settings()
    assert str(settings.ai_unit_prices["decart:lucy-vton-3.6"]) == "0.02"
    with pytest.raises(ValueError):
        build_settings(decart_token_seconds=0)  # Decart's expiresIn is 1-3600 s
