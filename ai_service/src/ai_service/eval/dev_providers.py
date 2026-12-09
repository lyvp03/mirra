"""Which try-on providers the dev app and the dev worker run with (plan c10 section 6).

The configured provider when its keys are set (FASHN: ADR 0023; iKawn: ADR 0033), else the
fake, so the same two commands switch to the real ones once the keys exist. Lives in `eval`
because runtime code never imports the fakes (import-linter contract).
"""

from __future__ import annotations

import logging

from ai_service.adapters.object_storage import ObjectStorage
from ai_service.adapters.realtime_tryon import RealtimeTryOnProvider
from ai_service.adapters.tryon_provider import TryOnProvider
from ai_service.composition import create_realtime_provider, create_tryon_provider
from ai_service.core.config import Settings
from ai_service.eval.fake_tryon import FakeRealtimeProvider, FakeTryOnProvider

logger = logging.getLogger(__name__)


def dev_tryon_provider(settings: Settings) -> TryOnProvider:
    provider = create_tryon_provider(settings) or FakeTryOnProvider()
    logger.info("Photo try-on provider: %s", type(provider).__name__)
    return provider


def dev_realtime_provider(
    settings: Settings, storage: ObjectStorage | None
) -> RealtimeTryOnProvider:
    provider = create_realtime_provider(settings, storage) or FakeRealtimeProvider()
    logger.info("Webcam try-on provider: %s", type(provider).__name__)
    return provider
