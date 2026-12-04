"""ai-worker with the configured try-on and webcam providers (FASHN, Decart) when their keys
are set, else the fakes (plan c10 section 6).

Run with: uv run python -m ai_service.eval.dev_worker [run|reindex|cleanup|purge]
Core is the real one when CORE_API_BASE_URL is set, else the fake core over the fixtures.
Embeddings use Gemini when GEMINI_API_KEY is set, otherwise the lexical fake. Try-on jobs run
when MinIO is configured; results are placeholder pictures.

It writes the same search index and reads the same event streams as the real worker: never run
both at once, and rebuild the index (`python -m ai_service.workers reindex`) after using this one
for anything but the real core with Gemini embeddings.
"""

from __future__ import annotations

import sys

from ai_service.adapters.image_fetcher import HttpImageFetcher
from ai_service.composition import create_core, create_embedder, create_storage
from ai_service.core.config import Settings
from ai_service.eval.dev_providers import dev_realtime_provider, dev_tryon_provider
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.eval.fake_tryon import FakeImageFetcher
from ai_service.workers.app import TryOnAdapters, main


def run(argv: list[str] | None = None) -> int:
    settings = Settings()
    real = create_core(settings)
    embedder = create_embedder(settings) or FakeEmbeddingProvider(settings.embedding_dimensions)
    storage = create_storage(settings)
    tryon = None
    if storage is not None:
        # The fixtures' photos are in no store; core's are.
        fetcher = HttpImageFetcher() if real else FakeImageFetcher()
        tryon = TryOnAdapters(storage, dev_tryon_provider(settings), fetcher)
    return main(
        argv,
        core=real or FakeCoreApiClient(),
        embedder=embedder,
        tryon=tryon,
        realtime=dev_realtime_provider(settings, storage),
    )


if __name__ == "__main__":
    sys.exit(run())
