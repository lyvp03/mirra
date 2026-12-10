"""IK-01..IK-09: IkawnRealtimeProvider over a mocked transport, no network (ADR 0033)."""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from ai_service.adapters.ikawn_realtime import IkawnRealtimeProvider, usage_seconds
from ai_service.adapters.realtime_tryon import RealtimeTryOnProvider
from ai_service.composition import create_price_table, create_realtime_provider
from ai_service.core.errors import AppError
from ai_service.eval.fake_tryon import InMemoryStorage
from tests.conftest import build_settings

JPEG = b"\xff\xd8\xff\xe0jpeg-bytes"
PNG = b"\x89PNG\r\n\x1a\npng-bytes"
SESSION = {
    "id": "sess_123",
    "session_token": "st_scoped",
    "status": "starting",
    "api_base_url": "https://api.ikawn.com/v1",
    "api_version": "v2",
    "connection": {"transport": "livekit", "url": "wss://x.livekit.cloud", "token": "lk"},
    "credits_per_second": 1,
}
Handler = Callable[[httpx.Request], httpx.Response]


def provider(
    handler: Handler | None = None, **kwargs
) -> tuple[IkawnRealtimeProvider, InMemoryStorage, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return (handler or (lambda _: httpx.Response(201, json=SESSION)))(request)

    storage = InMemoryStorage()
    subject = IkawnRealtimeProvider(
        "ik_secret",
        storage,
        retry_delay=0,
        transport=httpx.MockTransport(record),
        **kwargs,
    )
    return subject, storage, seen


async def test_ik01_the_session_request_carries_the_key_the_model_and_an_idempotency_key():
    subject, _, seen = provider()
    assert isinstance(subject, RealtimeTryOnProvider)
    assert subject.model_id == "ikawn:mirror-1"
    assert subject.startup_seconds == 60  # the sweeper waits for iKawn's slow start (ADR 0033)

    await subject.create_session(JPEG, 20, prompt="Substitute the top")

    [request] = seen
    assert (request.method, str(request.url)) == ("POST", "https://api.ikawn.com/v1/sessions")
    assert request.headers["authorization"] == "Bearer ik_secret"
    key = request.headers["idempotency-key"]
    assert 8 <= len(key) <= 128 and key.replace("-", "").isalnum()  # iKawn's format
    # No garment and no prompt here: iKawn takes both from the browser SDK.
    assert json.loads(request.content) == {
        "capability": "tryon",
        "queue": False,
        "model": "mirror-1",
    }
    await subject.aclose()


async def test_ik02_the_browser_gets_ikawns_answer_unchanged_and_the_presigned_garment():
    subject, storage, _ = provider(bucket="private")
    session = await subject.create_session(PNG, 20, prompt="Substitute the top")

    assert session.ref == "sess_123"  # stop and usage are addressed by iKawn's id
    [(bucket, key)] = storage.objects
    assert bucket == "private" and key.startswith("webcam/") and key.endswith(".png")
    assert storage.objects[bucket, key] == (PNG, "image/png")
    assert session.client == {
        "provider": "ikawn",
        "model": "mirror-1",
        "token": "st_scoped",
        "expires_at": None,
        "image_url": f"memory://private/{key}?ttl=140",
        # Blank on purpose: iKawn's own default prompt is the one that keeps the person.
        "prompt": "",
        "session": SESSION,
    }
    assert "ik_secret" not in json.dumps(session.client)  # the permanent key stays here


async def test_ik03_the_pro_model_and_another_base_url() -> None:
    subject, _, seen = provider(model="mirror-pro-1", base_url="https://ikawn.test/v9/")
    await subject.create_session(JPEG, 20)
    [request] = seen
    assert str(request.url) == "https://ikawn.test/v9/sessions"
    assert json.loads(request.content)["model"] == "mirror-pro-1"
    assert subject.model_id == "ikawn:mirror-pro-1"


@pytest.mark.parametrize("status", [409, 502, 503, 504])
async def test_ik04_a_pending_allocation_is_retried_with_the_same_idempotency_key(status):
    answers = [httpx.Response(status, json={"error": {"code": "pending"}})] * 2 + [
        httpx.Response(200, json=SESSION)
    ]
    subject, _, seen = provider(lambda _: answers.pop(0))

    session = await subject.create_session(JPEG, 20)

    assert session.ref == "sess_123"
    assert len(seen) == 3
    assert len({request.headers["idempotency-key"] for request in seen}) == 1


@pytest.mark.parametrize(
    "answer",
    [
        401,
        402,  # not enough credits
        403,  # model_not_enabled
        429,  # queue_full, or the one stream of the account is taken
        500,
        503,  # still failing after the retries
        httpx.ConnectTimeout("slow"),
        httpx.Response(201, json={"id": "sess_1"}),  # no session_token
        httpx.Response(201, json={"session_token": "st"}),  # no id
        httpx.Response(201, json=["not", "an", "object"]),
        httpx.Response(201, content=b"not json"),
    ],
)
async def test_ik05_every_failure_is_a_realtime_provider_error(answer) -> None:
    def handle(_: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            return httpx.Response(answer, json={"error": {"code": "no", "message": "no"}})
        return answer

    subject, _, _ = provider(handle)
    with pytest.raises(AppError) as info:
        await subject.create_session(JPEG, 20)
    assert info.value.code == "REALTIME_PROVIDER_ERROR"


@pytest.mark.parametrize("status", [200, 202, 404, 409])
async def test_ik06_stop_ends_the_session_and_an_ended_one_is_no_error(status) -> None:
    subject, _, seen = provider(lambda _: httpx.Response(status, json={"status": "ending"}))

    await subject.stop_session("sess_123")

    [request] = seen
    assert (request.method, request.url.path) == ("POST", "/v1/sessions/sess_123/end")
    assert request.headers["authorization"] == "Bearer ik_secret"
    assert json.loads(request.content) == {}


@pytest.mark.parametrize("answer", [500, 401, httpx.ReadTimeout("slow")])
async def test_ik06_a_failed_stop_is_reported(answer) -> None:
    # WebcamService logs it and closes the session anyway; the sweeper has no second try,
    # so the failure must not pass silently.
    def handle(_: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(answer, json={})

    subject, _, _ = provider(handle)
    with pytest.raises(AppError) as info:
        await subject.stop_session("sess_123")
    assert info.value.code == "REALTIME_PROVIDER_ERROR"


@pytest.mark.parametrize(
    ("body", "seconds"),
    [
        ({"used_seconds": 12.345}, 13),  # a partial second is billed
        ({"usage_seconds": 20.0000001}, 20),  # three decimals: float noise is no extra second
        ({"usage": {"billable_seconds": 7}}, 7),
        ({"charged_credits": 14, "credits_per_second": 2}, 7),  # the Pro rate
        ({"usage": {"charged_credits": 9, "credits_per_second": 1}}, 9),
        ({"used_seconds": 0}, 0),
        ({"status": "ended"}, None),  # no figure: the browser's one is charged
        ({"usage_seconds": "12.345", "usage_is_provisional": True}, 13),  # the real answer
        ({"usage_seconds": "0"}, 0),
        ({"usage_seconds": "soon"}, None),
        ({"usage_seconds": "nan"}, None),
        ({"used_seconds": True}, None),
        ({"used_seconds": -3}, None),
        ({"charged_credits": 5, "credits_per_second": 0}, None),
        (["not", "an", "object"], None),
    ],
)
async def test_ik07_used_seconds_reads_ikawns_figure_when_there_is_one(body, seconds) -> None:
    assert usage_seconds(body) == seconds
    subject, _, seen = provider(lambda _: httpx.Response(200, json=body))
    assert await subject.used_seconds("sess_123") == seconds
    [request] = seen
    assert (request.method, request.url.path) == ("GET", "/v1/sessions/sess_123")


@pytest.mark.parametrize(
    "answer", [404, 500, httpx.ReadTimeout("slow"), httpx.Response(200, content=b"<html>")]
)
async def test_ik08_an_unreadable_usage_is_an_error_not_a_zero(answer) -> None:
    # WebcamService turns the error into "no figure" and charges what the browser reported.
    def handle(_: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            return httpx.Response(answer, json={})
        return answer

    subject, _, _ = provider(handle)
    with pytest.raises(AppError) as info:
        await subject.used_seconds("sess_123")
    assert info.value.code == "REALTIME_PROVIDER_ERROR"


def test_ik09_composition_wires_the_adapter_from_settings() -> None:
    storage = InMemoryStorage()
    settings = build_settings(
        realtime_provider="ikawn", ikawn_api_key="ik_x", ikawn_model="mirror-pro-1"
    )
    subject = create_realtime_provider(settings, storage)
    assert isinstance(subject, IkawnRealtimeProvider)
    assert subject.model_id == "ikawn:mirror-pro-1"
    # Both models have a unit price, so a session's cost is recorded (ADR 0010).
    assert set(settings.ai_unit_prices) >= {"ikawn:mirror-1", "ikawn:mirror-pro-1"}
    assert create_price_table(settings) is not None


def test_ik09_without_key_or_storage_the_webcam_stays_off(caplog) -> None:
    storage = InMemoryStorage()
    with caplog.at_level("WARNING", logger="ai_service.composition"):
        assert create_realtime_provider(build_settings(realtime_provider="ikawn"), storage) is None
        keyed = build_settings(realtime_provider="ikawn", ikawn_api_key="ik_x")
        assert create_realtime_provider(keyed, None) is None
    assert "IKAWN_API_KEY" in caplog.text and "MinIO" in caplog.text
    # A Decart key does not turn iKawn on, and the other way round.
    crossed = build_settings(realtime_provider="ikawn", decart_api_key="dct_x")
    assert create_realtime_provider(crossed, storage) is None
