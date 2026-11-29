"""SM-04: the OpenAI moderation adapter and how it is chosen (ADR 0014)."""

from __future__ import annotations

import base64
import json

import httpx
import pytest

from ai_service.adapters.image_moderation import (
    BLOCKED_CATEGORIES,
    ModerationUnavailable,
    NoImageModerator,
    OpenAIImageModerator,
    UnconfiguredImageModerator,
)
from ai_service.composition import create_image_moderator
from tests.conftest import build_settings

PICTURE = b"\xff\xd8jpeg-bytes"


def moderator(*answers) -> tuple[OpenAIImageModerator, list[httpx.Request]]:
    """Answers in order: a status code, a body for a 200, or an exception."""
    seen: list[httpx.Request] = []
    queue = list(answers)

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, int):
            return httpx.Response(answer, json={"error": {"message": "no"}})
        return httpx.Response(200, json=answer)

    transport = httpx.MockTransport(handle)
    return OpenAIImageModerator("sk-test", "omni-moderation-latest", transport=transport), seen


def result(*flagged: str) -> dict:
    names = [*BLOCKED_CATEGORIES, "violence", "harassment"]
    return {"results": [{"categories": {name: name in flagged for name in names}}]}


async def test_sm04_the_picture_is_sent_inline() -> None:
    subject, seen = moderator(result())

    assert await subject.sensitive_categories(PICTURE) == []

    [request] = seen
    assert str(request.url) == "https://api.openai.com/v1/moderations"
    assert request.headers["authorization"] == "Bearer sk-test"
    body = json.loads(request.content)
    assert body["model"] == "omni-moderation-latest"
    [part] = body["input"]
    assert part["type"] == "image_url"
    assert base64.b64decode(part["image_url"]["url"].split(",", 1)[1]) == PICTURE


@pytest.mark.parametrize(
    ("flagged", "found"),
    [
        (("sexual",), ["sexual"]),
        (("violence/graphic", "self-harm"), ["violence/graphic", "self-harm"]),
        (("violence", "harassment"), []),  # not a reason to refuse a photo
    ],
)
async def test_sm04_only_the_blocked_categories_count(flagged, found) -> None:
    subject, _ = moderator(result(*flagged))
    assert await subject.sensitive_categories(PICTURE) == found


@pytest.mark.parametrize("first", [500, 429, httpx.ConnectError("down")])
async def test_sm04_a_passing_failure_is_retried_once(first) -> None:
    subject, seen = moderator(first, result())
    assert await subject.sensitive_categories(PICTURE) == []
    assert len(seen) == 2


@pytest.mark.parametrize(
    ("answers", "calls"),
    [
        ((503, 503), 2),
        ((401,), 1),  # a wrong key does not get better
        (({"results": []},), 1),
        (({"results": [{"categories": {"sexual": False}}]},), 1),  # categories missing
    ],
)
async def test_sm04_no_judgement_is_never_a_pass(answers, calls: int) -> None:
    subject, seen = moderator(*answers)
    with pytest.raises(ModerationUnavailable):
        await subject.sensitive_categories(PICTURE)
    assert len(seen) == calls


async def test_sm04_choice_from_settings() -> None:
    off = create_image_moderator(build_settings(photo_moderation="off", openai_api_key="sk-x"))
    keyless = create_image_moderator(build_settings(openai_api_key=""))
    ready = create_image_moderator(build_settings(openai_api_key="sk-x"))

    assert isinstance(off, NoImageModerator)
    assert isinstance(keyless, UnconfiguredImageModerator)
    assert isinstance(ready, OpenAIImageModerator)
    await ready.aclose()
    with pytest.raises(ModerationUnavailable):
        await keyless.sensitive_categories(PICTURE)
