"""Deterministic, lexical EmbeddingProvider for tests (never calls a real model).

Feature hashing: normalise (lower case, strip Vietnamese accents, đ -> d), split into word tokens,
hash each token to an index and a sign, add one constant bias dimension, L2-normalise. Texts that
share words get a higher cosine similarity. The bias keeps the vector non-zero even without tokens
(pgvector's cosine distance of a zero vector is NaN). The task is recorded but does not change
the vector: documents and queries share one space.
"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata

from ai_service.adapters.embedding import EmbeddingProvider, EmbeddingTask

_TOKEN = re.compile(r"\w+")
_BIAS = 0.5


def normalise(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


class FakeEmbeddingProvider(EmbeddingProvider):
    def __init__(self, dimensions: int = 1024) -> None:
        if dimensions < 2:
            raise ValueError("dimensions must be at least 2 (one bias + one hashed slot)")
        self.dimensions = dimensions
        self.model_id = "fake:hash"
        self.calls: list[tuple[list[str], EmbeddingTask]] = []

    async def embed(self, texts: list[str], *, task: EmbeddingTask) -> list[list[float]]:
        self.calls.append((list(texts), EmbeddingTask(task)))
        return [self._vector(text) for text in texts]

    def _vector(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        vector[0] = _BIAS
        for token in _TOKEN.findall(normalise(text)):
            digest = hashlib.sha256(token.encode()).digest()
            index = 1 + int.from_bytes(digest[:4], "big") % (self.dimensions - 1)
            vector[index] += 1.0 if digest[4] & 1 else -1.0
        norm = math.sqrt(math.fsum(x * x for x in vector))
        return [x / norm for x in vector]
