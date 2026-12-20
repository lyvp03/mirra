from __future__ import annotations

from tryon_gpu.backends.base import StreamingTryOn, TryOnStream
from tryon_gpu.settings import Settings

__all__ = ["StreamingTryOn", "TryOnStream", "create_backend"]


def create_backend(settings: Settings) -> StreamingTryOn:
    if settings.backend == "fake":
        from tryon_gpu.backends.fake import FakeTryOn

        return FakeTryOn()
    if settings.backend == "wearact":
        from tryon_gpu.backends.wearact import WearActTryOn

        return WearActTryOn(settings)
    raise ValueError(f"unknown TRYON_GPU_BACKEND {settings.backend!r}")
