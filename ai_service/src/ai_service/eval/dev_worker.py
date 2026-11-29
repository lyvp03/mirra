"""ai-worker with the fake core, until core-api exists.

Run with: uv run python -m ai_service.eval.dev_worker [run|reindex|cleanup]
Embeddings use Gemini when GEMINI_API_KEY is set, otherwise the lexical fake.
"""

from __future__ import annotations

import sys

from ai_service.composition import create_embedder
from ai_service.core.config import Settings
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.workers.app import main

if __name__ == "__main__":
    settings = Settings()
    embedder = create_embedder(settings) or FakeEmbeddingProvider(settings.embedding_dimensions)
    sys.exit(main(core=FakeCoreApiClient(), embedder=embedder))
