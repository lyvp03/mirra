"""The dev app and worker pick the configured try-on providers, else the fakes (plan c10
section 6): the same commands switch to FASHN and Decart once the keys exist."""

from __future__ import annotations

import logging

from ai_service.adapters.decart_realtime import DecartRealtimeProvider
from ai_service.adapters.fashn_tryon import FashnTryOnProvider
from ai_service.eval.dev_providers import dev_realtime_provider, dev_tryon_provider
from ai_service.eval.fake_tryon import FakeRealtimeProvider, FakeTryOnProvider
from tests.conftest import build_settings


class _Storage:
    """Stands in for MinIO: the factory only checks that one is configured."""


def test_without_keys_the_fakes_run_and_say_so(caplog) -> None:
    settings = build_settings()
    with caplog.at_level(logging.INFO, logger="ai_service.eval.dev_providers"):
        tryon, realtime = dev_tryon_provider(settings), dev_realtime_provider(settings, None)

    assert isinstance(tryon, FakeTryOnProvider) and isinstance(realtime, FakeRealtimeProvider)
    assert "Photo try-on provider: FakeTryOnProvider" in caplog.text
    assert "Webcam try-on provider: FakeRealtimeProvider" in caplog.text


def test_a_provider_named_without_its_key_falls_back_to_the_fake() -> None:
    settings = build_settings(tryon_provider="fashn", realtime_provider="decart")

    assert isinstance(dev_tryon_provider(settings), FakeTryOnProvider)
    assert isinstance(dev_realtime_provider(settings, _Storage()), FakeRealtimeProvider)


async def test_with_keys_the_real_adapters_run(caplog) -> None:
    settings = build_settings(
        tryon_provider="fashn",
        fashn_api_key="fashn-key",
        fashn_webhook_secret="hook-secret",
        realtime_provider="decart",
        decart_api_key="decart-key",
    )
    with caplog.at_level(logging.INFO, logger="ai_service.eval.dev_providers"):
        tryon = dev_tryon_provider(settings)
        realtime = dev_realtime_provider(settings, _Storage())
        without_minio = dev_realtime_provider(settings, None)  # Decart needs the presigned image
    try:
        assert isinstance(tryon, FashnTryOnProvider)
        assert isinstance(realtime, DecartRealtimeProvider)
        assert isinstance(without_minio, FakeRealtimeProvider)
        assert "Photo try-on provider: FashnTryOnProvider" in caplog.text
        assert "Webcam try-on provider: DecartRealtimeProvider" in caplog.text
    finally:
        await realtime.aclose()
        await tryon.aclose()
