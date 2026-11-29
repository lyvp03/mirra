"""KN-05, KN-14: SearchIndexService guards that need no database.

KN-14 is listed as integration in the plan; it never reaches the database, so it is a unit test.
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from ai_service.domain.search import SearchFilters
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.services.search_index import SearchIndexService


def no_uow() -> Any:
    raise AssertionError("the database must not be touched")


def make_service(embedder: FakeEmbeddingProvider, dimensions: int = 32) -> SearchIndexService:
    return SearchIndexService(FakeCoreApiClient(), embedder, cast(Any, no_uow), dimensions)


def test_kn05_rejects_embedder_with_other_dimensions() -> None:
    with pytest.raises(ValueError, match=r"32.*1024|1024.*32"):
        make_service(FakeEmbeddingProvider(dimensions=32), dimensions=1024)


@pytest.mark.parametrize("query", ["", "   ", "\n\t"])
async def test_kn14_blank_query_returns_nothing_without_embedding(query: str) -> None:
    embedder = FakeEmbeddingProvider(dimensions=32)
    assert await make_service(embedder).search(query, SearchFilters(), k=30) == []
    assert embedder.calls == []


@pytest.mark.parametrize("k", [0, -1, 51])
async def test_kn14_k_out_of_range_is_rejected(k: int) -> None:
    embedder = FakeEmbeddingProvider(dimensions=32)
    with pytest.raises(ValueError, match="k"):
        await make_service(embedder).search("đầm", SearchFilters(), k=k)
    assert embedder.calls == []
