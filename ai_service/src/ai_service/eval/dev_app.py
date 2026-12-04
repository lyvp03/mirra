"""Dev/demo entry point: the real app; try-on and webcam providers are the configured ones
(FASHN, Decart) when their keys are set, else the fakes (plan c10 section 6).

Core is the real one when CORE_API_BASE_URL is set, else FakeCoreApiClient over the fixtures.

Run with: uv run python -m ai_service.eval.dev_app   (port 8001; PORT=... to change)
Test page: http://127.0.0.1:8001/dev/chat
That picks a SelectorEventLoop on Windows, which psycopg (the LangGraph checkpointer) needs; plain
`uvicorn ... --factory` would start Windows' ProactorEventLoop and chat would refuse to start.

The chat model is the real one (LLM_PROVIDER, ADR 0006). Embeddings use Gemini when
GEMINI_API_KEY is set, otherwise the lexical fake. With the fake core the search index is rebuilt
from the fixtures on first chat; with the real core it is not (`python -m ai_service.workers
reindex` builds it), and product photos are fetched from core's addresses.
Lives in `eval` because runtime code must never import fakes (import-linter contract).
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Callable

import uvicorn
from fastapi import FastAPI

from ai_service.adapters.embedding import EmbeddingProvider
from ai_service.adapters.gemini_embedding import GeminiEmbeddingProvider
from ai_service.adapters.image_fetcher import HttpImageFetcher
from ai_service.composition import create_core, create_storage
from ai_service.core.config import Settings
from ai_service.eval.dev_providers import dev_realtime_provider, dev_tryon_provider
from ai_service.eval.dev_routes import build_dev_router
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.eval.fake_embedding import FakeEmbeddingProvider
from ai_service.eval.fake_tryon import FakeImageFetcher, FakeImageModerator
from ai_service.main import create_app


def create_dev_app() -> FastAPI:
    settings = Settings()
    key = settings.gemini_api_key.get_secret_value()
    embedder: EmbeddingProvider = (
        GeminiEmbeddingProvider(key, dimensions=settings.embedding_dimensions)
        if key
        else FakeEmbeddingProvider(settings.embedding_dimensions)
    )
    real = create_core(settings)
    if real is None:  # the fake core serves the staff tools (ADR 0021 item 4)
        settings = settings.model_copy(update={"chat_staff_enabled": True})
    # The fixtures' photos are in no store; core's are.
    fetcher = HttpImageFetcher() if real else FakeImageFetcher()
    app = create_app(
        settings,
        core=real or FakeCoreApiClient(),
        embedder=embedder,
        # Rebuilding core's whole catalog would block the first chat.
        reindex_on_start=real is None,
        tryon_provider=dev_tryon_provider(settings),
        realtime_provider=dev_realtime_provider(settings, create_storage(settings)),
        image_fetcher=fetcher,
        # The real moderation when there is a key, else every photo passes.
        image_moderator=None
        if settings.openai_api_key.get_secret_value()
        else FakeImageModerator(),
    )
    if real is not None:
        app.state.owned_clients += [real, fetcher]  # closed with the app
    app.include_router(build_dev_router())  # test page at /dev/chat
    return app


def loop_factory() -> Callable[[], asyncio.AbstractEventLoop] | None:
    """psycopg async mode cannot use Windows' ProactorEventLoop (assistant plan D2)."""
    return asyncio.SelectorEventLoop if sys.platform == "win32" else None


def server_config(port: int = 8001) -> uvicorn.Config:
    return uvicorn.Config(
        "ai_service.eval.dev_app:create_dev_app", factory=True, host="127.0.0.1", port=port
    )


def main() -> None:
    server = uvicorn.Server(server_config(int(os.environ.get("PORT", "8001"))))
    asyncio.run(server.serve(), loop_factory=loop_factory())


if __name__ == "__main__":
    main()
