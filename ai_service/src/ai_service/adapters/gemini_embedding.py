"""GeminiEmbeddingProvider: gemini-embedding-001 through the Gemini REST API (batchEmbedContents).

- `outputDimensionality` = the index dimension (plan D1: 1024). The model is trained with Matryoshka
  representation learning, so a shorter output is a valid embedding.
- `taskType` = RETRIEVAL_DOCUMENT for indexed text, RETRIEVAL_QUERY for search text.
- Only the full 3072-dim output comes normalised, so every vector is L2-normalised here.
- The API key goes in the `x-goog-api-key` header, never in the URL (URLs end up in logs).
- No retries here: a failure raises EmbeddingError and the stream message is retried (B5 6-2).
See docs/adr/0005-gemini-embedding-adapter.md.
"""

from __future__ import annotations

import math
from typing import Any

import httpx

from ai_service.adapters.embedding import EmbeddingError, EmbeddingProvider, EmbeddingTask

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODEL = "gemini-embedding-001"
MAX_BATCH = 100  # batchEmbedContents accepts at most 100 requests per call
TASK_TYPES = {
    EmbeddingTask.DOCUMENT: "RETRIEVAL_DOCUMENT",
    EmbeddingTask.QUERY: "RETRIEVAL_QUERY",
}


class GeminiEmbeddingProvider(EmbeddingProvider):
    def __init__(
        self,
        api_key: str,
        *,
        dimensions: int,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("GEMINI_API_KEY is empty")
        self.dimensions = dimensions
        self.model_id = f"gemini:{model}"
        self._model = model
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"x-goog-api-key": api_key},
            timeout=timeout,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def embed(self, texts: list[str], *, task: EmbeddingTask) -> list[list[float]]:
        task_type = TASK_TYPES[EmbeddingTask(task)]  # ValueError on an unknown task
        vectors: list[list[float]] = []
        for start in range(0, len(texts), MAX_BATCH):
            vectors.extend(await self._embed_batch(texts[start : start + MAX_BATCH], task_type))
        return vectors

    async def _embed_batch(self, texts: list[str], task_type: str) -> list[list[float]]:
        body = {
            "requests": [
                {
                    "model": f"models/{self._model}",
                    "content": {"parts": [{"text": text}]},
                    "outputDimensionality": self.dimensions,
                    "taskType": task_type,
                }
                for text in texts
            ]
        }
        try:
            response = await self._client.post(
                f"/models/{self._model}:batchEmbedContents", json=body
            )
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"Gemini request failed: {type(exc).__name__}: {exc}") from exc
        if response.is_error:
            raise EmbeddingError(
                f"Gemini returned {response.status_code}: {_error_message(response)}"
            )
        return [self._normalised(values) for values in self._values(response, len(texts))]

    def _values(self, response: httpx.Response, expected: int) -> list[list[float]]:
        try:
            embeddings = response.json()["embeddings"]
            values = [[float(x) for x in item["values"]] for item in embeddings]
        except (ValueError, KeyError, TypeError) as exc:
            raise EmbeddingError(f"Unexpected Gemini response: {exc!r}") from exc
        if len(values) != expected:
            raise EmbeddingError(f"Gemini returned {len(values)} embeddings for {expected} texts")
        return values

    def _normalised(self, values: list[float]) -> list[float]:
        if len(values) != self.dimensions:
            raise EmbeddingError(
                f"Gemini returned {len(values)} dimensions, expected {self.dimensions}"
            )
        norm = math.sqrt(math.fsum(x * x for x in values))
        if norm == 0:
            raise EmbeddingError("Gemini returned a zero vector")
        return [x / norm for x in values]


def _error_message(response: httpx.Response) -> str:
    try:
        payload: Any = response.json()
        return str(payload["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return response.text[:200]
