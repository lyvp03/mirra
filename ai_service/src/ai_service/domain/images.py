"""ImageValidator (B6 4-2 <<domain>>): UC12.2 checks and metadata removal for uploaded photos.

Pure image processing in memory (Pillow); people are found by a `PersonDetector` passed in.
Metadata is dropped because EXIF may hold GPS position and device data (NFR09).
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Protocol

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024  # B1 6-2
MAX_PIXELS = 40_000_000  # refuse before decoding huge images
MODEL_MAX_SIDE = 1536  # pictures sent to a vision model
CONTENT_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def sniff_content_type(image: bytes) -> str:
    """The type by its magic bytes alone, for files that were validated before (JPEG when
    unsure): what the provider adapters label a stored or inlined picture with."""
    if image[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if image[:4] == b"RIFF" and image[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


FILE_TOO_LARGE = "FILE_TOO_LARGE"
UNSUPPORTED_FILE_TYPE = "UNSUPPORTED_FILE_TYPE"
INVALID_PERSON_PHOTO = "INVALID_PERSON_PHOTO"

# User-facing: the web shows them as shooting advice (B5 5-3).
NO_PERSON = "Không thấy người trong ảnh. Hãy chụp một mình bạn, đứng thẳng, thấy toàn thân."
SEVERAL_PEOPLE = "Ảnh có nhiều hơn một người. Hãy chụp chỉ một mình bạn."
NOT_FULL_BODY = "Ảnh chưa thấy toàn thân. Hãy lùi máy để thấy từ vai đến cổ chân."
SENSITIVE_PHOTO = "Ảnh có nội dung không phù hợp. Hãy chọn ảnh khác."
PHOTO_CHECK_UNAVAILABLE = "Chưa kiểm được ảnh lúc này. Bạn hãy thử lại sau."


class ImageRejected(Exception):
    """`code` is the B5 error code, `detail` the reason shown to the user."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class PersonBox:
    """One person found; coordinates are fractions of the image size."""

    x: float
    y: float
    width: float
    height: float
    full_body: bool


class PersonDetector(Protocol):  # implemented by adapters.person_detector
    def detect(self, image: bytes) -> list[PersonBox]: ...


class ImageValidator:
    def __init__(self, detector: PersonDetector) -> None:
        self._detector = detector

    def content_type(self, image: bytes) -> str:
        """Raises unless `image` is a JPG, PNG or WebP of acceptable size."""
        if len(image) > MAX_BYTES:
            raise ImageRejected(FILE_TOO_LARGE, "Ảnh lớn hơn 5 MB.")
        try:
            with Image.open(io.BytesIO(image)) as opened:
                kind, (width, height) = opened.format, opened.size
                if width * height > MAX_PIXELS:
                    raise ImageRejected(FILE_TOO_LARGE, "Ảnh có độ phân giải quá lớn.")
                opened.verify()
        except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ImageRejected(UNSUPPORTED_FILE_TYPE, "Chỉ nhận ảnh JPG, PNG, WebP.") from exc
        if kind not in CONTENT_TYPES:
            raise ImageRejected(UNSUPPORTED_FILE_TYPE, "Chỉ nhận ảnh JPG, PNG, WebP.")
        return CONTENT_TYPES[kind]

    def validate_person(self, image: bytes) -> None:
        """Exactly one person, whole body visible."""
        people = self._detector.detect(image)
        if not people:
            raise ImageRejected(INVALID_PERSON_PHOTO, NO_PERSON)
        if len(people) > 1:
            raise ImageRejected(INVALID_PERSON_PHOTO, SEVERAL_PEOPLE)
        if not people[0].full_body:
            raise ImageRejected(INVALID_PERSON_PHOTO, NOT_FULL_BODY)

    def for_model(self, image: bytes) -> bytes:
        """A smaller upright JPEG without metadata, on white where the picture was transparent."""
        with Image.open(io.BytesIO(image)) as opened:
            upright = ImageOps.exif_transpose(opened).convert("RGBA")
        upright.thumbnail((MODEL_MAX_SIDE, MODEL_MAX_SIDE))
        flat = Image.new("RGB", upright.size, "white")
        flat.paste(upright, mask=upright)
        out = io.BytesIO()
        flat.save(out, format="JPEG", quality=90)
        return out.getvalue()

    def strip_metadata(self, image: bytes) -> bytes:
        """The same picture in the same format, upright, with no EXIF or other metadata."""
        with Image.open(io.BytesIO(image)) as opened:
            kind = opened.format
            upright = ImageOps.exif_transpose(opened)
            if kind == "JPEG" and upright.mode != "RGB":
                upright = upright.convert("RGB")
            clean = Image.new(upright.mode, upright.size)
            if upright.mode == "P":
                clean.putpalette(upright.getpalette())
            clean.paste(upright)
        out = io.BytesIO()
        clean.save(out, format=kind, **({"quality": 95} if kind in ("JPEG", "WEBP") else {}))
        return out.getvalue()
