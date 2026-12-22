"""OT-01..OT-09: OpenAITryOnProvider over a mocked transport, no network (ADR 0041)."""

from __future__ import annotations

import base64
import io
import json
from collections.abc import Callable

import httpx
import pytest
from PIL import Image

from ai_service.adapters.openai_tryon import (
    PROMPT_FILE,
    OpenAITryOnProvider,
    fit_photo,
    output_size,
)
from ai_service.composition import create_tryon_provider
from ai_service.core.errors import AppError
from ai_service.domain.tryon import ProviderState
from tests.conftest import build_settings

Handler = Callable[[httpx.Request], httpx.Response]
CALLBACK = "http://ai/ai/v1/webhooks/tryon"


def picture(size: tuple[int, int], fmt: str = "JPEG", mode: str = "RGB") -> bytes:
    out = io.BytesIO()
    Image.new(mode, size, "white").save(out, format=fmt)
    return out.getvalue()


PERSON = picture((832, 480))
GARMENT = picture((400, 500), "WEBP", "RGBA")
RESULT = picture((1536, 880))


def drawn(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(RESULT).decode()}]})


def blocked(_: httpx.Request) -> httpx.Response:
    return httpx.Response(
        400,
        json={"error": {"code": "moderation_blocked", "message": "rejected by the safety system"}},
    )


def provider(
    *handlers: Handler, clock: Callable[[], float] | None = None
) -> tuple[OpenAITryOnProvider, list[httpx.Request]]:
    """Each request is answered by the next handler; the last one repeats."""
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handlers[min(len(seen), len(handlers)) - 1](request)

    extra = {"clock": clock} if clock else {}
    subject = OpenAITryOnProvider("sk-test", transport=httpx.MockTransport(answer), **extra)
    return subject, seen


async def test_ot01_one_edit_call_with_both_pictures_and_the_photos_ratio() -> None:
    subject, seen = provider(drawn)
    await subject.submit_image(PERSON, GARMENT, CALLBACK)
    [request] = seen
    body = json.loads(request.content)
    assert request.url.path == "/v1/images/edits"
    assert request.headers["Authorization"] == "Bearer sk-test"
    assert body["model"] == "gpt-image-2.5-sunburst"
    assert body["quality"] == "medium"
    assert body["size"] == "1536x880"  # 832x480 kept, edges in multiples of 16
    assert [i["image_url"][:22] for i in body["images"]] == ["data:image/png;base64,"] * 2
    assert body["prompt"] == PROMPT_FILE.read_text(encoding="utf-8").strip()
    assert "Image 1 is a real photo of the customer" in body["prompt"]


def test_ot01b_the_prompt_never_leaves_the_customer_undressed() -> None:
    # Manual test of 2026-12-23: a T-shirt tried on over a dress replaced the whole dress and left
    # the customer without a lower garment. The prompt must keep her dressed.
    prompt = PROMPT_FILE.read_text(encoding="utf-8")
    assert "fully and decently dressed" in prompt
    assert "never show underwear" in prompt
    assert "keep the lower part of that one-piece below the new top" in prompt
    assert "keep the upper part as the top" in prompt


async def test_ot02_the_picture_is_ready_when_submit_returns() -> None:
    subject, _ = provider(drawn)
    assert subject.synchronous and not subject.supports_webhook and not subject.supports_video
    ref = await subject.submit_image(PERSON, GARMENT, CALLBACK)
    result = await subject.fetch_result(ref)
    assert result.state is ProviderState.COMPLETED
    assert result.media == RESULT
    assert (await subject.fetch_result(ref)).media == RESULT  # read twice: the sweeper may ask


async def test_ot03_a_blocked_picture_is_asked_for_once_more() -> None:
    subject, seen = provider(blocked, drawn)
    ref = await subject.submit_image(PERSON, GARMENT, CALLBACK)
    assert len(seen) == 2
    assert (await subject.fetch_result(ref)).media == RESULT


async def test_ot04_blocked_twice_fails_the_job() -> None:
    subject, seen = provider(blocked)
    with pytest.raises(AppError) as caught:
        await subject.submit_image(PERSON, GARMENT, CALLBACK)
    assert caught.value.code == "INTERNAL_ERROR"
    assert len(seen) == 2


async def test_ot05_other_errors_are_not_retried() -> None:
    subject, seen = provider(lambda _: httpx.Response(429, json={"error": {"message": "slow"}}))
    with pytest.raises(AppError, match="429"):
        await subject.submit_image(PERSON, GARMENT, CALLBACK)
    assert len(seen) == 1


async def test_ot06_an_unknown_or_old_reference_fails_instead_of_waiting() -> None:
    now = [0.0]
    subject, _ = provider(drawn, clock=lambda: now[0])
    ref = await subject.submit_image(PERSON, GARMENT, CALLBACK)
    assert (await subject.fetch_result("openai-other")).state is ProviderState.FAILED
    now[0] = 31 * 60.0
    assert (await subject.fetch_result(ref)).state is ProviderState.FAILED


async def test_ot07_no_video_and_no_callbacks() -> None:
    subject, seen = provider(drawn)
    with pytest.raises(AppError) as video:
        await subject.submit_video(RESULT, CALLBACK)
    assert video.value.code == "FEATURE_DISABLED"
    with pytest.raises(AppError) as callback:
        subject.parse_callback(b"{}", {}, {})
    assert callback.value.code == "INVALID_SIGNATURE"
    assert seen == []


@pytest.mark.parametrize(
    ("photo", "size"),
    [
        ((832, 480), (1536, 880)),  # webcam frame
        ((3000, 4000), (1152, 1536)),  # phone, portrait 3:4
        ((1080, 1920), (864, 1536)),  # phone, 9:16
        ((1000, 1000), (1536, 1536)),
        ((5000, 1000), (1536, 512)),  # past 3:1: cropped to it
    ],
)
def test_ot08_output_size_follows_the_photo(photo: tuple[int, int], size: tuple[int, int]) -> None:
    assert output_size(*photo) == size
    assert size[0] % 16 == 0 and size[1] % 16 == 0


def test_ot08b_the_photo_is_sent_upright_at_the_output_size() -> None:
    out = io.BytesIO()
    image = Image.new("RGB", (400, 300), "white")
    exif = image.getexif()
    exif[0x0112] = 6  # a phone held upright: the pixels are stored sideways
    image.save(out, format="JPEG", exif=exif)
    uri, size = fit_photo(out.getvalue())
    sent = Image.open(io.BytesIO(base64.b64decode(uri.split(",", 1)[1])))
    assert size == "1152x1536"
    assert sent.size == (1152, 1536)


def test_ot09_configuration_chooses_it_with_the_openai_key() -> None:
    chosen = create_tryon_provider(
        build_settings(tryon_provider="openai", openai_api_key="sk-x", openai_tryon_quality="low")
    )
    assert isinstance(chosen, OpenAITryOnProvider)
    assert chosen.model_id == "openai:gpt-image-2.5-sunburst"
    assert chosen._quality == "low"
    assert create_tryon_provider(build_settings(tryon_provider="openai", openai_api_key="")) is None
