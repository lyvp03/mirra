"""SH-01..SH-09: SelfhostRealtimeProvider over a mocked transport, no network (ADR 0040)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from decimal import Decimal

import httpx
import pytest

from ai_service.adapters.realtime_tryon import RealtimeTryOnProvider
from ai_service.adapters.selfhost_realtime import SelfhostRealtimeProvider, category_for
from ai_service.composition import create_price_table, create_realtime_provider
from ai_service.core.cost import Feature
from ai_service.core.errors import AppError
from tests.conftest import build_settings

JPEG = b"\xff\xd8\xff\xe0jpeg-bytes"
PNG = b"\x89PNG\r\n\x1a\npng-bytes"
URL = "https://ws--mirra-wearact-live-wearactlive-serve.modal.run"
SESSION = {
    "id": "a1b2",
    "token": "a1b2.1800000140.sig",
    "expires_at": 1_800_000_140,
    "ws_url": "wss://ws--mirra-wearact-live-wearactlive-serve.modal.run/v1/stream?token=t",
}
TOP = "Substitute the current top with the white top shown in the image, keep ..."
Handler = Callable[[httpx.Request], httpx.Response]


def provider(
    handler: Handler | None = None, **kwargs
) -> tuple[SelfhostRealtimeProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return (handler or (lambda _: httpx.Response(201, json=SESSION)))(request)

    subject = SelfhostRealtimeProvider(
        URL + "/", "svc-key", transport=httpx.MockTransport(record), **kwargs
    )
    return subject, seen


async def test_sh01_the_session_request_carries_the_key_the_garment_and_the_kind():
    subject, seen = provider()
    assert isinstance(subject, RealtimeTryOnProvider)
    assert subject.model_id == "selfhost:wearact-h100"
    assert subject.startup_seconds == 270  # a cold start took up to 160 s (2026-12-20)

    session = await subject.create_session(PNG, 20, prompt=TOP)

    [request] = seen
    assert request.method == "POST"
    assert str(request.url) == f"{URL}/v1/sessions"
    assert request.headers["X-Service-Key"] == "svc-key"
    body = request.content
    assert b'name="category"\r\n\r\ntops' in body
    assert b'name="max_seconds"\r\n\r\n20' in body
    assert b'filename="garment.png"' in body and b"Content-Type: image/png" in body
    assert PNG in body
    assert session.ref == "a1b2"


async def test_sh02_the_browser_gets_the_stream_not_the_key():
    subject, _ = provider(frame_rate=24)
    session = await subject.create_session(JPEG, 20, prompt=TOP)
    assert session.client == {
        "provider": "selfhost",
        "model": "wearact-h100",
        "token": SESSION["token"],
        "expires_at": "2027-01-15T08:02:20+00:00",
        "ws_url": SESSION["ws_url"],
        "fps": 24,
        "width": 832,
        "height": 480,
    }
    assert "svc-key" not in str(session.client)


async def test_sh03_a_cold_service_gets_the_long_timeout():
    timeouts: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        timeouts.append(request.extensions["timeout"])
        return httpx.Response(201, json=SESSION)

    subject, _ = provider(handler, create_timeout=120)
    await subject.create_session(JPEG, 20, prompt=TOP)
    assert timeouts[0]["read"] == 120


async def test_sh03_a_start_over_150_s_is_followed_to_its_result():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(303, headers={"location": f"{URL}/v1/sessions?call=fc-1"})
        assert str(request.url) == f"{URL}/v1/sessions?call=fc-1"
        return httpx.Response(201, json=SESSION)

    subject, _ = provider(handler)
    assert (await subject.create_session(JPEG, 20, prompt=TOP)).ref == "a1b2"


async def test_sh03_the_wait_ends_at_the_create_timeout():
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5)
        return httpx.Response(201, json=SESSION)

    subject, _ = provider(handler, create_timeout=0.05)
    with pytest.raises(AppError) as error:
        await subject.create_session(JPEG, 20, prompt=TOP)
    assert error.value.code == "REALTIME_PROVIDER_ERROR"


@pytest.mark.parametrize(
    ("prompt", "category"),
    [
        (TOP, "tops"),
        ("Substitute the current bottoms with the black bottoms shown in the image", "bottoms"),
        ("Substitute the current outfit with the red one-piece shown in the image", "one-pieces"),
        (
            "Substitute the current top with the pink top and the current bottoms with the navy "
            "blue bottoms shown in the image, ...",
            "set",
        ),
        ("", "tops"),
    ],
)
def test_sh04_the_garment_kind_comes_from_the_prompt(prompt: str, category: str):
    assert category_for(prompt) == category


async def test_sh04_a_set_sends_what_its_two_garments_are():
    subject, seen = provider()
    prompt = (
        "Substitute the current top with the white off-the-shoulder top and the current bottoms "
        "with the butter yellow shorts shown in the image, keep ..."
    )
    await subject.create_session(JPEG, 20, prompt=prompt)
    await subject.create_session(JPEG, 20, prompt=TOP)

    of_a_set, of_one_garment = (request.content for request in seen)
    assert b'name="category"\r\n\r\nset' in of_a_set
    assert b'name="top"\r\n\r\noff-the-shoulder top' in of_a_set
    assert b'name="bottom"\r\n\r\nshorts' in of_a_set
    assert b'name="top"' not in of_one_garment and b'name="bottom"' not in of_one_garment


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (httpx.Response(409, json={"detail": {"code": "BUSY"}}), "another session"),
        (httpx.Response(503), "answered 503"),
        (httpx.Response(201, json={"id": "a"}), "incomplete"),
        (httpx.Response(201, json={**SESSION, "expires_at": "soon"}), "incomplete"),
        (httpx.Response(201, text="<html>"), "incomplete"),
    ],
)
async def test_sh05_refusals_become_provider_errors(response: httpx.Response, message: str):
    subject, _ = provider(lambda _: response)
    with pytest.raises(AppError) as info:
        await subject.create_session(JPEG, 20, prompt=TOP)
    assert info.value.code == "REALTIME_PROVIDER_ERROR"
    assert message in info.value.detail


async def test_sh05_an_unreachable_service_is_a_provider_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    subject, _ = provider(handler)
    with pytest.raises(AppError, match="unreachable"):
        await subject.create_session(JPEG, 20, prompt=TOP)


@pytest.mark.parametrize("status", [200, 404])
async def test_sh06_stop_ends_the_session_and_tolerates_a_gone_one(status: int):
    subject, seen = provider(lambda _: httpx.Response(status, json={}))
    await subject.stop_session("a1b2")
    assert seen[0].method == "POST"
    assert str(seen[0].url) == f"{URL}/v1/sessions/a1b2/end"
    assert seen[0].headers["X-Service-Key"] == "svc-key"


async def test_sh06_a_failing_stop_is_reported():
    subject, _ = provider(lambda _: httpx.Response(500))
    with pytest.raises(AppError, match="500"):
        await subject.stop_session("a1b2")


async def test_sh07_used_seconds_is_the_service_figure():
    subject, seen = provider(lambda _: httpx.Response(200, json={"used_seconds": 17}))
    assert await subject.used_seconds("a1b2") == 17
    assert str(seen[0].url) == f"{URL}/v1/sessions/a1b2"


async def test_sh07_no_figure_when_the_session_is_gone():
    subject, _ = provider(lambda _: httpx.Response(404))
    assert await subject.used_seconds("a1b2") is None


@pytest.mark.parametrize(
    "body", [{}, {"used_seconds": -1}, {"used_seconds": 1.5}, {"used_seconds": True}]
)
async def test_sh07_a_bad_figure_is_an_error(body: dict):
    subject, _ = provider(lambda _: httpx.Response(200, json=body))
    with pytest.raises(AppError):
        await subject.used_seconds("a1b2")


async def test_sh08_warm_fires_and_forgets():
    subject, seen = provider(lambda _: httpx.Response(202, json={"loaded": False}))
    await subject.warm()
    assert seen[0].method == "POST"
    assert str(seen[0].url) == f"{URL}/v1/warm"
    assert seen[0].headers["X-Service-Key"] == "svc-key"
    assert seen[0].extensions["timeout"]["read"] == 3.0


@pytest.mark.parametrize(
    "outcome",
    [
        httpx.ReadTimeout("cold"),  # the normal case: Modal starts the container anyway
        httpx.ConnectError("down"),
        httpx.Response(500),
    ],
)
async def test_sh08_warm_never_raises(outcome):
    def handler(request: httpx.Request) -> httpx.Response:
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    subject, _ = provider(handler)
    await subject.warm()


async def test_sh09_composition_and_price():
    off = build_settings(realtime_provider="selfhost")
    assert create_realtime_provider(off, None) is None  # no URL or key: webcam off

    settings = build_settings(
        realtime_provider="selfhost",
        selfhost_tryon_url=URL,
        selfhost_tryon_key="k",
    )
    subject = create_realtime_provider(settings, None)  # no MinIO needed
    assert isinstance(subject, SelfhostRealtimeProvider)
    session = await SelfhostRealtimeProvider(
        URL, "k", transport=httpx.MockTransport(lambda _: httpx.Response(201, json=SESSION))
    ).create_session(JPEG, 20)
    assert session.client["fps"] == 30  # TAEHV keeps an H100 at 30 fps
    await subject.aclose()
    # A unit price, so a session's cost is recorded (ADR 0010).
    assert create_price_table(settings).cost("selfhost:wearact-h100", Feature.WEBCAM, 20) == (
        Decimal("0.0240")
    )
