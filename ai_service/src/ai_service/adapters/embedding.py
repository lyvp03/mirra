"""EmbeddingProvider (B6 4-4): turns texts into vectors for ai.search_documents.

`embed` is async (ADR 0002 addendum): every real provider is an HTTP call made inside the
event loop. It takes a required `task` (ADR 0005): retrieval models embed documents and queries
differently, and forgetting which one silently lowers search quality.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from enum import StrEnum


class EmbeddingError(Exception):
    """The provider failed or returned something unusable. Retryable by the caller."""


class EmbeddingTask(StrEnum):
    DOCUMENT = "document"  # text stored in the index
    QUERY = "query"  # search text typed by the user / the agent


class EmbeddingProvider(ABC):
    dimensions: int
    model_id: str = "unknown:embedding"  # key of cost records and prices

    @abstractmethod
    async def embed(self, texts: list[str], *, task: EmbeddingTask) -> list[list[float]]:
        """One vector of length `dimensions` per text, in the same order."""
