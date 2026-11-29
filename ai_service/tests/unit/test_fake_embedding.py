"""KN-03: FakeEmbeddingProvider is deterministic, lexical, unit length and never zero."""

from __future__ import annotations

import math

import pytest

from ai_service.adapters.embedding import EmbeddingProvider, EmbeddingTask
from ai_service.eval.fake_embedding import FakeEmbeddingProvider


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))  # inputs are unit vectors


@pytest.fixture
def embedder() -> FakeEmbeddingProvider:
    return FakeEmbeddingProvider(dimensions=64)


def test_implements_the_interface(embedder: FakeEmbeddingProvider) -> None:
    assert isinstance(embedder, EmbeddingProvider)
    assert embedder.dimensions == 64
    assert FakeEmbeddingProvider().dimensions == 1024


async def test_kn03_deterministic_unit_length_and_dimension(embedder) -> None:
    first, second = await embedder.embed(["đầm hoa nhí", "áo sơ mi"], task=EmbeddingTask.DOCUMENT)
    again = (
        await FakeEmbeddingProvider(dimensions=64).embed(
            ["đầm hoa nhí"], task=EmbeddingTask.DOCUMENT
        )
    )[0]
    assert first == again
    assert len(first) == len(second) == 64
    assert math.isclose(math.fsum(x * x for x in first), 1.0, rel_tol=1e-9)
    assert first != second


async def test_kn03_accent_and_case_insensitive(embedder) -> None:
    accented, plain = await embedder.embed(["Đầm Hoa", "dam hoa"], task=EmbeddingTask.DOCUMENT)
    assert accented == plain


async def test_kn03_shared_words_score_higher(embedder) -> None:
    query, close, far = await embedder.embed(
        ["đầm hoa", "đầm midi hoa nhí", "áo khoác blazer"], task=EmbeddingTask.DOCUMENT
    )
    assert cosine(query, close) > cosine(query, far)


async def test_kn03_never_a_zero_vector(embedder) -> None:
    # Punctuation only: no tokens. pgvector's cosine distance of a zero vector is NaN.
    [vector] = await embedder.embed(["!!!"], task=EmbeddingTask.DOCUMENT)
    assert math.isclose(math.fsum(x * x for x in vector), 1.0, rel_tol=1e-9)


async def test_records_calls_and_handles_empty_batch(embedder) -> None:
    assert await embedder.embed([], task=EmbeddingTask.DOCUMENT) == []
    await embedder.embed(["a"], task=EmbeddingTask.QUERY)
    assert embedder.calls == [([], EmbeddingTask.DOCUMENT), (["a"], EmbeddingTask.QUERY)]


def test_rejects_too_few_dimensions() -> None:
    with pytest.raises(ValueError, match="dimensions"):
        FakeEmbeddingProvider(dimensions=1)


async def test_vectors_do_not_depend_on_the_task(embedder) -> None:
    # Queries and documents must live in the same space for the lexical fake to rank anything.
    [document] = await embedder.embed(["đầm hoa"], task=EmbeddingTask.DOCUMENT)
    [query] = await embedder.embed(["đầm hoa"], task=EmbeddingTask.QUERY)
    assert document == query
