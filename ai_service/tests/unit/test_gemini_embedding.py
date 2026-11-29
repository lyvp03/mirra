"""KN-22..KN-27: GeminiEmbeddingProvider against a mocked HTTP transport (never the real API)."""

from __future__ import annotations

import json
import math
from collections.abc import Callable

import httpx
import pytest

from ai_service.adapters.embedding import EmbeddingError, EmbeddingProvider, EmbeddingTask
from ai_service.adapters.gemini_embedding import GeminiEmbeddingProvider

API_KEY = "test-key-123"


def unit_length(vector: list[float]) -> bool:
    return math.isclose(math.fsum(x * x for x in vector), 1.0, rel_tol=1e-9)


def make_provider(
    handler: Callable[[httpx.Request], httpx.Response], dimensions: int = 3
) -> tuple[GeminiEmbeddingProvider, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    provider = GeminiEmbeddingProvider(
        API_KEY, dimensions=dimensions, transport=httpx.MockTransport(record)
    )
    return provider, seen


def echo_handler(request: httpx.Request) -> httpx.Response:
    """One un-normalised vector per request: [len(text), 0, 0] plus a 1 in the last slot."""
    body = json.loads(request.content)
    embeddings = [
        {"values": [float(len(r["content"]["parts"][0]["text"])), 0.0, 1.0]}
        for r in body["requests"]
    ]
    return httpx.Response(200, json={"embeddings": embeddings})


def test_implements_the_interface() -> None:
    provider, _ = make_provider(echo_handler, dimensions=1024)
    assert isinstance(provider, EmbeddingProvider)
    assert provider.dimensions == 1024


async def test_kn22_request_shape_and_normalised_vectors_in_order() -> None:
    provider, seen = make_provider(echo_handler)
    vectors = await provider.embed(["ab", "abcd"], task=EmbeddingTask.DOCUMENT)

    [request] = seen
    assert request.method == "POST"
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        "gemini-embedding-001:batchEmbedContents"
    )
    assert request.headers["x-goog-api-key"] == API_KEY
    assert API_KEY not in str(request.url)  # never in the URL: URLs end up in logs
    body = json.loads(request.content)
    assert body["requests"][0] == {
        "model": "models/gemini-embedding-001",
        "content": {"parts": [{"text": "ab"}]},
        "outputDimensionality": 3,
        "taskType": "RETRIEVAL_DOCUMENT",
    }
    assert all(unit_length(v) for v in vectors)
    # Order kept: the longer text has the larger first component.
    assert vectors[1][0] > vectors[0][0]
    assert vectors[0] == pytest.approx([2 / math.sqrt(5), 0.0, 1 / math.sqrt(5)])
    await provider.aclose()


async def test_kn23_large_batches_are_split() -> None:
    provider, seen = make_provider(echo_handler)
    vectors = await provider.embed([f"t{n}" for n in range(250)], task=EmbeddingTask.QUERY)
    assert len(vectors) == 250
    assert [len(json.loads(r.content)["requests"]) for r in seen] == [100, 100, 50]


async def test_kn24_empty_input_makes_no_request() -> None:
    provider, seen = make_provider(echo_handler)
    assert await provider.embed([], task=EmbeddingTask.QUERY) == []
    assert seen == []


async def test_kn25_http_error_becomes_embedding_error_without_the_key() -> None:
    provider, _ = make_provider(
        lambda _: httpx.Response(429, json={"error": {"message": "Resource exhausted"}})
    )
    with pytest.raises(EmbeddingError, match="429") as exc:
        await provider.embed(["a"], task=EmbeddingTask.DOCUMENT)
    assert API_KEY not in str(exc.value)


@pytest.mark.parametrize(
    "payload",
    [
        {"embeddings": [{"values": [1.0, 0.0]}]},  # wrong dimension
        {"embeddings": []},  # wrong count
        {"embeddings": [{"values": [0.0, 0.0, 0.0]}]},  # zero vector cannot be normalised
        {"unexpected": True},
    ],
)
async def test_kn25_bad_response_becomes_embedding_error(payload: dict) -> None:
    provider, _ = make_provider(lambda _: httpx.Response(200, json=payload))
    with pytest.raises(EmbeddingError):
        await provider.embed(["a"], task=EmbeddingTask.DOCUMENT)


async def test_kn25_network_error_becomes_embedding_error() -> None:
    def fail(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    provider, _ = make_provider(fail)
    with pytest.raises(EmbeddingError, match="ConnectError"):
        await provider.embed(["a"], task=EmbeddingTask.DOCUMENT)


def test_kn26_missing_api_key_is_rejected() -> None:
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        GeminiEmbeddingProvider("", dimensions=1024)


@pytest.mark.parametrize(
    ("task", "task_type"),
    [
        (EmbeddingTask.DOCUMENT, "RETRIEVAL_DOCUMENT"),
        (EmbeddingTask.QUERY, "RETRIEVAL_QUERY"),
        ("query", "RETRIEVAL_QUERY"),  # StrEnum: the plain string value works too
    ],
)
async def test_kn27_task_type_is_sent_on_every_request(task, task_type: str) -> None:
    provider, seen = make_provider(echo_handler)
    await provider.embed([f"t{n}" for n in range(150)], task=task)
    requests = [r for call in seen for r in json.loads(call.content)["requests"]]
    assert len(requests) == 150
    assert {r["taskType"] for r in requests} == {task_type}


async def test_kn27_unknown_task_is_rejected_before_any_request() -> None:
    provider, seen = make_provider(echo_handler)
    with pytest.raises(ValueError):
        await provider.embed(["a"], task="clustering")  # type: ignore[arg-type]
    assert seen == []
