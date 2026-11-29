"""ai-worker with the fake core and the fake try-on provider, until the real ones exist.

Run with: uv run python -m ai_service.eval.dev_worker [run|reindex|cleanup]
Embeddings use Gemini when GEMINI_API_KEY is set, otherwise the lexical fake. Try-on jobs run
when MinIO is configured; results are placeholder pictures.
"""

from __future__ import annotations

import sys

from ai_service.composition import create_embedder, create_storage
from ai_service.core.config import Settings
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.eval.fake_tryon import (
    FakeImageFetcher,
    FakeRealtimeProvider,
    FakeTryOnProvider,
)
from ai_service.workers.app import TryOnAdapters, main

if __name__ == "__main__":
    settings = Settings()
    embedder = create_embedder(settings) or FakeEmbeddingProvider(settings.embedding_dimensions)
    storage = create_storage(settings)
    tryon = TryOnAdapters(storage, FakeTryOnProvider(), FakeImageFetcher()) if storage else None
    sys.exit(
        main(
            core=FakeCoreApiClient(),
            embedder=embedder,
            tryon=tryon,
            realtime=FakeRealtimeProvider(),
        )
    )
