"""A stand-in without a GPU: answers the camera frames in WearAct's chunk sizes (5, then 8),
each with a band of the garment's colour, so the page and the tests see the real rhythm."""

from __future__ import annotations

import io

from PIL import Image, ImageDraw

from tryon_gpu.backends.base import StreamingTryOn, TryOnStream

FIRST_CHUNK = 5
NEXT_CHUNK = 8


class FakeStream(TryOnStream):
    def __init__(self, colour: tuple[int, int, int]) -> None:
        self._colour = colour
        self._pending: list[bytes] = []
        self._chunks = 0
        self.closed = False

    def push(self, jpeg: bytes) -> list[bytes]:
        self._pending.append(jpeg)
        size = FIRST_CHUNK if self._chunks == 0 else NEXT_CHUNK
        if len(self._pending) < size:
            return []
        chunk, self._pending = self._pending[:size], self._pending[size:]
        self._chunks += 1
        return [self._stamp(frame) for frame in chunk]

    def _stamp(self, jpeg: bytes) -> bytes:
        image = Image.open(io.BytesIO(jpeg)).convert("RGB")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, image.width, max(8, image.height // 12)), fill=self._colour)
        out = io.BytesIO()
        image.save(out, format="JPEG", quality=80)
        return out.getvalue()

    def close(self) -> None:
        self.closed = True


class FakeTryOn(StreamingTryOn):
    name = "fake"

    def __init__(self) -> None:
        self._loaded = False
        self.streams: list[FakeStream] = []

    @property
    def loaded(self) -> bool:
        return self._loaded

    def load(self) -> None:
        self._loaded = True

    def open(self, garment: Image.Image, category: str) -> FakeStream:
        colour = garment.convert("RGB").resize((1, 1)).getpixel((0, 0))
        stream = FakeStream(colour)
        self.streams.append(stream)
        return stream
