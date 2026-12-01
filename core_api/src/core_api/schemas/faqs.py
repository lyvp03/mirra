"""FAQ DTOs (B5 3-3; ADR 0017). Whole answers reach the assistant's context, so their length
is bounded."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints, model_validator

from core_api.domain.events import FaqKind
from core_api.schemas.common import UtcDateTime

_NO_NUL = r"^[^\x00]*$"  # Postgres cannot store it
Question = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=300, pattern=_NO_NUL),
]
Answer = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=5000, pattern=_NO_NUL),
]


class FaqCmd(BaseModel):
    question: Question
    answer: Answer
    kind: FaqKind
    active: bool = True


class FaqPatch(BaseModel):
    """Only the members sent are changed; none of them can be emptied."""

    question: Question | None = None
    answer: Answer | None = None
    kind: FaqKind | None = None
    active: bool | None = None

    @model_validator(mode="after")
    def no_nulls(self) -> FaqPatch:
        empty = [name for name in self.model_fields_set if getattr(self, name) is None]
        if empty:
            raise ValueError(f"{empty[0]} cannot be null")
        return self


class PublicFaq(BaseModel):
    id: UUID
    kind: FaqKind
    question: str
    answer: str
    updated_at: UtcDateTime


class FaqOut(PublicFaq):
    active: bool


class FaqList(BaseModel):
    items: list[FaqOut]


class PublicFaqList(BaseModel):
    items: list[PublicFaq]
