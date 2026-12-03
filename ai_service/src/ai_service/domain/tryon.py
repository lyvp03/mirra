"""Try-on domain (B6 4-2): job kinds and states, the daily quota and set photo composition."""

from __future__ import annotations

import io
from dataclasses import dataclass
from enum import StrEnum

from PIL import Image


class JobKind(StrEnum):
    IMAGE = "IMAGE"
    VIDEO = "VIDEO"
    SET_IMAGE = "SET_IMAGE"
    WEBCAM_SNAPSHOT = "WEBCAM_SNAPSHOT"


class JobStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


# Job error codes (B5 5-3).
PROVIDER_ERROR = "PROVIDER_ERROR"
TIMEOUT = "TIMEOUT"
INVALID_RESULT = "INVALID_RESULT"

IMAGE_KINDS = (JobKind.IMAGE, JobKind.SET_IMAGE)  # one image quota for both (BR20)
OPEN_STATUSES = (JobStatus.PENDING, JobStatus.PROCESSING)
QUOTA_STATUSES = (*OPEN_STATUSES, JobStatus.COMPLETED)  # FAILED refunds itself (ADR 0012)


@dataclass(frozen=True)
class QuotaLimits:
    image: int
    video: int

    def for_kind(self, kind: JobKind) -> int:
        return self.video if kind is JobKind.VIDEO else self.image


class QuotaExceeded(Exception):
    def __init__(self, limit: int) -> None:
        super().__init__(f"Daily limit of {limit} reached")
        self.limit = limit


class TryOnQuotaPolicy:
    def remaining(self, used_today: int, kind: JobKind, limits: QuotaLimits) -> int:
        return max(limits.for_kind(kind) - used_today, 0)

    def ensure_available(self, used_today: int, kind: JobKind, limits: QuotaLimits) -> None:
        if self.remaining(used_today, kind, limits) == 0:
            raise QuotaExceeded(limits.for_kind(kind))


class ProviderState(StrEnum):
    PENDING = "PENDING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class ProviderResult:
    ref: str  # the provider's job id (tryon_jobs.provider_ref)
    state: ProviderState
    media: bytes | None = None  # the result file when COMPLETED
    error: str = ""
    # Where the provider keeps the file when it did not send it; `TryOnProvider.resolve`
    # downloads it into `media` before the result is applied (ADR 0023).
    media_url: str | None = None


class OutfitComposer:
    """UC32.1: one garment picture from the reference images of a top and a bottom."""

    BACKGROUND = (255, 255, 255)

    def compose(self, top: bytes, bottom: bytes) -> bytes:
        """Top above bottom, both scaled to the same width, as one JPEG."""
        images = [Image.open(io.BytesIO(data)).convert("RGB") for data in (top, bottom)]
        width = min(image.width for image in images)
        scaled = [
            image.resize((width, round(image.height * width / image.width))) for image in images
        ]
        sheet = Image.new("RGB", (width, sum(i.height for i in scaled)), self.BACKGROUND)
        offset = 0
        for image in scaled:
            sheet.paste(image, (0, offset))
            offset += image.height
        out = io.BytesIO()
        sheet.save(out, format="JPEG", quality=95)
        return out.getvalue()
