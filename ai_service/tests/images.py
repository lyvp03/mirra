"""Small generated pictures for try-on tests (never real people, B9 test data)."""

from __future__ import annotations

import io

from PIL import Image

ORIENTATION = 0x0112  # EXIF tag
CAMERA_MODEL = 0x0110
GPS_IFD = 0x8825


def picture(
    kind: str = "JPEG",
    size: tuple[int, int] = (120, 240),
    color: tuple[int, int, int] = (200, 180, 160),
    *,
    orientation: int | None = None,
    metadata: bool = False,
) -> bytes:
    image = Image.new("RGB", size, color)
    exif = Image.Exif()
    if orientation is not None:
        exif[ORIENTATION] = orientation
    if metadata:
        exif[CAMERA_MODEL] = "SecretPhone 12"
        exif[GPS_IFD] = {1: "N", 2: (21.0, 1.0, 2.0)}
    out = io.BytesIO()
    options = {"exif": exif} if (orientation is not None or metadata) else {}
    image.save(out, format=kind, **options)
    return out.getvalue()


def opened(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(data))
