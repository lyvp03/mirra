"""`StreamingTryOn`: a model that dresses a camera stream in one garment, chunk by chunk.

Calls are blocking (GPU work); the API runs them in a worker thread.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from PIL import Image

CATEGORIES = ("tops", "bottoms", "one-pieces", "set")  # set: a top and bottoms, one picture


class TryOnStream(ABC):
    @abstractmethod
    def push(self, jpeg: bytes) -> list[bytes]:
        """Feed one camera frame (JPEG); answer the output frames ready so far, maybe none."""

    @abstractmethod
    def close(self) -> None:
        """Release the stream's GPU state. Safe to call twice."""


class StreamingTryOn(ABC):
    name: str = "unknown"

    @property
    @abstractmethod
    def loaded(self) -> bool: ...

    @abstractmethod
    def load(self) -> None:
        """Load the model; a second call does nothing."""

    @abstractmethod
    def open(self, garment: Image.Image, category: str) -> TryOnStream:
        """A stream that dresses the person in `garment`; `category` is one of CATEGORIES or a
        set's own (prompts.set_category)."""
